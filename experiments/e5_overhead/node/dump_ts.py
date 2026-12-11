#!/usr/bin/env python3
"""Run as root on the TSN node. Dump the eBPF timeline maps as CSV on stdout:
  TX,<seq>,<t1_ns>,<t2_ns>   from /sys/fs/bpf/tsn/tx_ts
  RX,<seq>,<t3_ns>           from /sys/fs/bpf/tsn/rx_ts
Only slots with a timestamp >= argv[1] (ns, CLOCK_TAI) are printed, so stale
slots from earlier runs are dropped. Parsing logic from scripts/measure-roundtrip.sh.
"""
import json, struct, subprocess, sys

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
    if isinstance(v, list):
        return list(struct.unpack_from("<%dQ" % len(f), bytes(ai(x) for x in v)))
    return None


out = sys.stdout
for name, fields, tag in (("tx_ts", ["t1", "t2"], "TX"), ("rx_ts", ["t3"], "RX")):
    for e in dump(name):
        f = e.get("formatted", e)
        ts = pv(f.get("value", e.get("value")), fields)
        if ts and max(ts) >= since and any(ts):
            out.write(f"{tag},{pk(f.get('key', e.get('key')))}," + ",".join(map(str, ts)) + "\n")
