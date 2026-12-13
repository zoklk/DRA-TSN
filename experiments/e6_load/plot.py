#!/usr/bin/env python3
"""E6 figure: OT emission phase within the 10 ms taprio cycle, per IT load.
(a) phase histogram per load with the TSN gate (and guard band, if any) shaded; (b) in-window share per load."""
import csv, os, sys
import numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from thesis_colors import BLUE, GREY_BG, BLUE_BG, INK, GRID, DPI, RC
plt.rcParams.update({"font.size": 10, **RC})

run = sys.argv[1]
env = dict(l.strip().split("=", 1) for l in open(os.path.join(run, "run.env")) if "=" in l and not l.startswith("next_"))
rows = list(csv.DictReader(open(os.path.join(run, "taprio_load.csv"))))
loads = env["loads"].split(); cyc = int(env["cycle_ns"]) / 1e6; gate = int(env["tsn_gate_ns"]) / 1e6
# every load is the same DRA-TSN OT stream: one colour, loads told apart by line style
LSL = {"0": ":", "50": "--", "90": "-"}
fig, (a1, a2) = plt.subplots(1, 2, figsize=(9.5, 3.3), gridspec_kw={"width_ratios": [2.2, 1]})
guard = int(env.get("guard_ns", "0")) / 1e6
a1.axvspan(0, gate - guard, color=BLUE_BG, lw=0, label=f"TSN gate open [0, {gate - guard:g} ms)")
if guard:
    a1.axvspan(gate - guard, gate, color=GREY_BG, lw=0, label=f"guard band, all closed ({guard*1000:g} µs)")
bins = np.linspace(0, cyc, 201)
for l in loads:
    ph = np.array([int(r["phase_ns"]) / 1e6 for r in rows if r["load"] == l])
    a1.hist(ph, bins=bins, histtype="step", lw=1.2, color=BLUE, ls=LSL.get(l, "-"), label=f"IT load {l}% (n={ph.size})")
a1.set_xlim(0, cyc); a1.set_xlabel("emission phase in 10 ms cycle (ms)"); a1.set_ylabel("OT frames")
a1.set_yscale("log"); a1.set_title("(a) OT emission phase at the NIC", fontsize=10); a1.legend(fontsize=7, frameon=False)
share = []
for l in loads:
    rs = [r for r in rows if r["load"] == l]
    share.append(100 * sum(1 for r in rs if r["in_window"] == "1") / max(1, len(rs)))
b = a2.bar(range(len(loads)), share, color=BLUE)
a2.bar_label(b, fmt="%.3f%%", fontsize=7, color=INK)
a2.set_xticks(range(len(loads)), [f"{l}%" for l in loads]); a2.set_xlabel("IT load (of link capacity)")
a2.set_ylabel("OT frames in TSN window (%)"); a2.set_ylim(min(share + [99]) - 1, 100.5)
a2.set_title("(b) gate compliance", fontsize=10); a2.grid(axis="y", color=GRID); a2.set_axisbelow(True)
fig.tight_layout()
out = os.path.join(run, "fig_e6_load.png"); fig.savefig(out, dpi=DPI, bbox_inches="tight"); print("wrote", out)
