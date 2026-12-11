#!/usr/bin/env python3
"""E5 measurement driver (run from alpha-m1 by run.sh).

Usage: e5.py <out_dir> <runs> <rates>      e.g. e5.py results/paper4 5 "100 1000 10000"
Env:   SSH_PASS, NODE_IP (TSN node mgmt IP), NS, COUNT (frames per measurement),
       FIRST_RUN (default 1), TAI_OFF_NS (CLOCK_TAI - CLOCK_REALTIME on the node)

One measurement = (path, rate, run), COUNT frames from mock_vplc in a pod on the
TSN node, payload magic|seq|t0 (t0 = pod CLOCK_TAI just before sendto):
  tsn     claimed pod (mock-vplc) -> stream dst 192.168.1.11:4840
          eBPF fast path: t1 (veth, tsn_tx), t2 (NIC egress, tsn_tx_guard)
  cni     same claimed pod -> 192.168.1.11:9999 (no stream; tsn_tx misses,
          cilium/host path)
  noprog  claimless pod (vplc-baseline, no DRA-TSN program on its veth)
          -> 192.168.1.11:4840 (cilium/host path)
t_nic for all paths: packet-tap stamp of tcpdump on the NIC egress
(--time-stamp-precision=nano, CLOCK_REALTIME, converted with TAI_OFF_NS).
Also per measurement: BPF run_cnt/run_time_ns deltas (kernel.bpf_stats_enabled),
mpstat per-CPU utilisation, user/sys CPU time of the sender (sh `times`),
tcpdump drop counters, and the number of frames seen at the NIC.

Output (appended): <out>/raw/overhead.csv  path,rate,run,seq,t0,t1,t2,t_nic,t3,t4
                   <out>/meta.csv          one row per measurement
Order inside a run: for each rate, tsn -> cni -> noprog (interleaved so slow
drift affects all paths alike).
"""
import csv, os, re, subprocess, sys, time

out, runs, rates = sys.argv[1], int(sys.argv[2]), [int(x) for x in sys.argv[3].split()]
E = os.environ
NODE_IP = E.get("NODE_IP", "192.168.110.12")
NS = E.get("NS", "dratsn-test")
COUNT = int(E.get("COUNT", "10000"))
TAI_OFF = int(E.get("TAI_OFF_NS", "0"))
FIRST = int(E.get("FIRST_RUN", "1"))
DST = "192.168.1.11"
PATHS = [("tsn", "mock-vplc", 4840), ("cni", "mock-vplc", 9999), ("noprog", "vplc-baseline", 4840)]
RAW = os.path.join(out, "raw"); os.makedirs(RAW, exist_ok=True)
SSH = ["sshpass", "-e", "ssh", "-o", "StrictHostKeyChecking=accept-new", "-o", "ControlMaster=auto",
       "-o", "ControlPath=/tmp/claude-e5-ssh-%h", "-o", "ControlPersist=30m", f"netai@{NODE_IP}"]
ENV = dict(os.environ, SSHPASS=E["SSH_PASS"])


def sudo(cmd, timeout=600):
    q = "'" + cmd.replace("'", "'\"'\"'") + "'"
    return subprocess.run(SSH + [f"sudo -S -p '' bash -c {q}"], input=E["SSH_PASS"] + "\n",
                          capture_output=True, text=True, timeout=timeout, env=ENV)


def kexec(pod, cmd, timeout=900):
    return subprocess.run(["kubectl", "exec", "-n", NS, pod, "--", "sh", "-c", cmd],
                          capture_output=True, text=True, timeout=timeout)


def bpfstats():
    r = sudo("python3 /tmp/e5/bpfstats.py")
    d = {}
    for line in r.stdout.splitlines():
        n, k, c, t = line.split()
        d[n] = (int(c), int(t))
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


meta_path = os.path.join(out, "meta.csv")
newm = not os.path.exists(meta_path)
fm = open(meta_path, "a", newline=""); wm = csv.writer(fm)
if newm:
    wm.writerow(["path", "rate", "run", "sent", "at_nic", "tagged_at_nic", "cap_dropped", "echoed", "t1_n", "t2_n",
                 "tsn_tx_cnt", "tsn_tx_ns", "guard_cnt", "guard_ns", "rx_cnt", "rx_ns",
                 "sender_user_s", "sender_sys_s", "sender_cpu", "cpu_usr", "cpu_sys", "cpu_soft", "all_usr", "all_sys", "all_soft",
                 "duration_s"])
fo_path = os.path.join(RAW, "overhead.csv")
newo = not os.path.exists(fo_path)
fo = open(fo_path, "a", newline=""); wo = csv.writer(fo)
if newo:
    wo.writerow(["path", "rate", "run", "seq", "t0", "t1", "t2", "t_nic", "t3", "t4"])

