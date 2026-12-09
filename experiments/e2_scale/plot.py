#!/usr/bin/env python3
"""E2 figure: mean makespan (95% CI) vs node count, per arm and device count.
   ../.venv/bin/python plot.py results/<RUN>  -> results/<RUN>/fig_e2_scale.png"""
import csv, os, sys
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from thesis_colors import BLUE, GREY, GRID, GREY_LS, DPI, RC
from paperstats import time_stats
plt.rcParams.update({"font.size": 10, **RC})
run = sys.argv[1]
rows = list(csv.DictReader(open(os.path.join(run, "scale.csv"))))
# Optional extra runs (argv[2:]): their cells replace the same cells of the main run
# (used when C2 needs more repeats for a cell; procedures.md E2).
EXTRA = sys.argv[2:]
for ex in EXTRA:
    xr = list(csv.DictReader(open(os.path.join(ex, "scale.csv"))))
    xc = {(r["nodes"], r["devices"]) for r in xr}
    rows = [r for r in rows if (r["nodes"], r["devices"]) not in xc] + xr
Ns = sorted({int(r["nodes"]) for r in rows}); Ds = sorted({int(r["devices"]) for r in rows})
fig, ax = plt.subplots(figsize=(5.6, 3.6))
mk = {Ds[0]: "o", Ds[-1]: "s"}
for a, col, ls, lab in (("baseline", GREY, GREY_LS, "no claim"), ("dratsn", BLUE, "-", "DRA-TSN claim")):
    for D in Ds:
        m, lo, hi = [], [], []
        for N in Ns:
            s = time_stats([float(r["makespan_ms"]) for r in rows if r["arm"] == a and int(r["nodes"]) == N
                            and int(r["devices"]) == D and r["makespan_ms"]])
            m.append(s["mean"]); lo.append(s["mean"] - s["ci_lo"]); hi.append(s["ci_hi"] - s["mean"])
        ax.errorbar(Ns, m, yerr=[lo, hi], color=col, ls=ls, marker=mk[D], ms=5, capsize=3,
                    mfc="white" if D == Ds[-1] else col, label=f"{lab}, {D} streams")
ax.set_xscale("log"); ax.set_xticks(Ns, [str(n) for n in Ns])
ax.set_xlabel("nodes"); ax.set_ylabel("makespan of 10 pods (ms)\nmean ± 95% CI")
ax.grid(color=GRID); ax.set_axisbelow(True); ax.legend(frameon=False, fontsize=8)
fig.tight_layout()
out = os.path.join(run, "fig_e2_scale.png"); fig.savefig(out, dpi=DPI, bbox_inches="tight"); print("wrote", out)
