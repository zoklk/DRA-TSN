#!/usr/bin/env python3
"""Paper figures for section 4, in paper order (E1, E2, E3, E5, E6).

    path awareness: fig_e1_placement (met), fig_e2_scale (cost), fig_e3_failover (holds)
    path compliance: E4 table only (met), fig_e5_overhead (cost), fig_e6_load (holds)

usage: ../.venv/bin/python make_figures.py [e1 e2 e3 e5 e6]
Reads experiments/eN_*/results/paper4 (E2: paper4 + paper4-n10 + paper4-ext, the
same cell-replacement rule as e2_scale/summarize.py) and writes, next to this
file, fig_e*.png (600 dpi) and .pdf, summary_table.md, captions.md and
table_e3_stages.md. No cluster access. Every number drawn or written is
computed from the data; check() asserts that the key numbers appear verbatim
in each summary.md.
"""
import csv, glob, gzip, math, os, sys
from collections import Counter, defaultdict

import numpy as np
from scipy import stats
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)
sys.path.insert(0, EXP)
from thesis_colors import INK, DPI, RC
from paperstats import time_stats

# ---- common style (all five figures) ----------------------------------------
# Every figure is drawn at one column width of the two-column journal layout,
# so text has the same printed size in all of them. Plain paper style: full
# axes box, light horizontal grid, no titles or subtitles inside the figure.
FIG_W = 8 / 2.54                      # one column (inch)
FIG_H = 2.2                           # one-panel height (inch); multi-panel figures set their own
FS, FS_TICK = 8, 7                    # axis labels / ticks, legends and value labels (pt)
# Graph palette (Okabe-Ito, colour-vision-safe), separate from the diagram
# blue/grey of thesis_colors.py: DRA-TSN blue, the comparison orange. Series
# differ in colour and in marker/hatch, and blue and orange differ in lightness,
# so a greyscale print keeps them apart.
P_BLUE, P_ORANGE, P_SKY, P_VERM, P_GREEN, P_YELLOW = "#0072B2", "#E69F00", "#56B4E9", "#D55E00", "#009E73", "#F0E442"
GRIDC = "#DDDDDD"


def _pick_font():
    """Noto Sans KR (user font dir included), else Liberation Sans; never DejaVu."""
    from matplotlib import font_manager as fm
    for p in fm.findSystemFonts() + glob.glob(os.path.expanduser("~/.local/share/fonts/*.ttf")):
        if "NotoSansKR" in os.path.basename(p) or "LiberationSans-" in os.path.basename(p):
            try:
                fm.fontManager.addfont(p)
            except Exception:
                pass
    names = {f.name for f in fm.fontManager.ttflist}
    for fam in ("Noto Sans KR", "Liberation Sans"):
        if fam in names:
            return fam
    sys.exit("neither Noto Sans KR nor Liberation Sans is installed")


FONT = _pick_font()
plt.rcParams.update({**RC, "font.family": [FONT], "font.size": FS_TICK, "axes.labelsize": FS,
                     "xtick.labelsize": FS_TICK, "ytick.labelsize": FS_TICK, "legend.fontsize": FS_TICK,
                     "axes.spines.top": True, "axes.spines.right": True,
                     "axes.edgecolor": INK, "axes.linewidth": 0.6, "xtick.major.width": 0.6, "ytick.major.width": 0.6,
                     "xtick.direction": "in", "ytick.direction": "in", "xtick.top": False, "ytick.right": False,
                     "legend.frameon": True, "legend.framealpha": 1, "legend.edgecolor": INK, "legend.fancybox": False,
                     "patch.linewidth": 0.6, "hatch.linewidth": 0.5, "hatch.color": INK,
                     "axes.unicode_minus": True, "pdf.fonttype": 42, "ps.fonttype": 42})
# Series names follow the manuscript text; "baseline" is never printed.
NAME = {"dratsn": "DRA-TSN", "baseline": "no claim", "label": "node label"}
COL = {"dratsn": P_BLUE, "baseline": P_ORANGE, "label": P_ORANGE}
HATCH = {"dratsn": "", "baseline": "////", "label": "////"}



def R(exp, run="paper4"):
    return os.path.join(EXP, exp, "results", run)


def env_of(d):
    return dict(l.rstrip("\n").split("=", 1) for l in open(os.path.join(d, "run.env"))
                if "=" in l and not l.startswith("next_"))


def rows_of(path):
    return list(csv.DictReader(open(path)))


def grid(ax, axis="y"):
    ax.grid(axis=axis, color=GRIDC, lw=0.5); ax.set_axisbelow(True)


def panel(ax, letter):
    """"(a)", "(b)" at the top-left corner, outside the axes; the caption names the panel."""
    ax.annotate(f"({letter})", xy=(0, 1), xycoords="axes fraction", xytext=(-2, 3), textcoords="offset points",
                ha="right", va="bottom", fontsize=FS)


def thousands(ax, *axes):
    """1,000-style tick labels on numeric axes."""
    from matplotlib.ticker import FuncFormatter
    f = FuncFormatter(lambda v, _: f"{v:,.0f}" if float(v).is_integer() else f"{v:,g}")
    for a in axes:
        (ax.xaxis if a == "x" else ax.yaxis).set_major_formatter(f)


