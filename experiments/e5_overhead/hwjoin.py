#!/usr/bin/env python3
"""Join the hardware cross-check: raw/hw.csv (seq,t_user,t_sw,t_hw from the
socket error queue) + raw/hw.pcap (packet-tap stamps) -> hwcheck.csv
  seq,t_user_ns,t_tap_ns,t_sw_ns,t_hw_ns
and raw/phc2sys.log -> phc2sys_offsets.csv (PHC - CLOCK_REALTIME residual, ns)."""
import csv, os, re, subprocess, sys

out = sys.argv[1]
raw = os.path.join(out, "raw")
tap = {}
r = subprocess.run(["tshark", "-r", os.path.join(raw, "hw.pcap"), "-d", "udp.port==9998,data", "-T", "fields",
                    "-E", "separator=|", "-e", "frame.time_epoch", "-e", "data.data"], capture_output=True, text=True)
for line in r.stdout.splitlines():
    t, data = line.split("|")
    h = data.replace(":", "")
    if len(h) >= 16 and h[:8].lower() == "54534e31":
        sec, _, frac = t.partition(".")
        tap.setdefault(int(h[8:16], 16), int(sec) * 10**9 + int((frac + "000000000")[:9]))
rows = list(csv.DictReader(open(os.path.join(raw, "hw.csv"))))
with open(os.path.join(out, "hwcheck.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["seq", "t_user_ns", "t_tap_ns", "t_sw_ns", "t_hw_ns"])
    for x in rows:
        s = int(x["seq"])
        w.writerow([s, x["t_user_ns"], tap.get(s, ""), x["t_sw_ns"], x["t_hw_ns"]])
offs = []
for line in open(os.path.join(raw, "phc2sys.log")):
    m = re.search(r"offset\s+(-?\d+)\s+s(\d)", line)
    if m:
        offs.append((int(m.group(2)), int(m.group(1))))
with open(os.path.join(out, "phc2sys_offsets.csv"), "w", newline="") as f:
    w = csv.writer(f); w.writerow(["i", "servo_state", "offset_ns"])
    for i, (st, o) in enumerate(offs):
        w.writerow([i, st, o])
print(f"hwjoin: {len(rows)} frames, tap {len(tap)}, phc2sys samples {len(offs)}")
