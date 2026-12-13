#!/usr/bin/env python3
# Render the scalability figure from results/<RUN>/scale.csv.
#   ../.venv/bin/python plot.py results/<RUN>   (default: latest run dir)
# Output: results/<RUN>/fig_scale.png
# Left : placement correctness (on-TSN-node rate) vs cluster size.
# Right: batch makespan (create -> all scheduled) vs cluster size,
#        baseline (no claim) vs DRA-TSN (TSN claim).
import os, sys, csv, glob
import numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from matplotlib.lines import Line2D
from matplotlib.legend_handler import HandlerTuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from thesis_colors import (BLUE, GREY, BLUE_BG, GREY_BG, INK, EDGE, GRID,
                           HATCH, GREY_LS, GREY_MARKER, GREY_PT, DPI, RC)
run = sys.argv[1] if len(sys.argv) > 1 else sorted(glob.glob(os.path.join(HERE, "results", "*")))[-1]

# palette: experiments/thesis_colors.py (shared with every thesis figure)
INK2 = INK
plt.rcParams.update({"font.size": 11, **RC})

rows = list(csv.DictReader(open(os.path.join(run, "scale.csv"))))
Ns = sorted({int(r["nodes"]) for r in rows})
def col(arm, field):
    return [next(float(r[field]) for r in rows if int(r["nodes"]) == n and r["arm"] == arm) for n in Ns]
pods = int(rows[0]["pods"])

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.4, 3.6))
x = np.arange(len(Ns)); w = 0.36

# --- left: correctness ---
b_rate = [100.0 * v / pods for v in col("baseline", "on_tsn")]
d_rate = [100.0 * v / pods for v in col("dratsn", "on_tsn")]
b1 = ax1.bar(x - w/2, b_rate, w, color=GREY, hatch=HATCH, edgecolor="white", lw=0,
             label="baseline (no claim)")
b2 = ax1.bar(x + w/2, d_rate, w, color=BLUE, label="DRA-TSN (TSN claim)")
ax1.bar_label(b1, fmt="%.0f%%", fontsize=8.5, color=INK2)
ax1.bar_label(b2, fmt="%.0f%%", fontsize=8.5, color=INK2)
ax1.set_xticks(x, [str(n) for n in Ns])
ax1.set_xlabel("cluster size (fake nodes, KWOK)")
ax1.set_ylabel("pods on TSN-capable nodes (%)")
ax1.set_ylim(0, 128)
ax1.axhline(100, color=INK2, lw=0.8, ls=":")
ax1.set_title(f"Placement correctness ({pods} pods / run)", fontsize=11)
ax1.grid(axis="y", color=GRID); ax1.set_axisbelow(True)
over = {int(r["nodes"]): r["overflow_pending"] for r in rows if r["arm"] == "dratsn"}
note = ("capacity+1 pod stays Pending at every N"
        if all(v == "yes" for v in over.values())
        else "overflow leak at: " + ",".join(str(n) for n, v in over.items() if v != "yes"))
# the note shares the panel with no legend now (one shared legend sits above the
# figure), so it keeps the upper-left corner to itself instead of running under
# the legend swatches
ax1.text(0.02, 0.97, note, transform=ax1.transAxes, va="top", fontsize=8, color=INK2)

# --- right: makespan ---
ax2.plot(Ns, col("baseline", "makespan_ms"), GREY_MARKER + GREY_LS, color=GREY, label="baseline (no claim)")
ax2.plot(Ns, col("dratsn", "makespan_ms"), "o-", color=BLUE, label="DRA-TSN (TSN claim)")
ax2.set_xscale("log")
ax2.set_xticks(Ns, [str(n) for n in Ns]); ax2.minorticks_off()
ax2.set_xlabel("cluster size (fake nodes, KWOK)")
ax2.set_ylabel("batch makespan (ms)")
ax2.set_ylim(0, max(col("dratsn", "makespan_ms") + col("baseline", "makespan_ms")) * 1.3)
ax2.set_title(f"Create → all {pods} pods scheduled", fontsize=11)
ax2.grid(color=GRID); ax2.set_axisbelow(True)

# One legend for both panels, above the figure: the two series mean the same
# thing on the left and the right, and an in-axes legend covered the Pending
# note on the left panel.
h_base = (Patch(facecolor=GREY, hatch=HATCH, edgecolor="white"),
          Line2D([], [], color=GREY, ls=GREY_LS, marker=GREY_MARKER, ms=5))
h_dratsn = (Patch(facecolor=BLUE),
            Line2D([], [], color=BLUE, ls="-", marker="o", ms=5))
fig.legend([h_base, h_dratsn], ["baseline (no claim)", "DRA-TSN (TSN claim)"],
           handler_map={tuple: HandlerTuple(ndivide=None, pad=0.7)},
           loc="upper center", ncol=2, frameon=False, fontsize=9,
           bbox_to_anchor=(0.5, 1.005))

fig.tight_layout(rect=(0, 0, 1, 0.92))
out = os.path.join(run, "fig_scale.png")
fig.savefig(out, dpi=DPI, bbox_inches="tight")
print(f"wrote {out}")
