#!/usr/bin/env python3
"""E5 measurement driver (run from alpha-m1 by run.sh).

Usage: e5.py <out_dir> <runs> <rates> [paths]   e.g. e5.py results/paper5 5 "100 1000" "tsn cni noprog"
Env:   SSH_PASS, SSH_USER (default netai), NODE_IP (TSN node mgmt IP), NS, COUNT (frames per measurement),
       FIRST_RUN (default 1), TAI_OFF_NS (CLOCK_TAI - CLOCK_REALTIME on the node),
       MODE  A    = time (measurement build, bpf_stats off): per-frame t0, t_in, t1, t2, t_nic
             B    = CPU  (bpf_stats on): run_cnt/run_time_ns deltas, mpstat, sender times
             COST = B on the measurement build (cost of the instrumentation itself)
             C    = B, reading every program attached to the hooks the frames pass (host veth
                    tcx ingress of both pods, eno1 egress; by program id) plus all programs that
                    ran, so the Cilium programs of the CNI path are counted too (8.1 of the spec)
       TSN_VETH, BASE_VETH (mode C) host veth of mock-vplc / vplc-baseline
       TAG   label written to meta (default = MODE)
(paper5 version. paper4 used this script at commit bf9ac19: t1/t2 only, stats always on.)

One measurement = (path, rate, run), COUNT frames from mock_vplc in a pod on the
TSN node, payload magic|seq|t0 (t0 = pod CLOCK_TAI just before sendto):
  tsn     claimed pod (mock-vplc) -> stream dst 192.168.1.11:4840
          eBPF fast path: t_in (tsn_tx entry), t1 (tsn_tx, before redirect),
          t2 (NIC egress, tsn_tx_guard)
  cni     same claimed pod -> 192.168.1.11:9999 (no stream; tsn_tx misses,
          cilium/host path): t_in (tsn_tx entry)
  noprog  claimless pod (vplc-baseline, no DRA-TSN program on its veth)
          -> 192.168.1.11:4840 (cilium/host path): t_in from the measurement-only
          probe e5_tin at the same hook (attached by run.sh in mode A)
t_nic for all paths: packet-tap stamp of tcpdump on the NIC egress
(--time-stamp-precision=nano, CLOCK_REALTIME, converted with TAI_OFF_NS).
Per measurement in every mode: tcpdump drop counter, frames seen at the NIC,
achieved send rate. Mode B/COST adds BPF run_cnt/run_time_ns deltas with the
node CLOCK_MONOTONIC times of both reads, mpstat, sender user/sys time.

Output (appended): <out>/raw/overhead.csv  path,rate,run,seq,t0,t_in,t1,t2,t_nic   (mode A)
                   <out>/meta_<a|b|c>.csv  one row per measurement (B and COST -> meta_b, C -> meta_c)
                   <out>/progs_c.csv       mode C: one row per (measurement, program that ran)
Order inside a run: for each rate, tsn -> cni -> noprog (interleaved so slow
drift affects all paths alike).
"""
import csv, os, re, subprocess, sys, time

out, runs, rates = sys.argv[1], int(sys.argv[2]), [int(x) for x in sys.argv[3].split()]
E = os.environ
MODE = E.get("MODE", "A")
TAG = E.get("TAG", MODE)
STATS = MODE in ("B", "COST", "C")
NODE_IP = E.get("NODE_IP", "192.168.110.12")
SSH_USER = E.get("SSH_USER", "netai")
NS = E.get("NS", "dratsn-test")
COUNT = int(E.get("COUNT", "10000"))
TAI_OFF = int(E.get("TAI_OFF_NS", "0"))
FIRST = int(E.get("FIRST_RUN", "1"))
DST = "192.168.1.11"
PATHS = [("tsn", "mock-vplc", 4840), ("cni", "mock-vplc", 9999), ("noprog", "vplc-baseline", 4840)]
if len(sys.argv) > 4:
    PATHS = [p for p in PATHS if p[0] in sys.argv[4].split()]
