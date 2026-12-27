// mock-vPLC — busy-poll round-trip latency probe, C replacement for an
// earlier Python probe (not in this repository). Runs IN the vPLC pod. Models one PLC scan cycle driving
// one or more robot arms: each tick it sends a command UDP datagram to every arm
// (TX fast path) and busy-polls the RX socket(s) for the actuator echoes — never
// sleeping. Killing the two wakeup sources that the Python probe paid for:
//   - TX cadence: busy-wait on CLOCK_TAI instead of time.sleep() (no timer wakeup)
//   - RX drain:   non-blocking recv spun on an isolated core + SO_BUSY_POLL
//                 instead of a blocking recv thread (no softirq/scheduler wakeup)
// so the only remaining jitter on the pod side is the NIC->pod data path itself.
//
// Multi-arm: a PLC commonly drives several arms in one cell. Each arm is a TX dst +
// an RX listen port; the eBPF t1/t2/t3 timeline maps are ARRAY[seq], so the arms'
// seq ranges are PARTITIONED (arm i uses [i*span, i*span+COUNT)) to avoid clobbering
// each other's kernel timestamps. COUNT must be <= span (= TS_MAX_SAMPLES / nArms).
//
// All timestamps on the pod's CLOCK_TAI (single clock) -> no PTP. Per arm it writes
// send.<label>.csv (seq,t0_ns) + recv.<label>.csv (seq,t4_ns); the first arm also
// writes the canonical send.csv/recv.csv so the existing measure-stats works as-is.
// Pair t1/t2 (tx_ts) + t3 (rx_ts) by seq from the kernel maps (measure-collect).
//
// Build static (musl/-static) and `kubectl cp` into the pod, then exec. Config via
// env (defaults = the cell-A two-arm topology); values mirror the NRI-injected
// TSN_STREAMS. See README.
//
//   ARMS="192.168.1.11,4840,4840,arm1 192.168.1.12,4840,4841,arm2"
//   COUNT=10000 RATE=500 MEASURE_DIR=/tmp CPU=2 ./mock_vplc
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <time.h>
#include <unistd.h>

#ifndef SO_BUSY_POLL
#define SO_BUSY_POLL 46
#endif
#ifndef SO_PREFER_BUSY_POLL
#define SO_PREFER_BUSY_POLL 69
#endif

#define TS_MAGIC 0x54534E31u       // "TSN1" big-endian on the wire (tsn_common.h)
#define TS_MAX_SAMPLES 65536       // eBPF tx_ts/rx_ts array size; seq must stay < this
#define MAX_ARMS 8
#define PKT_LEN 16                 // magic(4) + seq(4) + t0(8)

struct arm {
	char label[32];
	struct sockaddr_in dst;        // TX target (arm ip:txport)
	int rxfd;                      // bound RX socket (node-endpoint rxport, DNATed)
	int rxport;
	uint32_t base;                 // seq base for this arm (partitioned range)
	uint64_t *t0;                  // [count] send timestamps
	uint64_t *t4;                  // [count] recv timestamps (0 = not yet)
};

static inline uint64_t tai_ns(void)
{
	struct timespec ts;
	clock_gettime(CLOCK_TAI, &ts);
	return (uint64_t)ts.tv_sec * 1000000000ull + ts.tv_nsec;
}

static int make_rx(int port, int busy_us)
{
	int fd = socket(AF_INET, SOCK_DGRAM | SOCK_NONBLOCK, 0);
	if (fd < 0) { perror("socket rx"); exit(1); }
	int one = 1;
	setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
	if (busy_us > 0) {
		setsockopt(fd, SOL_SOCKET, SO_BUSY_POLL, &busy_us, sizeof(busy_us));
		setsockopt(fd, SOL_SOCKET, SO_PREFER_BUSY_POLL, &one, sizeof(one)); // best-effort
	}
	struct sockaddr_in a = { .sin_family = AF_INET, .sin_addr.s_addr = INADDR_ANY,
				 .sin_port = htons(port) };
	if (bind(fd, (struct sockaddr *)&a, sizeof(a)) < 0) { perror("bind rx"); exit(1); }
	return fd;
}

static long env_long(const char *k, long def)
{
	const char *v = getenv(k);
	return v && *v ? strtol(v, NULL, 0) : def;
}