def save(fig, name):
    for ext in ("png", "pdf"):
        fig.savefig(os.path.join(HERE, f"{name}.{ext}"), dpi=DPI)
    plt.close(fig)
    print("wrote", name)


CHECKS = []   # (file, substring that must appear)


def expect(path, s, row=None):
    """s must appear in path; with row, in a line of path that starts with row."""
    CHECKS.append((path, s, row))


def fmt_int(n):
    return f"{n:,}"


# ---------------------------------------------------------------- data ----
def load_e1():
    d = R("e1_placement"); env = env_of(d); rows = rows_of(os.path.join(d, "placement.csv"))
    stream = env["stream_nodes"].split(); nodes = env["tsn_nodes"].split()
    cnt = {a: Counter(r["node"] for r in rows if r["arm"] == a) for a in ("baseline", "dratsn")}
    n = {a: sum(cnt[a].values()) for a in cnt}
    on = {a: sum(cnt[a][x] for x in stream) for a in cnt}
    t = {a: time_stats([float(r["sched_ms"]) for r in rows if r["arm"] == a and r["node"] != "UNSCHEDULED"]) for a in cnt}
    diff = t["dratsn"]["mean"] - t["baseline"]["mean"]
    S = os.path.join(d, "summary.md")
    for a in cnt:
        expect(S, f"| {a} | " + " | ".join(str(cnt[a][x]) for x in nodes) + f" | {on[a]}/{n[a]} ")
    expect(S, f"평균 차이 (dratsn − baseline): {diff:.1f} ms")
    return dict(env=env, stream=stream, nodes=nodes, cnt=cnt, n=n, on=on, t=t, diff=diff)


def load_e2():
    runs = [R("e2_scale", r) for r in ("paper4", "paper4-n10", "paper4-ext")]
    cells = {}
    for d in runs:   # later dirs replace the same (nodes, devices) cell, as in summarize.py
        by = defaultdict(list)
        for x in rows_of(os.path.join(d, "scale.csv")):
            by[(x["nodes"], x["devices"])].append(x)
        cells.update(by)
    rows = [x for v in cells.values() for x in v if x["makespan_ms"]]
    fits, pts = {}, {}
    for arm in ("baseline", "dratsn"):
        for D in sorted({int(r["devices"]) for r in rows}):
            sel = [r for r in rows if r["arm"] == arm and int(r["devices"]) == D]
            N = np.array([float(r["nodes"]) for r in sel]); y = np.array([float(r["makespan_ms"]) for r in sel])
            X = np.column_stack([np.ones_like(N), N])
            beta = np.linalg.lstsq(X, y, rcond=None)[0]
            fits[(arm, D)] = (float(beta[0]), float(beta[1]))
            Ns = sorted({int(n) for n in N})
            pts[(arm, D)] = [(n, time_stats(y[N == n])) for n in Ns]
            expect(os.path.join(runs[0], "regression.md"), f"| {arm} | {D} | {','.join(map(str, Ns))} | {len(y)} | {beta[1]:.4f} ")
            for n, s in pts[(arm, D)]:
                expect(os.path.join(runs[0], "summary.md"),
                       f"| {n} / {D} / {arm} | {s['n']} | {s['mean']:.1f} | {s['sd']:.1f} | {100*s['cv']:.1f}% | [{s['ci_lo']:.1f}, {s['ci_hi']:.1f}] |")
    devs = sorted({D for _, D in fits})
    fixed = [fits[("dratsn", D)][0] - fits[("baseline", D)][0] for D in devs]
    return dict(fits=fits, pts=pts, devs=devs, fixed=fixed, nmax=max(int(r["nodes"]) for r in rows))


def load_e3():
    d = R("e3_failover"); env = env_of(d); rows = rows_of(os.path.join(d, "failover.csv"))
    out = {}
    for a in ("dratsn", "label"):
        rs = [r for r in rows if r["arm"] == a]
        on = sum(1 for r in rs if r["to_has_stream"] == "yes")
        ok = [r for r in rs if r["t_running"]]
        seg = {}
        for k0, k1, lab in (("t_fault", "t_notready", "detect"), ("t_notready", "t_evicted", "evict"),
                            ("t_evicted", "t_scheduled", "schedule"), ("t_scheduled", "t_running", "start")):
            xs = [(float(r[k1]) - (0.0 if k0 == "t_fault" else float(r[k0]))) / 1000 for r in ok]
            seg[lab] = time_stats(xs)
        ready = time_stats([float(r["t_running"]) / 1000 for r in ok])
        tagged = sum(1 for r in rs if r.get("tagged") == "yes")
        out[a] = dict(n=len(rs), on=on, off=len(rs) - on, seg=seg, ready=ready, tagged=tagged)
    S = os.path.join(d, "summary.md")
    expect(S, f"| 스트림 노드로 재배치 | {out['dratsn']['n']} | {out['dratsn']['on']} |")
    expect(S, f"스트림 노드로 간 회차 {out['label']['on']}/{out['label']['n']}")
    for a, lab in (("dratsn", "dratsn"), ("label", "label")):
        for k, txt in (("detect", "정지 → NotReady"), ("evict", "NotReady → 축출"),
                       ("schedule", "축출 → 스케줄"), ("start", "스케줄 → 기동")):
            expect(S, f"| {lab} / {txt} | {out[a]['seg'][k]['n']} | {out[a]['seg'][k]['mean']:.3f} |")
        expect(S, f"| {lab} / 기동(Ready) | {out[a]['ready']['n']} | {out[a]['ready']['mean']:.2f} |")
    return dict(env=env, arms=out)