RAW = os.path.join(out, "raw"); os.makedirs(RAW, exist_ok=True)
SSH = ["sshpass", "-e", "ssh", "-o", "StrictHostKeyChecking=accept-new", "-o", "ControlMaster=auto",
       "-o", "ControlPath=/tmp/dratsn-e5-ssh-%h", "-o", "ControlPersist=30m", f"{SSH_USER}@{NODE_IP}"]
ENV = dict(os.environ, SSHPASS=E["SSH_PASS"])


def sudo(cmd, timeout=600):
    q = "'" + cmd.replace("'", "'\"'\"'") + "'"
    return subprocess.run(SSH + [f"sudo -S -p '' bash -c {q}"], input=E["SSH_PASS"] + "\n",
                          capture_output=True, text=True, timeout=timeout, env=ENV)


def kexec(pod, cmd, timeout=900):
    return subprocess.run(["kubectl", "exec", "-n", NS, pod, "--", "sh", "-c", cmd],
                          capture_output=True, text=True, timeout=timeout)


HOOKS = [f"{E.get('TSN_VETH', '')}:ingress", f"{E.get('BASE_VETH', '')}:ingress", "eno1:egress"]


def bpfstats_all():
    """mode C: {'T': (a, b), 'att': {prog_id: [dev:dir:pos]}, 'p': {prog_id: (type, name, cnt, ns)}}"""
    r = sudo("python3 /tmp/e5/bpfstats_all.py " + " ".join(HOOKS))
    d = {"att": {}, "p": {}}
    for line in r.stdout.splitlines():
        f = line.split()
        if f[0] == "T":
            d["T"] = (int(f[1]), int(f[2]))
        elif f[0] == "A":
            d["att"].setdefault(int(f[4]), []).append(f"{f[1]}:{f[2]}:{f[3]}:{f[5]}")
        elif f[0] == "P":
            d["p"][int(f[1])] = (f[2], f[3], int(f[4]), int(f[5]))
    d["byname"] = {}
    for typ, name, c, ns in d["p"].values():
        if name in ("tsn_tx", "tsn_tx_guard"):
            a = d["byname"].setdefault(name, [0, 0]); a[0] += c; a[1] += ns
    return d


def bpfstats():
    if MODE == "C":
        a = bpfstats_all()
        bpfstats.last = a
        return dict({k: tuple(v) for k, v in a["byname"].items()}, T=a["T"])
    r = sudo("python3 /tmp/e5/bpfstats.py")
    d = {}
    for line in r.stdout.splitlines():
        f = line.split()
        if f[0] == "T":
            d["T"] = (int(f[1]), int(f[2]))
        else:
            d[f[0]] = (int(f[2]), int(f[3]))
    return d


def mpstat_avg(text):
    """Average: lines of `mpstat -P ALL 1` -> {cpu: (usr, sys, soft, idle)}."""
    hdr, res = None, {}
    for line in text.splitlines():
        if not line.startswith("Average:"):
            continue
        f = line.split()
        if "%usr" in f:
            hdr = f
            continue
        if hdr and len(f) == len(hdr):
            g = dict(zip(hdr, f))
            res[g["CPU"]] = tuple(float(g[k]) for k in ("%usr", "%sys", "%soft", "%idle"))
    return res


def pcap_rows(path, port):
    r = subprocess.run(["tshark", "-r", path, "-d", f"udp.port=={port},data", "-T", "fields",
                        "-E", "separator=|", "-e", "frame.time_epoch", "-e", "vlan.id", "-e", "data.data"],
                       capture_output=True, text=True)
    rows = {}
    for line in r.stdout.splitlines():
        t, vlan, data = line.split("|")
        h = data.replace(":", "")
        if len(h) < 32 or h[:8].lower() != "54534e31":
            continue
        seq = int(h[8:16], 16)
        sec, _, frac = t.partition(".")
        ns = int(sec) * 10**9 + int((frac + "000000000")[:9])
        rows.setdefault(seq, (ns + TAI_OFF, vlan))
    return rows


