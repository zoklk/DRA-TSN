#!/usr/bin/env python3
"""E4 figure: (a) per flow, frames handled as expected vs violations (all runs),
(b) ECDF of RX OT XDP(t3) -> pod arrival latency per run."""
import csv, glob, os, sys
import numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from thesis_colors import BLUE, RED, INK, GRID, DPI, RC
plt.rcParams.update({"font.size": 10, **RC})

run = sys.argv[1]
runs = sorted(glob.glob(os.path.join(run, "run*/")), key=lambda p: int(p.rstrip("/").split("run")[-1]))

# expected outcome per (scenario, point): column that counts "as expected", column(s) that count violations
TX = {"tx-ot": ("tagged_correct", ["tagged_wrong", "untagged"]),
      "tx-it": ("untagged", ["tagged_correct", "tagged_wrong"]),
      "txbase-ot": ("untagged", ["tagged_correct", "tagged_wrong"]),
      "txbase-it": ("untagged", ["tagged_correct", "tagged_wrong"])}
LABEL = {"tx-ot": "TX OT\nclaimed", "tx-it": "TX IT\nclaimed", "txbase-ot": "TX OT\nno claim",
         "txbase-it": "TX IT\nno claim", "rx-ot": "RX OT\nregistered", "rx-it": "RX IT\nunknown",
         "rxbase-ot": "RX OT\nno claim", "rxbase-it": "RX IT\nno claim"}
ok = {k: 0 for k in LABEL}; bad = {k: 0 for k in LABEL}
lat = []
for d in runs:
    s = {(r["scenario"], r["point"]): r for r in csv.DictReader(open(os.path.join(d, "summary.csv")))}
    for sc, (good, wrong) in TX.items():
        r = s[(sc, "wire")]
        ok[sc] += int(r[good]); bad[sc] += sum(int(r[w]) for w in wrong)
    for sc in ("rx-ot", "rx-it", "rxbase-ot", "rxbase-it"):
        sent = int(s[(sc, "xdp")]["total"]); got = int(s[(sc, "pod")]["delivered"])
        if sc == "rx-ot":
            ok[sc] += got; bad[sc] += sent - got
        else:
            ok[sc] += sent - got; bad[sc] += got
    v = [float(r["lat_us"]) for r in csv.DictReader(open(os.path.join(d, "rx_latency.csv")))
         if r["side"] == "rx" and r["class"] == "ot" and r["lat_us"]]
    lat.append((os.path.basename(d.rstrip("/")), np.sort(v)))

fig, (a1, a2) = plt.subplots(1, 2, figsize=(10, 3.4), gridspec_kw={"width_ratios": [1.6, 1]})
keys = list(LABEL); x = np.arange(len(keys))
b1 = a1.bar(x, [ok[k] for k in keys], 0.6, color=BLUE, label="as expected")
a1.bar(x, [bad[k] for k in keys], 0.6, bottom=[ok[k] for k in keys], color=RED, label="violation")
for i, k in enumerate(keys):
    a1.text(i, ok[k] + bad[k], f"{bad[k]} viol.", ha="center", va="bottom", fontsize=7, color=INK)
a1.set_xticks(x, [LABEL[k] for k in keys], fontsize=7)
a1.set_ylabel("frames (all runs)"); a1.set_title(f"(a) tagging / delivery, {len(runs)} runs", fontsize=10)
a1.set_ylim(0, max(ok[k] + bad[k] for k in keys) * 1.3)
a1.legend(fontsize=8, frameon=False, loc="upper center", bbox_to_anchor=(0.5, 1.0), ncol=2); a1.grid(axis="y", color=GRID); a1.set_axisbelow(True)

# every run is the same DRA-TSN path: one colour, runs told apart by line style
LS = ["-", "--", ":", "-.", (0, (5, 1, 1, 1, 1, 1))]
for i, (name, v) in enumerate(lat):
    a2.plot(v, np.arange(1, len(v) + 1) / len(v), lw=1, color=BLUE, ls=LS[i % len(LS)], label=f"{name} (p50 {np.median(v):.1f})")
a2.set_xscale("log"); a2.set_xlabel("XDP (t3) → pod arrival (µs)"); a2.set_ylabel("ECDF")
a2.set_title("(b) RX OT delivery latency", fontsize=10)
a2.legend(fontsize=7, frameon=False); a2.grid(color=GRID); a2.set_axisbelow(True)
fig.tight_layout()
out = os.path.join(run, "fig_e4_tagging.png"); fig.savefig(out, dpi=DPI, bbox_inches="tight"); print("wrote", out)