def load_e4():
    d = R("e4_tagging"); env = env_of(d); F = int(env["frames_per_flow"])
    viol = {"tx-ot": lambda c: c["total"] - c["tagged_correct"],
            "tx-it": lambda c: c["tagged_correct"] + c["tagged_wrong"],
            "txbase-ot": lambda c: c["tagged_correct"] + c["tagged_wrong"],
            "txbase-it": lambda c: c["tagged_correct"] + c["tagged_wrong"],
            "rx-ot": lambda c: F - c["delivered"], "rx-it": lambda c: c["delivered"],
            "rxbase-ot": lambda c: c["delivered"], "rxbase-it": lambda c: c["delivered"]}
    runs = sorted(glob.glob(os.path.join(d, "run*/summary.csv")))
    v = Counter(); sent = Counter()
    for p in runs:
        S = {(r["scenario"], r["point"]): {k: int(r[k]) for k in ("total", "tagged_correct", "tagged_wrong", "untagged", "delivered")}
             for r in csv.DictReader(open(p))}
        for sc, f in viol.items():
            c = S[(sc, "wire" if sc.startswith("tx") else "pod")]
            v[sc] += f(c); sent[sc] += F
    expect(os.path.join(d, "summary.md"), f"| TX OT (요구 Pod → 스트림 수신자 :4840) | VLAN 200/PCP 6 | {sent['tx-ot']} | ")
    return dict(flows=len(viol), runs=len(runs), frames=sum(sent.values()), per_flow=sent["tx-ot"], viol=sum(v.values()))


def load_e5():
    d = R("e5_overhead")
    D = defaultdict(lambda: defaultdict(list))
    with gzip.open(os.path.join(d, "overhead.csv.gz"), "rt") as f:
        for r in csv.DictReader(f):
            k = (r["path"], int(r["rate"]))
            for a, b in (("t0", "t_nic"), ("t0", "t1"), ("t1", "t2"), ("t2", "t_nic")):
                if r[a] and r[b]:
                    D[k][f"{a}-{b}"].append(int(r[b]) - int(r[a]))
    rates = sorted({k[1] for k in D})
    q = lambda p, r, s, x: float(np.percentile(np.array(D[(p, r)][s]) / 1000, x))
    tot = {(p, r): (q(p, r, "t0-t_nic", 50), q(p, r, "t0-t_nic", 99), q(p, r, "t0-t_nic", 99.9))
           for p in ("tsn", "cni", "noprog") for r in rates}
    seg = {(s, r): q("tsn", r, s, 50) for s in ("t0-t1", "t1-t2", "t2-t_nic") for r in rates}
    meta = rows_of(os.path.join(d, "meta.csv"))
    nscall = {}
    for r in rates:
        ms = [m for m in meta if m["path"] == "tsn" and int(m["rate"]) == r]
        nscall[r] = sum(int(m["tsn_tx_ns"]) for m in ms) / sum(int(m["tsn_tx_cnt"]) for m in ms)
    S = os.path.join(d, "summary.md")
    for r in rates:
        t, c, n = tot[("tsn", r)], tot[("cni", r)], tot[("noprog", r)]
        expect(S, f"| {r} | {t[0]:.2f} / {t[1]:.2f} / {t[2]:.2f} | {c[0]:.2f} / {c[1]:.2f} / {c[2]:.2f} | "
                  f"{n[0]:.2f} / {n[1]:.2f} / {n[2]:.2f} | {t[0]-n[0]:.2f} |")
        for k, txt in (("t0-t1", "Pod → veth (t0→t1)"), ("t1-t2", "태깅·전달 (t1→t2)"), ("t2-t_nic", "NIC egress 프로그램 → NIC 탭 (t2→t_nic)")):
            expect(S, f"| {seg[(k, r)]:.2f} |", row=f"| tsn | {r} | {txt} |")
        expect(S, f"| {nscall[r]:.0f} |", row=f"| tsn | {r} | ")
    return dict(rates=rates, tot=tot, seg=seg, nscall=nscall, n=len(D[("tsn", rates[0])]["t0-t_nic"]),
                runs=len({m["run"] for m in meta}))