meta_path = os.path.join(out, {"A": "meta_a.csv", "C": "meta_c.csv"}.get(MODE, "meta_b.csv"))
fp = wp = None
if MODE == "C":
    pp = os.path.join(out, "progs_c.csv")
    newp = not os.path.exists(pp)
    fp = open(pp, "a", newline=""); wp = csv.writer(fp)
    if newp:
        wp.writerow(["tag", "path", "rate", "run", "prog_id", "type", "name", "hooks", "calls", "run_time_ns",
                     "frames", "send_span_ns"])
newm = not os.path.exists(meta_path)
fm = open(meta_path, "a", newline=""); wm = csv.writer(fm)
if newm:
    wm.writerow(["tag", "path", "rate", "run", "sent", "at_nic", "tagged_at_nic", "cap_dropped", "rate_actual",
                 "t_in_n", "t1_n", "t2_n",
                 "tsn_tx_cnt", "tsn_tx_ns", "guard_cnt", "guard_ns", "stat_t0_ns", "stat_t1_ns", "stat_interval_ns",
                 "send_span_ns", "sender_user_s", "sender_sys_s", "sender_cpu", "cpu_usr", "cpu_sys", "cpu_soft",
                 "all_usr", "all_sys", "all_soft", "duration_s"])
fo = wo = None
if not STATS:
    fo_path = os.path.join(RAW, "overhead.csv")
    newo = not os.path.exists(fo_path)
    fo = open(fo_path, "a", newline=""); wo = csv.writer(fo)
    if newo:
        wo.writerow(["path", "rate", "run", "seq", "t0", "t_in", "t1", "t2", "t_nic"])

