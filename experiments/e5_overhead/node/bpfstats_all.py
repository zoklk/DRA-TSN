#!/usr/bin/env python3
"""Run as root on the TSN node (E5 measurement C, needs kernel.bpf_stats_enabled=1).
argv: <dev>:<dir> ...   e.g. lxcabc:ingress lxcdef:ingress eno1:egress
Prints
  A <dev> <dir> <pos> <prog_id> <name> <kind>   programs attached to that hook, in chain order
                                               (from `bpftool net show dev <dev>`; tcx and legacy tc)
  P <prog_id> <type> <name> <run_cnt> <run_time_ns>   every loaded program with run_cnt > 0
  T <clock_monotonic_ns before> <clock_monotonic_ns after>   bracketing the `bpftool prog show`
Programs are identified by id, not by name (cil_from_container exists once per pod)."""
import json, subprocess, sys, time

j = lambda *a: json.loads(subprocess.run(["bpftool", *a, "-j"], capture_output=True, text=True).stdout or "null")
for arg in sys.argv[1:]:
    dev, want = arg.split(":")
    pos = 0
    for e in j("net", "show", "dev", dev) or []:
        for k, v in e.items():
            if not isinstance(v, list):
                continue
            for p in v:
                if not isinstance(p, dict):
                    continue
                kind = p.get("kind", k)
                if want not in kind:
                    continue
                pid = p.get("prog_id", p.get("id"))
                print("A", dev, want, pos, pid, p.get("name", "?"), kind)
                pos += 1
t_a = time.clock_gettime_ns(time.CLOCK_MONOTONIC)
progs = j("prog", "show")
t_b = time.clock_gettime_ns(time.CLOCK_MONOTONIC)
for p in progs:
    if int(p.get("run_cnt", 0)) > 0:
        print("P", p["id"], p.get("type", "?"), p.get("name", "?") or "?", p.get("run_cnt", 0), p.get("run_time_ns", 0))
print("T", t_a, t_b)