def load_e6():
    d = R("e6_load"); env = env_of(d); rows = rows_of(os.path.join(d, "taprio_load.csv"))
    loads = sorted({r["load"] for r in rows}, key=int)
    cyc = int(env["cycle_ns"]) / 1e6; gate = int(env["tsn_gate_ns"]) / 1e6; guard = int(env.get("guard_ns", "0")) / 1e6
    ph = {l: np.array([int(r["phase_ns"]) / 1e6 for r in rows if r["load"] == l]) for l in loads}
    out = {l: sum(1 for r in rows if r["load"] == l and r["in_window"] != "1") for l in loads}
    ing = {l: sum(1 for r in rows if r["load"] == l and r["in_guard"] == "1") for l in loads}
    runs = {l: len({r["run"] for r in rows if r["load"] == l}) for l in loads}
    S = os.path.join(d, "summary.md")
    for l in loads:
        expect(S, f"| {l}% | {ph[l].size} | {ph[l].size} | {ph[l].size - out[l]} | {out[l]} | ")
    return dict(env=env, loads=loads, cyc=cyc, gate=gate, guard=guard, ph=ph, out=out, ing=ing, runs=runs)


# ------------------------------------------------------------- figures ----
# Rules (journal style): no titles or subtitles in the figure, only "(a)"/"(b)"
# on two-panel figures; annotations are value labels only; full axes box and a
# light horizontal grid; each series has its own colour and marker or hatch;
# series names follow the manuscript; 1,000-style ticks on numeric axes.
def _bar_values(ax, xs, vs):
    top = ax.get_ylim()[1]
    for xi, vi in zip(xs, vs):
        ax.text(xi, vi + top * 0.015, f"{vi:,}", ha="center", va="bottom", fontsize=FS_TICK)


def _arm_bars(ax, groups, values, ticklabels, ylabel):
    x = np.arange(len(groups)); w = 0.36
    ax.set_ylim(0, max(max(v) for v in values.values()) * 1.15)
    for k, a in enumerate(values):
        ax.bar(x + (k - 0.5) * w, values[a], w, facecolor=COL[a], edgecolor=INK, hatch=HATCH[a], label=NAME[a])
        _bar_values(ax, x + (k - 0.5) * w, values[a])
    ax.set_xticks(x, ticklabels); ax.set_xlim(-0.5, len(x) - 0.5)
    ax.set_ylabel(ylabel); thousands(ax, "y"); grid(ax)
    return ax.get_legend_handles_labels()


def fig_e1(e1):
    fig, ax = plt.subplots(figsize=(FIG_W, FIG_H), layout="constrained")
    vals = {a: [e1["cnt"][a][n] for n in e1["nodes"]] for a in ("dratsn", "baseline")}
    _arm_bars(ax, e1["nodes"], vals,
              [n + ("\nwith TSN path" if n in e1["stream"] else "\nwithout TSN path") for n in e1["nodes"]], "pods placed")
    ax.set_ylim(0, max(max(v) for v in vals.values()) * 1.3)
    ax.legend(loc="upper right", ncol=2, handlelength=1.6, borderpad=0.4, columnspacing=1.0)
    save(fig, "fig_e1_placement")


def fig_e2(e2):
    fig, ax = plt.subplots(figsize=(FIG_W, 2.5), layout="constrained")
    nmax = e2["nmax"]; d0, d1 = e2["devs"]; f = e2["fits"]
    # four series (arm x streams): own colour and marker; no claim lines dashed
    ST = {("dratsn", d0): (P_BLUE, "o", "-"), ("dratsn", d1): (P_SKY, "s", "-"),
          ("baseline", d0): (P_ORANGE, "^", "--"), ("baseline", d1): (P_VERM, "D", "--")}
    hs, ls = [], []
    for arm in ("dratsn", "baseline"):
        for D in e2["devs"]:
            c, m, lst = ST[(arm, D)]
            P = e2["pts"][(arm, D)]
            ax.errorbar([n for n, _ in P], [s["mean"] for _, s in P], yerr=[s["mean"] - s["ci_lo"] for _, s in P],
                        fmt=m, ms=3.2, color=c, mec=INK, mew=0.5, ecolor=c, capsize=1.8, elinewidth=0.7, lw=0, zorder=3)
            a, b = f[(arm, D)]
            ax.plot([0, nmax], [a, a + b * nmax], color=c, lw=0.9, ls=lst, zorder=2)
            hs.append(Line2D([], [], color=c, lw=0.9, ls=lst, marker=m, ms=3.2, mec=INK, mew=0.5))
            ls.append(f"{NAME[arm]}, {D} streams")
    ax.set_xlim(0, nmax * 1.03); ax.set_xticks(np.arange(0, nmax + 1, 1000))
    ax.set_ylim(0, max(s["ci_hi"] for v in e2["pts"].values() for _, s in v) * 1.08)
    ax.set_xlabel("nodes in cluster"); ax.set_ylabel("placement completion\ntime, 10 pods (ms)")
    thousands(ax, "x", "y"); grid(ax)
    ax.legend(hs, ls, loc="upper left", ncol=1, handlelength=2.4, borderpad=0.4)
    save(fig, "fig_e2_scale")


