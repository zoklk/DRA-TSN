#!/usr/bin/env python3
"""E1 figure: (a) pods per node by arm, (b) placement-time ECDF by arm.
   ../.venv/bin/python plot.py results/<RUN>   -> results/<RUN>/fig_e1_placement.png"""
import csv, os, sys
from collections import Counter
import numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from thesis_colors import BLUE, GREY, INK, GRID, HATCH, GREY_LS, DPI, RC
plt.rcParams.update({"font.size": 10, **RC})

run = sys.argv[1]
env = dict(l.strip().split("=", 1) for l in open(os.path.join(run, "run.env")) if "=" in l)
stream = env["stream_nodes"].split()
rows = list(csv.DictReader(open(os.path.join(run, "placement.csv"))))
nodes = sorted({r["node"] for r in rows} | set(env["tsn_nodes"].split()))
arms = [("baseline", "no claim", GREY), ("dratsn", "DRA-TSN claim", BLUE)]

fig, (a1, a2) = plt.subplots(1, 2, figsize=(9.0, 3.4))
x = np.arange(len(nodes)); w = 0.36
for k, (a, lab, col) in enumerate(arms):
    c = Counter(r["node"] for r in rows if r["arm"] == a)
    b = a1.bar(x + (k - 0.5) * w, [c.get(n, 0) for n in nodes], w, color=col,
               hatch=HATCH if a == "baseline" else None, edgecolor="white", lw=0,
               label=f"{lab} (N={sum(c.values())})")
    a1.bar_label(b, fmt="%d", fontsize=8, color=INK)
a1.set_xticks(x, [n + ("\n(stream)" if n in stream else "\n(no stream)") for n in nodes])
a1.set_ylabel("pods placed"); a1.set_title("(a) placement by node", fontsize=10)
a1.legend(frameon=False, fontsize=8); a1.grid(axis="y", color=GRID); a1.set_axisbelow(True)
a1.set_ylim(0, max(Counter((r["arm"], r["node"]) for r in rows).values()) * 1.3)

for a, lab, col in arms:
    xs = np.sort([float(r["sched_ms"]) for r in rows if r["arm"] == a and r["node"] != "UNSCHEDULED"])
    a2.step(xs, np.arange(1, len(xs) + 1) / len(xs), where="post", color=col,
            ls=GREY_LS if a == "baseline" else "-", label=lab)
a2.set_xlabel("placement time (ms)"); a2.set_ylabel("ECDF")
a2.set_title("(b) create → bound", fontsize=10)
a2.legend(frameon=False, fontsize=8); a2.grid(color=GRID); a2.set_axisbelow(True)
fig.tight_layout()
out = os.path.join(run, "fig_e1_placement.png"); fig.savefig(out, dpi=DPI, bbox_inches="tight")
print("wrote", out)
