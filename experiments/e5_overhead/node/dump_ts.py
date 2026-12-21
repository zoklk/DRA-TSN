#!/usr/bin/env python3
"""Run as root on the TSN node. Dump the eBPF TX timeline maps as CSV on stdout:
  TX,<seq>,<t1_ns>,<t2_ns>   from /sys/fs/bpf/tsn/tx_ts
  IN,<seq>,<t_in_ns>         from /sys/fs/bpf/tsn/tx_ts_in (measurement build only)
Each timestamp < argv[1] (ns, CLOCK_TAI) is printed as 0, so stale values left in
a slot by an earlier measurement are dropped field by field (the cni and noprog
measurements reuse the seq slots of the tsn one). Rows with no field left are
omitted. Parsing logic from scripts/measure-roundtrip.sh.
"""
import json, os, struct, subprocess, sys

since = int(sys.argv[1]) if len(sys.argv) > 1 else 0


def dump(n):
    return json.loads(subprocess.run(["bpftool", "map", "dump", "pinned", "/sys/fs/bpf/tsn/" + n, "-j"],
                                     capture_output=True, text=True).stdout)


def ai(x):
    return int(x, 16) if isinstance(x, str) else int(x)


def pk(k):
    if isinstance(k, list):
        return int.from_bytes(bytes(ai(b) for b in k), "little")
    if isinstance(k, dict):
        return ai(next(iter(k.values())))
    return ai(k)


def pv(v, f):
    if isinstance(v, dict):
        if all(x in v for x in f):
            return [ai(v[x]) for x in f]
        if "value" in v:
            return pv(v["value"], f)
    if isinstance(v, (int, str)) and len(f) == 1:
        return [ai(v)]
    if isinstance(v, list):
        return list(struct.unpack_from("<%dQ" % len(f), bytes(ai(x) for x in v)))
    return None


out = sys.stdout
for name, fields, tag in (("tx_ts", ["t1", "t2"], "TX"), ("tx_ts_in", ["t_in"], "IN")):
    if not os.path.exists("/sys/fs/bpf/tsn/" + name):
        continue
    for e in dump(name):
        f = e.get("formatted", e)
        ts = pv(f.get("value", e.get("value")), fields)
        if not ts:
            continue
        ts = [t if t >= since else 0 for t in ts]
        if any(ts):
            out.write(f"{tag},{pk(f.get('key', e.get('key')))}," + ",".join(map(str, ts)) + "\n")