for run in range(FIRST, FIRST + runs):
    for rate in rates:
        for path, pod, port in PATHS:
            tag = f"{path}-r{rate}-run{run}"
            filt = (f"(udp and dst host {DST} and dst port {port}) or "
                    f"(vlan and udp and dst host {DST} and dst port {port})")
            sudo("rm -f /tmp/e5/cap.pcap /tmp/e5/cap.err /tmp/e5/mp.txt")
            sudo(f"nohup tcpdump -i eno1 -Q out -nn --time-stamp-precision=nano -B 65536 -w /tmp/e5/cap.pcap "
                 f"'{filt}' > /tmp/e5/cap.err 2>&1 & echo $! > /tmp/e5/cap.pid; "
                 f"LC_ALL=C nohup mpstat -P ALL 1 > /tmp/e5/mp.txt 2>&1 & echo $! > /tmp/e5/mp.pid")
            time.sleep(2.0)
            b0 = bpfstats()
            t_start = time.time()
            cmd = (f"rm -rf /tmp/e5m && mkdir -p /tmp/e5m && "
                   f"cpu=$(cut -d, -f1 /sys/fs/cgroup/cpuset.cpus.effective | cut -d- -f1); "
                   f"echo cpu=$cpu; env ARMS='{DST},{port},{port},m' COUNT={COUNT} RATE={rate} GRACE=1 "
                   f"CPU=$cpu MEASURE_DIR=/tmp/e5m /tmp/mock_vplc; times")
            r = kexec(pod, cmd)
            dur = time.time() - t_start
            b1 = bpfstats()
            time.sleep(0.5)
            sudo("kill -INT $(cat /tmp/e5/cap.pid) $(cat /tmp/e5/mp.pid); sleep 1.5; chmod 644 /tmp/e5/cap.pcap")
            m = re.search(r"cpu=(\d+)", r.stdout); cpu = m.group(1) if m else ""
            tl = [l for l in r.stdout.splitlines() if re.match(r"^\d+m[\d.]+s \d+m[\d.]+s$", l.strip())]
            sec = lambda s: int(s.split("m")[0]) * 60 + float(s.split("m")[1].rstrip("s"))
            u = s_ = ""
            if len(tl) >= 2:
                u, s_ = (sec(x) for x in tl[1].split())
            echoed = re.search(r"echoed-back (\d+)", r.stderr)
            # files
            lp = os.path.join(RAW, f"{tag}.pcap")
            subprocess.run(["sshpass", "-e", "scp", "-o", "ControlPath=/tmp/claude-e5-ssh-%h",
                            f"netai@{NODE_IP}:/tmp/e5/cap.pcap", lp], env=ENV, capture_output=True)
            err = sudo("cat /tmp/e5/cap.err").stdout
            dm = re.search(r"(\d+) packets dropped by kernel", err)
            mp = mpstat_avg(sudo("cat /tmp/e5/mp.txt").stdout)
            sendp = os.path.join(RAW, f"{tag}.send.csv"); recvp = os.path.join(RAW, f"{tag}.recv.csv")
            subprocess.run(["kubectl", "cp", "-n", NS, f"{pod}:/tmp/e5m/send.csv", sendp], capture_output=True)
            subprocess.run(["kubectl", "cp", "-n", NS, f"{pod}:/tmp/e5m/recv.csv", recvp], capture_output=True)
            t0 = {int(a): int(b) for a, b in (l.split(",") for l in open(sendp).read().split()[1:])}
            t4 = {int(a): int(b) for a, b in (l.split(",") for l in open(recvp).read().split()[1:])} if os.path.exists(recvp) else {}
            t1 = t2 = t3 = {}
            if path == "tsn":
                since = min(t0.values()) - 1
                d = sudo(f"python3 /tmp/e5/dump_ts.py {since}").stdout
                t1, t2, t3 = {}, {}, {}
                for line in d.splitlines():
                    f_ = line.split(",")
                    if f_[0] == "TX":
                        if int(f_[2]): t1[int(f_[1])] = int(f_[2])
                        if int(f_[3]): t2[int(f_[1])] = int(f_[3])
                    elif f_[0] == "RX":
                        t3[int(f_[1])] = int(f_[2])
            nic = pcap_rows(lp, port)
            for seq in sorted(t0):
                n_ = nic.get(seq)
                wo.writerow([path, rate, run, seq, t0[seq], t1.get(seq, ""), t2.get(seq, ""),
                             n_[0] if n_ else "", t3.get(seq, ""), t4.get(seq, "")])
            fo.flush()
            dd = lambda k, i: (b1.get(k, (0, 0))[i] - b0.get(k, (0, 0))[i])
            c = mp.get(cpu, ("", "", "", "")); a = mp.get("all", ("", "", "", ""))
            tagged = sum(1 for v in nic.values() if v[1])
            wm.writerow([path, rate, run, len(t0), len(nic), tagged, dm.group(1) if dm else "",
                         echoed.group(1) if echoed else "", len(t1), len(t2),
                         dd("tsn_tx", 0), dd("tsn_tx", 1), dd("tsn_tx_guard", 0), dd("tsn_tx_guard", 1),
                         dd("tsn_rx", 0), dd("tsn_rx", 1), u, s_, cpu, c[0], c[1], c[2], a[0], a[1], a[2], f"{dur:.1f}"])
            fm.flush()
            print(f"  {tag}: sent {len(t0)} nic {len(nic)} tagged {tagged} t1 {len(t1)} t2 {len(t2)} "
                  f"echo {echoed.group(1) if echoed else '-'} drop {dm.group(1) if dm else '?'} "
                  f"tx_cnt {dd('tsn_tx', 0)} cpu{cpu} sys {s_}s ({dur:.0f}s)", flush=True)
