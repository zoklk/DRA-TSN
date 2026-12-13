#!/usr/bin/env python3
"""E6: one (load, run) capture -> rows of taprio_load.csv + one row of runs.csv.

usage: parse.py OUT LOAD RUN TAG BASE_NS TAI_OFF_NS CYCLE_NS GATE_NS DROPPED IT_TARGET_MBPS [GUARD_NS]
phase_ns = (t_tap + TAI_OFF - BASE_NS) mod CYCLE   (t_tap = packet-tap stamp on
eno1 egress, CLOCK_REALTIME; BASE_NS is the taprio base-time in CLOCK_TAI)
in_window = phase_ns < GATE_NS (allocated TSN window [0, GATE))
in_guard  = GATE_NS - GUARD_NS <= phase_ns < GATE_NS (emitted inside the guard band,
            where all gates are closed; 0 when GUARD_NS = 0)
"""
import csv, json, os, subprocess, sys

out, load, run, tag = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
base, off, cyc, gate = (int(x) for x in sys.argv[5:9])
dropped, target = sys.argv[9], sys.argv[10]
guard = int(sys.argv[11]) if len(sys.argv) > 11 else 0
raw = os.path.join(out, "raw")
r = subprocess.run(["tshark", "-r", os.path.join(raw, f"{tag}.pcap"), "-d", "udp.port==4840,data", "-T", "fields",
                    "-E", "separator=|", "-e", "frame.time_epoch", "-e", "vlan.id", "-e", "vlan.priority", "-e", "data.data"],
                   capture_output=True, text=True)
seen = {}
for line in r.stdout.splitlines():
    t, vlan, pcp, data = line.split("|")
    h = data.replace(":", "")
    if len(h) < 16 or h[:8].lower() != "54534e31":
        continue
    seq = int(h[8:16], 16)
    sec, _, frac = t.partition(".")
    ns = int(sec) * 10**9 + int((frac + "000000000")[:9])
    seen.setdefault(seq, (ns, vlan, pcp))
sent = sum(1 for _ in open(os.path.join(raw, f"{tag}.send.csv"))) - 1
p = os.path.join(out, "taprio_load.csv")
new = not os.path.exists(p)
with open(p, "a", newline="") as f:
    w = csv.writer(f)
    if new:
        w.writerow(["load", "run", "seq", "phase_ns", "in_window", "in_guard", "vlan", "pcp"])
    for seq in sorted(seen):
        ns, vlan, pcp = seen[seq]
        ph = (ns + off - base) % cyc
        w.writerow([load, run, seq, ph, 1 if ph < gate else 0, 1 if guard and gate - guard <= ph < gate else 0, vlan, pcp])
it = ["", "", "", ""]
jp = os.path.join(raw, f"{tag}.iperf.json")
if os.path.exists(jp):
    try:
        d = json.load(open(jp))["end"]
        snt = d.get("sum_sent") or d.get("sum")
        rcv = d.get("sum_received") or d.get("sum")
        it = [round(snt["bits_per_second"] / 1e6, 1), round(rcv["bits_per_second"] / 1e6, 1),
              rcv.get("lost_packets", ""), rcv.get("packets", "")]
    except Exception as e:
        it = [f"err:{type(e).__name__}", "", "", ""]
with open(os.path.join(out, "runs.csv"), "a", newline="") as f:
    csv.writer(f).writerow([load, run, sent, len(seen), dropped, target] + it)
inw = sum(1 for v in seen.values() if (v[0] + off - base) % cyc < gate)
print(f"  {tag}: sent {sent} at_nic {len(seen)} in_window {inw} drop {dropped} it {it}", flush=True)
