#!/usr/bin/env python3
"""Run as root on the TSN node. Report which build the tsn_tx program attached to
a given host veth is: 'meas' if it references the tx_ts_in map (-DTSN_TS_IN),
'deploy' if not, 'none' if no tsn_tx is attached there. argv[1] = veth name."""
import json, subprocess, sys
dev = sys.argv[1]
j = lambda *a: json.loads(subprocess.run(["bpftool", *a, "-j"], capture_output=True, text=True).stdout or "null")
maps = {m["id"]: m.get("name", "") for m in j("map", "show")}
ids = []
for e in j("net", "show", "dev", dev) or []:
    for k, v in e.items():
        if k.startswith("tcx") or k == "tc":
            ids += [p.get("prog_id", p.get("id")) for p in v if p.get("name") == "tsn_tx"]
progs = {p["id"]: p for p in j("prog", "show")}
kinds = set()
for i in ids:
    kinds.add("meas" if any(maps.get(m) == "tx_ts_in" for m in progs.get(i, {}).get("map_ids", [])) else "deploy")
print(",".join(sorted(kinds)) or "none")