def fig_e3(e3):
    from matplotlib.legend_handler import HandlerTuple
    A = e3["arms"]
    fig, (ax, a2) = plt.subplots(2, 1, figsize=(FIG_W, 3.6), layout="constrained", gridspec_kw={"height_ratios": [1.5, 1]})
    vals = {a: [A[a]["on"], A[a]["off"]] for a in ("dratsn", "label")}
    _arm_bars(ax, ["on", "off"], vals, ["node with TSN path", "node without TSN path"], "re-placements")
    ax.set_ylim(0, max(max(v) for v in vals.values()) * 1.3)
    ax.legend(loc="upper right", ncol=2, handlelength=1.6, borderpad=0.4, columnspacing=1.0)
    panel(ax, "a")
    # (b) mean time from node stop: detection, then eviction + scheduling + start
    Y = {"dratsn": 1, "label": 0}
    for a in ("dratsn", "label"):
        det = A[a]["seg"]["detect"]["mean"]
        aft = sum(A[a]["seg"][k]["mean"] for k in ("evict", "schedule", "start"))
        a2.barh(Y[a], det, height=0.55, facecolor="white", edgecolor=INK)
        a2.barh(Y[a], aft, left=det, height=0.55, facecolor=COL[a], edgecolor=INK, hatch=HATCH[a])
        a2.text(det / 2, Y[a], f"{det:.1f} s", ha="center", va="center", fontsize=FS_TICK)
        a2.text(det + aft + 0.6, Y[a], f"+{aft:.2f} s", ha="left", va="center", fontsize=FS_TICK)
    a2.set_yticks([1, 0], ["DRA-TSN", NAME["label"]]); a2.set_ylim(-0.5, 1.5)
    a2.set_xlim(0, 50); a2.set_xticks(np.arange(0, 51, 10)); thousands(a2, "x")
    a2.set_xlabel("time from node stop (s)"); grid(a2, "x")
    hb = [Patch(facecolor="white", edgecolor=INK),
          (Patch(facecolor=COL["dratsn"], edgecolor=INK), Patch(facecolor=COL["label"], edgecolor=INK, hatch=HATCH["label"]))]
    a2.legend(hb, ["detection", "after detection"], loc="lower left", bbox_to_anchor=(0, 1.02), ncol=2, borderaxespad=0,
              handlelength=2.2, handler_map={tuple: HandlerTuple(ndivide=None, pad=0)})
    panel(a2, "b")
    save(fig, "fig_e3_failover")


def fig_e5(e5):
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(FIG_W, 4.2), layout="constrained")
    rates = e5["rates"]; x = np.arange(len(rates)); w = 0.26
    paths = [("noprog", "no eBPF", P_ORANGE, "////"), ("cni", "claimed pod, non-stream traffic", P_GREEN, "...."),
             ("tsn", "DRA-TSN stream", P_BLUE, "")]
    for i, (p, lab, col, ht) in enumerate(paths):
        xs = x + (i - 1) * w
        a1.bar(xs, [e5["tot"][(p, r)][0] for r in rates], w, facecolor=col, edgecolor=INK, hatch=ht, label=lab)
        a1.scatter(xs, [e5["tot"][(p, r)][1] for r in rates], marker="_", s=60, lw=1.1, color=INK, zorder=3,
                   label="p99" if i == 0 else None)
    a1.set_xticks(x, [f"{r:,}" for r in rates]); a1.set_xlabel("frames/s"); a1.set_ylabel("p50 (µs)")
    a1.set_xlim(-0.5, len(rates) - 0.5)
    a1.set_ylim(0, max(v[1] for v in e5["tot"].values()) * 1.15); thousands(a1, "y"); grid(a1)
    h, l = a1.get_legend_handles_labels(); order = [1, 2, 3, 0]
    a1.legend([h[i] for i in order], [l[i] for i in order], loc="upper right", ncol=1, handlelength=1.6, borderpad=0.4)
    panel(a1, "a")
    segs = [("t0-t1", "pod → veth", P_YELLOW, "...."), ("t1-t2", "eBPF tag + redirect", P_BLUE, ""),
            ("t2-t_nic", "NIC hook → tap", P_SKY, "\\\\")]
    bottom = np.zeros(len(rates))
    for k, lab, col, ht in segs:
        v = np.array([e5["seg"][(k, r)] for r in rates])
        a2.bar(x, v, 0.5, bottom=bottom, facecolor=col, edgecolor=INK, hatch=ht, label=lab)
        bottom += v
    for xi, r, b0 in zip(x, rates, bottom):
        a2.text(xi, b0 + bottom.max() * 0.02, f"{e5['seg'][('t1-t2', r)]:.2f} µs", ha="center", va="bottom", fontsize=FS_TICK)
    a2.set_xticks(x, [f"{r:,}" for r in rates]); a2.set_xlabel("frames/s"); a2.set_ylabel("p50 (µs)")
    a2.set_xlim(-0.5, len(rates) - 0.5); a2.set_ylim(0, bottom.max() * 1.45); thousands(a2, "y"); grid(a2)
    h, l = a2.get_legend_handles_labels()
    a2.legend(h[::-1], l[::-1], loc="upper right", ncol=1, handlelength=1.6, borderpad=0.4)
    panel(a2, "b")
    save(fig, "fig_e5_overhead")


