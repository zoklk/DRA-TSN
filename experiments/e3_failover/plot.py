#!/usr/bin/env python3
"""E3 figure: (a) where the pod went after the node stop, by arm;
(b) ECDF of time from node stop to the replacement pod Ready, by arm,
with the node NotReady detection time for reference."""
import csv, os, sys
from collections import Counter
import numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from thesis_colors import BLUE, GREY, INK, GRID, HATCH, GREY_LS, DPI, RC
plt.rcParams.update({"font.size": 10, **RC})

run = sys.argv[1]
env = dict(l.strip().split("=", 1) for l in open(os.path.join(run, "run.env")) if "=" in l)
rows = list(csv.DictReader(open(os.path.join(run, "failover.csv"))))
stream = env["stream_nodes"].split()
COL = {"dratsn": BLUE, "label": GREY}
NAME = {"dratsn": "DRA-TSN claim", "label": "label (nodeSelector)"}

fig, (a1, a2) = plt.subplots(1, 2, figsize=(9, 3.3))
x = np.arange(2); w = 0.36
for k, arm in enumerate(("label", "dratsn")):
    rs = [r for r in rows if r["arm"] == arm]
    on = sum(1 for r in rs if r["to_has_stream"] == "yes"); off = len(rs) - on
    b = a1.bar(x + (k - 0.5) * w, [on, off], w, color=COL[arm], hatch=HATCH if arm == "label" else None,
               edgecolor="white", lw=0, label=f"{NAME[arm]} (N={len(rs)})")
    a1.bar_label(b, fontsize=8, color=INK)
a1.set_xticks(x, ["stream node\n(TSN path)", "node without stream\n(no TSN path)"])
a1.set_ylabel("re-placements"); a1.set_title("(a) re-placement target", fontsize=10)
a1.legend(fontsize=8, frameon=False); a1.grid(axis="y", color=GRID); a1.set_axisbelow(True)
a1.set_ylim(0, max(1, len(rows) // 2) * 1.25)

for arm in ("label", "dratsn"):
    xs = np.sort([float(r["t_running"]) / 1000 for r in rows if r["arm"] == arm and r["t_running"]])
    a2.step(xs, np.arange(1, len(xs) + 1) / len(xs), where="post", color=COL[arm],
            ls=GREY_LS if arm == "label" else "-", label=NAME[arm])
nr = np.sort([float(r["t_notready"]) / 1000 for r in rows if r["arm"] == "dratsn" and r["t_notready"]])
a2.step(nr, np.arange(1, len(nr) + 1) / len(nr), where="post", color=INK, lw=0.8, ls=":", label="node NotReady")
a2.set_xlabel("time from node stop (s)"); a2.set_ylabel("ECDF")
a2.set_title("(b) node stop → replacement Ready", fontsize=10)
a2.legend(fontsize=8, frameon=False); a2.grid(color=GRID); a2.set_axisbelow(True)
fig.tight_layout()
out = os.path.join(run, "fig_e3_failover.png")
fig.savefig(out, dpi=DPI, bbox_inches="tight"); print("wrote", out)
