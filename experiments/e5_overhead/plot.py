#!/usr/bin/env python3
"""E5 figure: (a) Pod -> NIC time (t0 -> t_nic) by path, p50 with p99/p99.9 marks, per rate;
(b) TSN-path segments (t0->t1, t1->t2, t2->t_nic) p50 and p99 per rate."""
import csv, os, sys
import numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

run = sys.argv[1]
seg = list(csv.DictReader(open(os.path.join(run, "segments.csv"))))
# segments.csv holds per-run quantiles; pool per-frame data instead for exact quantiles
import gzip
D = {}
with gzip.open(os.path.join(run, "overhead.csv.gz"), "rt") as f:
    for r in csv.DictReader(f):
        k = (r["path"], int(r["rate"]))
        d = D.setdefault(k, {"t0-t_nic": [], "t0-t1": [], "t1-t2": [], "t2-t_nic": []})
        for a, b in (("t0", "t_nic"), ("t0", "t1"), ("t1", "t2"), ("t2", "t_nic")):
            if r[a] and r[b]:
                d[f"{a}-{b}"].append((int(r[b]) - int(r[a])) / 1000)
rates = sorted({k[1] for k in D})
paths = [("noprog", "CNI, no program", "#bbbbbb"), ("cni", "CNI, claimed pod", "#7f7f7f"), ("tsn", "TSN path (eBPF)", "#1765d6")]
fig, (a1, a2) = plt.subplots(1, 2, figsize=(9.5, 3.4), dpi=300)
x = np.arange(len(rates)); w = 0.26
for i, (p, name, col) in enumerate(paths):
    p50 = [np.percentile(D[(p, r)]["t0-t_nic"], 50) if D.get((p, r)) and D[(p, r)]["t0-t_nic"] else np.nan for r in rates]
    p99 = [np.percentile(D[(p, r)]["t0-t_nic"], 99) if D.get((p, r)) and D[(p, r)]["t0-t_nic"] else np.nan for r in rates]
    p999 = [np.percentile(D[(p, r)]["t0-t_nic"], 99.9) if D.get((p, r)) and D[(p, r)]["t0-t_nic"] else np.nan for r in rates]
    xs = x + (i - 1) * w
    a1.bar(xs, p50, w, color=col, label=f"{name} p50")
    a1.scatter(xs, p99, marker="_", s=120, color="black", zorder=3, label="p99" if i == 0 else None)
    a1.scatter(xs, p999, marker="x", s=18, color="black", zorder=3, label="p99.9" if i == 0 else None)
a1.set_xticks(x, [f"{r:,} fps" for r in rates]); a1.set_ylabel("pod send → NIC tap (µs)")
a1.set_title("(a) time inside the node, by path", fontsize=10); a1.legend(fontsize=7, frameon=False); a1.grid(axis="y", alpha=.3)
segs = [("t0-t1", "pod → veth (t0→t1)", "#9ecae1"), ("t1-t2", "eBPF tag + redirect (t1→t2)", "#1765d6"), ("t2-t_nic", "NIC hook → tap (t2→t_nic)", "#08306b")]
bottom = np.zeros(len(rates))
for k, name, col in segs:
    v = np.array([np.percentile(D[("tsn", r)][k], 50) if D.get(("tsn", r)) and D[("tsn", r)][k] else 0 for r in rates])
    a2.bar(x, v, 0.5, bottom=bottom, color=col, label=f"{name} p50")
    bottom += v
a2.set_xticks(x, [f"{r:,} fps" for r in rates]); a2.set_ylabel("µs")
a2.set_title("(b) TSN path by segment (p50)", fontsize=10); a2.legend(fontsize=7, frameon=False); a2.grid(axis="y", alpha=.3)
fig.tight_layout()
out = os.path.join(run, "fig_e5_overhead.png"); fig.savefig(out); print("wrote", out)
