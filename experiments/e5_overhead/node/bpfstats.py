#!/usr/bin/env python3
"""Run as root on the TSN node. Print one line per DRA-TSN program name:
  <name> <n_progs> <run_cnt_sum> <run_time_ns_sum>
from `bpftool prog show -j` (needs sysctl kernel.bpf_stats_enabled=1).
tsn_tx is attached once per claimed pod veth, so counters are summed by name."""
import json, subprocess
progs = json.loads(subprocess.run(["bpftool", "prog", "show", "-j"], capture_output=True, text=True).stdout)
agg = {}
for p in progs:
    n = p.get("name", "")
    if n in ("tsn_tx", "tsn_tx_guard", "tsn_rx"):
        a = agg.setdefault(n, [0, 0, 0])
        a[0] += 1; a[1] += int(p.get("run_cnt", 0)); a[2] += int(p.get("run_time_ns", 0))
for n in ("tsn_tx", "tsn_tx_guard", "tsn_rx"):
    a = agg.get(n, [0, 0, 0])
    print(n, *a)