for run in range(FIRST, FIRST + runs):
    for rate in rates:
        for path, pod, port in PATHS:
            tag = f"{TAG}-{path}-r{rate}-run{run}"
            filt = (f"(udp and dst host {DST} and dst port {port}) or "
                    f"(vlan and udp and dst host {DST} and dst port {port})")
            sudo("rm -f /tmp/e5/cap.pcap /tmp/e5/cap.err /tmp/e5/mp.txt")
            sudo(f"nohup tcpdump -i eno1 -Q out -nn --time-stamp-precision=nano -B 65536 -w /tmp/e5/cap.pcap "
                 f"'{filt}' > /tmp/e5/cap.err 2>&1 & echo $! > /tmp/e5/cap.pid; "
                 + ("LC_ALL=C nohup mpstat -P ALL 1 > /tmp/e5/mp.txt 2>&1 & echo $! > /tmp/e5/mp.pid" if STATS
                    else "echo > /tmp/e5/mp.pid"))
            time.sleep(2.0)
            b0 = bpfstats() if STATS else {}
            a0 = getattr(bpfstats, "last", None) if MODE == "C" else None
            t_start = time.time()
            cmd = (f"rm -rf /tmp/e5m && mkdir -p /tmp/e5m && "
                   f"cpu=$(cut -d, -f1 /sys/fs/cgroup/cpuset.cpus.effective | cut -d- -f1); "
                   f"echo cpu=$cpu; env ARMS='{DST},{port},{port},m' COUNT={COUNT} RATE={rate} GRACE=1 "
                   f"CPU=$cpu MEASURE_DIR=/tmp/e5m /tmp/mock_vplc; times")
            r = kexec(pod, cmd)
            dur = time.time() - t_start
            b1 = bpfstats() if STATS else {}
            a1 = getattr(bpfstats, "last", None) if MODE == "C" else None
            time.sleep(0.5)
            sudo("kill -INT $(cat /tmp/e5/cap.pid) $(cat /tmp/e5/mp.pid) 2>/dev/null; sleep 1.5; chmod 644 /tmp/e5/cap.pcap")
            m = re.search(r"cpu=(\d+)", r.stdout); cpu = m.group(1) if m else ""
            tl = [l for l in r.stdout.splitlines() if re.match(r"^\d+m[\d.]+s \d+m[\d.]+s$", l.strip())]
            sec = lambda s: int(s.split("m")[0]) * 60 + float(s.split("m")[1].rstrip("s"))
            u = s_ = ""
            if len(tl) >= 2:
                u, s_ = (sec(x) for x in tl[1].split())
            # files
            lp = os.path.join(RAW, f"{tag}.pcap")
            subprocess.run(["sshpass", "-e", "scp", "-o", "ControlPath=/tmp/dratsn-e5-ssh-%h",
                            f"{SSH_USER}@{NODE_IP}:/tmp/e5/cap.pcap", lp], env=ENV, capture_output=True)
            err = sudo("cat /tmp/e5/cap.err").stdout
            dm = re.search(r"(\d+) packets dropped by kernel", err)
            mp = mpstat_avg(sudo("cat /tmp/e5/mp.txt").stdout) if STATS else {}
            sendp = os.path.join(RAW, f"{tag}.send.csv")
            subprocess.run(["kubectl", "cp", "-n", NS, f"{pod}:/tmp/e5m/send.csv", sendp], capture_output=True)
            t0 = {int(a): int(b) for a, b in (l.split(",") for l in open(sendp).read().split()[1:])}
            tin, t1, t2 = {}, {}, {}
            if not STATS:
                since = min(t0.values()) - 1
                for line in sudo(f"python3 /tmp/e5/dump_ts.py {since}").stdout.splitlines():
                    f_ = line.split(",")
                    if f_[0] == "TX":
                        if int(f_[2]): t1[int(f_[1])] = int(f_[2])
                        if int(f_[3]): t2[int(f_[1])] = int(f_[3])
                    elif f_[0] == "IN" and int(f_[2]):
                        tin[int(f_[1])] = int(f_[2])
                if path != "tsn":   # t1/t2 belong to the tsn path only; anything else is a stale slot
                    t1, t2 = {}, {}
            nic = pcap_rows(lp, port)
            if wo:
                for seq in sorted(t0):
                    n_ = nic.get(seq)
                    wo.writerow([path, rate, run, seq, t0[seq], tin.get(seq, ""), t1.get(seq, ""), t2.get(seq, ""),
                                 n_[0] if n_ else ""])
                fo.flush()
            span = max(t0.values()) - min(t0.values())
            ract = (len(t0) - 1) / span * 1e9 if span > 0 else 0
            dd = lambda k, i: (b1.get(k, (0, 0))[i] - b0.get(k, (0, 0))[i])
            c = mp.get(cpu, ("", "", "", "")); a = mp.get("all", ("", "", "", ""))
            tagged = sum(1 for v in nic.values() if v[1])
            T0, T1 = b0.get("T", (0, 0)), b1.get("T", (0, 0))
            st0, st1 = (T0[0] + T0[1]) // 2, (T1[0] + T1[1]) // 2
            wm.writerow([TAG, path, rate, run, len(t0), len(nic), tagged, dm.group(1) if dm else "", f"{ract:.2f}",
                         len(tin), len(t1), len(t2),
                         dd("tsn_tx", 0), dd("tsn_tx", 1), dd("tsn_tx_guard", 0), dd("tsn_tx_guard", 1),
                         st0 or "", st1 or "", (st1 - st0) if STATS else "", span,
                         u, s_, cpu, c[0], c[1], c[2], a[0], a[1], a[2], f"{dur:.1f}"])
            fm.flush()
            if wp:
                hooks = {**a0["att"], **a1["att"]}
                for pid, (typ, name, c1, n1) in sorted(a1["p"].items()):
                    _, _, c0, n0 = a0["p"].get(pid, (typ, name, 0, 0))
                    if c1 - c0 > 0:
                        wp.writerow([TAG, path, rate, run, pid, typ, name, ";".join(hooks.get(pid, [])), c1 - c0, n1 - n0,
                                     len(t0), span])
                fp.flush()
            print(f"  {tag}: sent {len(t0)} ({ract:.1f}/s) nic {len(nic)} tagged {tagged} t_in {len(tin)} t1 {len(t1)} "
                  f"t2 {len(t2)} drop {dm.group(1) if dm else '?'} tx_cnt {dd('tsn_tx', 0)} guard_cnt {dd('tsn_tx_guard', 0)} "
                  f"({dur:.0f}s)", flush=True)
