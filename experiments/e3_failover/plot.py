#!/usr/bin/env python3
"""E3 figure: (a) where the pod went after the node stop, by arm;
(b) ECDF of time from node stop to the replacement pod Ready, by arm,
with the node NotReady detection time for reference."""
import csv, os, sys
from collections import Counter
import numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

run = sys.argv[1]
env = dict(l.strip().split("=", 1) for l in open(os.path.join(run, "run.env")) if "=" in l)
rows = list(csv.DictReader(open(os.path.join(run, "failover.csv"))))
stream = env["stream_nodes"].split()
COL = {"dratsn": "#1765d6", "label": "#7f7f7f"}
NAME = {"dratsn": "DRA-TSN claim", "label": "label (nodeSelector)"}

fig, (a1, a2) = plt.subplots(1, 2, figsize=(9, 3.3), dpi=300)
x = np.arange(2); w = 0.36
for k, arm in enumerate(("label", "dratsn")):
    rs = [r for r in rows if r["arm"] == arm]
    on = sum(1 for r in rs if r["to_has_stream"] == "yes"); off = len(rs) - on
    b = a1.bar(x + (k - 0.5) * w, [on, off], w, color=COL[arm], hatch="//" if arm == "label" else None,
               edgecolor="white", label=f"{NAME[arm]} (N={len(rs)})")
    a1.bar_label(b, fontsize=8)
a1.set_xticks(x, ["stream node\n(TSN path)", "node without stream\n(no TSN path)"])
a1.set_ylabel("re-placements"); a1.set_title("(a) re-placement target", fontsize=10)
a1.legend(fontsize=8, frameon=False); a1.grid(axis="y", alpha=.3)
a1.set_ylim(0, max(1, len(rows) // 2) * 1.25)

for arm in ("label", "dratsn"):
    xs = np.sort([float(r["t_running"]) / 1000 for r in rows if r["arm"] == arm and r["t_running"]])
    a2.step(xs, np.arange(1, len(xs) + 1) / len(xs), where="post", color=COL[arm],
            ls="--" if arm == "label" else "-", label=NAME[arm])
nr = np.sort([float(r["t_notready"]) / 1000 for r in rows if r["arm"] == "dratsn" and r["t_notready"]])
a2.step(nr, np.arange(1, len(nr) + 1) / len(nr), where="post", color="#bbbbbb", lw=1, label="node NotReady")
a2.set_xlabel("time from node stop (s)"); a2.set_ylabel("ECDF")
a2.set_title("(b) node stop → replacement Ready", fontsize=10)
a2.legend(fontsize=8, frameon=False); a2.grid(alpha=.3)
fig.tight_layout()
out = os.path.join(run, "fig_e3_failover.png")
fig.savefig(out); print("wrote", out)