def fig_e6(e6):
    L = e6["loads"]; cyc, gate, guard = e6["cyc"], e6["gate"], e6["guard"]
    fig, axs = plt.subplots(len(L), 1, figsize=(FIG_W, 2.8), sharex=True, layout="constrained")
    bw = 0.05
    bins = np.arange(0, cyc + 1e-9, bw)
    ymax = max(np.histogram(e6["ph"][l], bins=bins)[0].max() for l in L)
    for i, (ax, l) in enumerate(zip(axs, L)):
        for xb in (gate - guard, gate):     # window edges: allocated | guard band | IT
            ax.axvline(xb, color=INK, lw=0.6, ls="--", zorder=1)
        ax.hist(e6["ph"][l], bins=bins, facecolor=P_BLUE, edgecolor=P_BLUE, lw=0.3, zorder=2)
        ax.set_yscale("log"); ax.set_ylim(0.7, ymax * 8); ax.set_xlim(0, cyc)
        ax.set_yticks([1, 100, 10000]); ax.set_yticklabels(["1", "100", "10,000"]); ax.minorticks_off()
        ax.set_ylabel(f"IT {l}%")
        grid(ax)
        if i == 0:
            # window names above the first row (outside the data area)
            kw = dict(xycoords=("data", "axes fraction"), textcoords="offset points", va="bottom", fontsize=FS_TICK)
            ax.annotate("allocated window", xy=((gate - guard) / 2, 1), xytext=(0, 2), ha="center", **kw)
            ax.annotate("guard band", xy=(gate - guard / 2, 1.0), xytext=(gate + 1.4, 1.0), ha="left",
                        arrowprops=dict(arrowstyle="-", color=INK, lw=0.6, shrinkA=1, shrinkB=0),
                        **{**kw, "textcoords": ("data", "axes fraction")}, )
            ax.annotate("IT window", xy=((gate + cyc) / 2 + 1.5, 1), xytext=(0, 2), ha="center", **kw)
    axs[-1].set_xlabel(f"emission phase in {cyc:g} ms cycle (ms)")
    axs[-1].set_xticks(np.arange(0, cyc + 1e-9, 1)); thousands(axs[-1], "x")
    save(fig, "fig_e6_load")


def contact_sheet(names):
    """All figures side by side at one scale, to compare height, type and colour."""
    from PIL import Image
    ims = [Image.open(os.path.join(HERE, f"{n}.png")).convert("RGB") for n in names]
    s = 0.25                                       # 600 dpi -> 150 dpi
    ims = [im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS) for im in ims]
    pad = 40; H = max(im.height for im in ims)
    sheet = Image.new("RGB", (sum(im.width for im in ims) + pad * (len(ims) + 1), H + 2 * pad), "white")
    xo = pad
    for im in ims:
        sheet.paste(im, (xo, pad)); xo += im.width + pad
    sheet.save(os.path.join(HERE, "contact_sheet.png"))
    print("wrote contact_sheet.png")