int main(void)
{
	long count = env_long("COUNT", 10000);
	long rate = env_long("RATE", 500); /* UR10e e-Series 500 Hz control cycle */
	long busy_us = env_long("BUSY_US", 50);
	double grace = (double)env_long("GRACE", 3);
	long cpu = env_long("CPU", -1);
	const char *sdir = getenv("MEASURE_DIR"); if (!sdir || !*sdir) sdir = "/tmp";
	const char *arms_env = getenv("ARMS");
	if (!arms_env || !*arms_env)
		arms_env = "192.168.1.11,4840,4840,arm1 192.168.1.12,4840,4841,arm2";

	// Pin to an isolated core so the busy-poll loop is not migrated/preempted.
	if (cpu >= 0) {
		cpu_set_t set; CPU_ZERO(&set); CPU_SET(cpu, &set);
		if (sched_setaffinity(0, sizeof(set), &set) < 0)
			perror("sched_setaffinity (continuing)");
	}

	// Parse ARMS = space-separated "ip,txport,rxport,label".
	struct arm arms[MAX_ARMS];
	int narms = 0;
	char *buf = strdup(arms_env), *save = NULL;
	for (char *tok = strtok_r(buf, " ", &save); tok && narms < MAX_ARMS;
	     tok = strtok_r(NULL, " ", &save)) {
		char ip[64] = {0}, label[32] = {0};
		int txp = 0, rxp = 0;
		if (sscanf(tok, "%63[^,],%d,%d,%31s", ip, &txp, &rxp, label) < 3) {
			fprintf(stderr, "bad ARMS entry '%s'\n", tok); exit(1);
		}
		struct arm *a = &arms[narms];
		memset(a, 0, sizeof(*a));
		snprintf(a->label, sizeof(a->label), "%s", label[0] ? label : ip);
		a->dst.sin_family = AF_INET;
		a->dst.sin_port = htons(txp);
		if (inet_pton(AF_INET, ip, &a->dst.sin_addr) != 1) {
			fprintf(stderr, "bad ip %s\n", ip); exit(1);
		}
		a->rxport = rxp;
		narms++;
	}
	free(buf);
	if (narms == 0) { fprintf(stderr, "no arms\n"); exit(1); }

	uint32_t span = TS_MAX_SAMPLES / narms;
	if ((uint32_t)count > span) {
		fprintf(stderr, "COUNT %ld > seq span %u (TS_MAX_SAMPLES/%d) — reduce COUNT or arms\n",
			count, span, narms);
		exit(1);
	}
	for (int i = 0; i < narms; i++) {
		arms[i].base = (uint32_t)i * span;
		arms[i].rxfd = make_rx(arms[i].rxport, busy_us);
		arms[i].t0 = calloc(count, sizeof(uint64_t));
		arms[i].t4 = calloc(count, sizeof(uint64_t));
		if (!arms[i].t0 || !arms[i].t4) { perror("calloc"); exit(1); }
	}
	int tx = socket(AF_INET, SOCK_DGRAM, 0);
	if (tx < 0) { perror("socket tx"); exit(1); }

	// Drain all RX sockets (non-blocking); stamp t4 for matching seq.
	uint8_t rbuf[2048];
	#define DRAIN() do { \
		for (int a = 0; a < narms; a++) { \
			ssize_t n; \
			while ((n = recv(arms[a].rxfd, rbuf, sizeof(rbuf), MSG_DONTWAIT)) > 0) { \
				uint64_t t4 = tai_ns(); \
				if (n < PKT_LEN) continue; \
				uint32_t m, seq; \
				memcpy(&m, rbuf, 4); memcpy(&seq, rbuf + 4, 4); \
				if (ntohl(m) != TS_MAGIC) continue; \
				uint32_t s = ntohl(seq); \
				if (s < arms[a].base || s >= arms[a].base + (uint32_t)count) continue; \
				uint32_t i = s - arms[a].base; \
				if (arms[a].t4[i] == 0) arms[a].t4[i] = t4; \
			} \
		} \
	} while (0)

	const uint64_t period = rate > 0 ? 1000000000ull / (uint64_t)rate : 0;
	uint8_t pkt[PKT_LEN];
	uint64_t start = tai_ns();
	for (long i = 0; i < count; i++) {
		uint64_t deadline = start + (uint64_t)i * period;
		while (tai_ns() < deadline) DRAIN();   // busy-wait the cadence, draining echoes
		uint64_t t0 = tai_ns();
		uint32_t mnet = htonl(TS_MAGIC), t0lo = htonl((uint32_t)(t0 & 0xffffffff)),
			 t0hi = htonl((uint32_t)(t0 >> 32));
		for (int a = 0; a < narms; a++) {
			uint32_t seq = htonl(arms[a].base + (uint32_t)i);
			memcpy(pkt, &mnet, 4); memcpy(pkt + 4, &seq, 4);
			memcpy(pkt + 8, &t0hi, 4); memcpy(pkt + 12, &t0lo, 4); // 8-byte t0, big-endian
			sendto(tx, pkt, PKT_LEN, 0, (struct sockaddr *)&arms[a].dst, sizeof(arms[a].dst));
			arms[a].t0[i] = t0;
		}
		DRAIN();
	}
	uint64_t gend = tai_ns() + (uint64_t)(grace * 1e9);
	while (tai_ns() < gend) DRAIN();   // collect late echoes

	// Write per-arm CSVs (first arm also writes the canonical send.csv/recv.csv).
	char path[1200];
	for (int a = 0; a < narms; a++) {
		long got = 0;
		for (int pass = 0; pass < (a == 0 ? 2 : 1); pass++) {
			const char *sfx = pass == 0 ? arms[a].label : NULL; // pass 1 (arm0) = canonical
			if (sfx) snprintf(path, sizeof(path), "%s/send.%s.csv", sdir, sfx);
			else     snprintf(path, sizeof(path), "%s/send.csv", sdir);
			FILE *fs = fopen(path, "w");
			if (sfx) snprintf(path, sizeof(path), "%s/recv.%s.csv", sdir, sfx);
			else     snprintf(path, sizeof(path), "%s/recv.csv", sdir);
			FILE *fr = fopen(path, "w");
			if (!fs || !fr) { perror("fopen csv"); exit(1); }
			fprintf(fs, "seq,t0_ns\n"); fprintf(fr, "seq,t4_ns\n");
			got = 0;
			for (long i = 0; i < count; i++) {
				uint32_t seq = arms[a].base + (uint32_t)i;
				fprintf(fs, "%u,%llu\n", seq, (unsigned long long)arms[a].t0[i]);
				if (arms[a].t4[i]) {
					fprintf(fr, "%u,%llu\n", seq, (unsigned long long)arms[a].t4[i]);
					got++;
				}
			}
			fclose(fs); fclose(fr);
		}
		fprintf(stderr, "%s: sent %ld, echoed-back %ld (seq base %u)\n",
			arms[a].label, count, got, arms[a].base);
	}
	return 0;
}