# ---------------------------------------------------------- text files ----
def tables(e1, e2, e3, e4, e5, e6):
    f = e2["fits"]
    sl = {arm: [f[(arm, D)][1] for D in e2["devs"]] for arm in ("dratsn", "baseline")}
    rng = lambda v, nd: (f"{min(v):.{nd}f}–{max(v):.{nd}f}" if min(v) >= 0
                         else f"{min(v):.{nd}f} ~ {max(v):.{nd}f}").replace("-", "−")
    d5 = [e5["tot"][("tsn", r)][0] - e5["tot"][("noprog", r)][0] for r in e5["rates"]]
    ns = list(e5["nscall"].values())
    A = e3["arms"]
    e6s = ", ".join(f"{l}% {e6['out'][l]}/{fmt_int(e6['ph'][l].size)}" for l in e6["loads"])
    T = ["# 4절 요약 표", "",
         "make_figures.py가 results/paper4(E2는 paper4-n10, paper4-ext 포함)에서 계산해 만든다.", "",
         "| | 경로 인식 | 경로 준수 |", "|---|---|---|",
         f"| 충족 | 스트림 노드 배치 DRA-TSN {e1['on']['dratsn']}/{e1['n']['dratsn']}, baseline {e1['on']['baseline']}/{e1['n']['baseline']} (E1) "
         f"| 흐름 {e4['flows']}개, {fmt_int(e4['frames'])}프레임, 위반 {e4['viol']} (E4) |",
         f"| 비용 | 배치 시간 평균 차이 {e1['diff']:.1f} ms (E1); 노드당 기울기 DRA-TSN {rng(sl['dratsn'], 4)}, baseline {rng(sl['baseline'], 4)} ms/노드 (E2) "
         f"| Pod→NIC p50 차이(DRA-TSN − baseline) {rng(d5, 2)} µs; tsn_tx 실행 시간 {rng(ns, 0)} ns/호출 (E5) |",
         f"| 유지 | 스트림 노드 재배치 DRA-TSN {A['dratsn']['on']}/{A['dratsn']['n']}, baseline(label) {A['label']['on']}/{A['label']['n']} (E3) "
         f"| 부하별 구간 밖 프레임 {e6s} (E6) |", ""]
    open(os.path.join(HERE, "summary_table.md"), "w").write("\n".join(T))
    sd, sl3 = A["dratsn"]["seg"], A["label"]["seg"]
    g = e3["env"].get("node_monitor_grace_period", "")
    nby = {}
    for v in e2["pts"].values():
        for N, st in v:
            nby.setdefault(st["n"], set()).add(N)
    common = max(nby, key=lambda k: len(nby[k]))
    n2 = f"{common}회" + "".join(f"(노드 {', '.join(map(str, sorted(Ns)))}은 {k}회)" for k, Ns in nby.items() if k != common)
    C = ["# 그림 캡션 초안", "",
         "## fig_e1_placement (E1)", "",
         f"DRA-TSN 요구 Pod는 {e1['n']['dratsn']}회 모두 스트림이 있는 노드(alpha-w1 {e1['cnt']['dratsn']['alpha-w1']}회, alpha-w2 {e1['cnt']['dratsn']['alpha-w2']}회)에 배치되었고, 스트림이 없는 alpha-w3에는 한 번도 배치되지 않았다. "
         f"장치 요구가 없는 Pod(no claim)는 스케줄러 점수가 정한 선호 노드를 따라 세 노드에 고르게 갔다({e1['on']['baseline']}/{e1['n']['baseline']}회 스트림 노드). "
         f"구성마다 {e1['n']['dratsn']}회 배치했고 회차마다 선호 노드를 바꿨으며, 막대 위 숫자는 노드별 배치 횟수이다. "
         "그림의 DRA-TSN은 DRA-TSN 요구 Pod, no claim은 장치 요구가 없는 Pod, with TSN path·without TSN path는 TSN 경로가 있는 노드·없는 노드, pods placed는 배치된 Pod 수이다.", "",
         "## fig_e2_scale (E2)", "",
         f"배치 완료 시간은 노드 수에 선형으로 늘며, 기울기는 DRA-TSN {sl['dratsn'][0]:.4f}(스트림 {e2['devs'][0]})·{sl['dratsn'][1]:.4f}(스트림 {e2['devs'][1]}) ms/노드, no claim {rng(sl['baseline'], 4)} ms/노드이다. "
         f"노드 {fmt_int(1000)} 이하에서는 고정 비용(선형 적합 절편 차이 {min(e2['fixed']):.0f}–{max(e2['fixed']):.0f} ms)이 차이의 대부분이다. "
         f"KWOK 클러스터에서 Pod 10개를 한꺼번에 만들어 칸마다 {n2} 반복했고, 점은 평균과 95% 신뢰구간, 선은 회차 전체에 대한 최소제곱 적합이다. "
         "그림의 placement completion time은 배치 완료 시간, nodes in cluster는 클러스터 노드 수, streams는 총 장치(스트림) 수, no claim은 장치 요구가 없는 Pod이다.", "",
         "## fig_e3_failover (E3)", "",
         f"노드를 멈춘 뒤 DRA-TSN Pod는 {A['dratsn']['n']}회 모두 스트림 노드로 다시 배치되었고(태깅 {A['dratsn']['tagged']}/{A['dratsn']['n']}), 노드 라벨로 지정한 Pod(node label)는 {A['label']['on']}/{A['label']['n']}회만 스트림 노드로 갔다. "
         f"정지부터 새 Pod Ready까지 평균 {A['dratsn']['ready']['mean']:.2f} s(DRA-TSN), {A['label']['ready']['mean']:.2f} s(node label) 중 {sd['detect']['mean']:.2f} s는 Kubernetes 기본 설정(grace period {g.rstrip('s')} s)에 따른 이상 감지이고, 감지 뒤 구간은 DRA-TSN {sum(sd[k]['mean'] for k in ('evict', 'schedule', 'start')):.2f} s, node label {sum(sl3[k]['mean'] for k in ('evict', 'schedule', 'start')):.2f} s로 차이는 주로 스케줄(DRA-TSN {sd['schedule']['mean']*1000:.0f} ms, node label {sl3['schedule']['mean']*1000:.0f} ms)에 있다(단계별 시간은 표). "
         f"구성마다 {A['dratsn']['n']}회 kubelet과 containerd를 정지했고, (b)의 시간은 {A['dratsn']['n']}회 평균이다. node label은 노드 라벨과 nodeSelector로 TSN 노드를 지정한 Pod이다. "
         "그림의 node with TSN path·node without TSN path는 TSN 경로가 있는 노드·없는 노드, re-placements는 재배치 횟수, detection은 이상 감지, after detection은 감지 뒤 구간(축출, 스케줄, 기동의 합), node label은 노드 라벨 지정 Pod이다.", "",
         "## fig_e5_overhead (E5)", "",
         f"Pod → NIC 시간 p50의 차이(DRA-TSN − no eBPF)는 {', '.join(f'{v:.2f}' for v in d5).replace('-', '−')} µs(속도 {', '.join(fmt_int(r) for r in e5['rates'])} 프레임/초)로 DRA-TSN 스트림 경로가 더 짧았고, eBPF 태깅·전달 구간은 p50 {', '.join(f'{e5['seg'][('t1-t2', r)]:.2f}' for r in e5['rates'])} µs였다. "
         f"속도·경로마다 {fmt_int(e5['n'])}프레임(실행 {e5['runs']}회, 실행마다 {fmt_int(e5['n'] // e5['runs'])}프레임)을 한 노드의 시계로 쟀다. 막대는 p50, 가로 표시는 p99이다. no eBPF는 eBPF 프로그램이 붙지 않은 요구 없는 Pod이며, 가운데 막대는 요구 Pod가 스트림이 아닌 목적지로 보낸 경우다. (b)는 DRA-TSN 스트림 경로의 구간별 p50이고 막대 위 숫자는 eBPF 태깅·전달 구간이다. "
         "그림의 no eBPF는 프로그램 없는 Pod, claimed pod, non-stream traffic은 요구 Pod의 스트림 아닌 트래픽(CNI 경로), DRA-TSN stream은 TSN 경로, pod → veth·eBPF tag + redirect·NIC hook → tap은 구간 t0→t1·t1→t2·t2→t_nic, NIC는 eno1 송신 탭이다.", "",
         "## fig_e6_load (E6)", "",
         f"IT 부하 {', '.join(l + '%' for l in e6['loads'])}에서 OT 프레임은 하나도 할당 구간 밖으로 나가지 않았다({e6s}). "
         f"주기 {e6['cyc']:g} ms, OT 구간 {e6['gate'] - e6['guard']:g} ms, 가드 밴드 {e6['guard']*1000:.0f} µs의 taprio(소프트웨어 모드)에서 실행 {', '.join(str(e6['runs'][l]) for l in e6['loads'])}회, 실행마다 {fmt_int(e6['ph'][e6['loads'][0]].size // e6['runs'][e6['loads'][0]])}프레임을 eno1 송신 캡처로 판정했다(막대 폭 50 µs). "
         f"가드 밴드 안 방출은 {', '.join(f'{l}% {e6['ing'][l]}건' for l in e6['loads'])}이며 구간 안으로 센다. "
         "그림의 allocated window는 OT 할당 구간, guard band는 가드 밴드, IT window는 IT 구간, emission phase는 주기 안 방출 위상, IT 0%·50%·90%는 IT 부하이며, 세로축은 막대마다의 프레임 수(로그 눈금)이다.", ""]
    open(os.path.join(HERE, "captions.md"), "w").write("\n".join(C))
    # E3 phase times (the former figure panel), mean of the trials, seconds
    rows = [("detect", "이상 감지 (정지 → NotReady)"), ("evict", "축출 (NotReady → 삭제 표시)"),
            ("schedule", "스케줄 (삭제 표시 → 배치)"), ("start", "기동 (배치 → Ready)")]
    T3 = ["# E3 단계별 시간 (s, 평균)", "",
          f"e3_failover/results/paper4, 구성마다 {A['dratsn']['n']}회. 각 단계는 이전 단계부터의 시간, 합계는 정지 명령부터 새 Pod Ready까지. "
          f"이상 감지는 Kubernetes 기본 설정(node-monitor-grace-period {g})에 따른다. baseline = 노드 라벨 + nodeSelector.", "",
          "| 단계 | DRA-TSN | baseline |", "|---|---|---|"]
    T3 += [f"| {lab} | {sd[k]['mean']:.3f} | {sl3[k]['mean']:.3f} |" for k, lab in rows]
    T3 += [f"| 합계 (정지 → Ready) | {A['dratsn']['ready']['mean']:.2f} | {A['label']['ready']['mean']:.2f} |", ""]
    open(os.path.join(HERE, "table_e3_stages.md"), "w").write("\n".join(T3))
    print("wrote summary_table.md captions.md table_e3_stages.md")


def check():
    def found(p, s, row):
        lines = open(p).read().splitlines()
        return any(s in l for l in lines if row is None or l.startswith(row))
    bad = [(p, s) for p, s, row in CHECKS if not found(p, s, row)]
    for p, s in bad:
        print(f"MISMATCH {os.path.relpath(p, EXP)}: {s!r}")
    print(f"check: {len(CHECKS) - len(bad)}/{len(CHECKS)} numbers found verbatim in summary files")
    return not bad


if __name__ == "__main__":
    only = set(sys.argv[1:])            # e.g. "e1 e3": redraw only those figures (no tables)
    if only:
        need = {"e1": (fig_e1, load_e1), "e2": (fig_e2, load_e2), "e3": (fig_e3, load_e3), "e5": (fig_e5, load_e5), "e6": (fig_e6, load_e6)}
        for k in sorted(only):
            need[k][0](need[k][1]())
        sys.exit(0 if check() else 1)
    e1, e2, e3, e4, e5, e6 = load_e1(), load_e2(), load_e3(), load_e4(), load_e5(), load_e6()
    ok = check()
    fig_e1(e1); fig_e2(e2); fig_e3(e3); fig_e5(e5); fig_e6(e6)
    contact_sheet(["fig_e1_placement", "fig_e2_scale", "fig_e3_failover", "fig_e5_overhead", "fig_e6_load"])
    tables(e1, e2, e3, e4, e5, e6)
    sys.exit(0 if ok else 1)
