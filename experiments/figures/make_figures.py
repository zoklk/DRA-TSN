#!/usr/bin/env python3
"""Paper figures for section 4, grouped by question instead of by experiment.

    path awareness  (E1, E2, E3)   path compliance  (E4, E5, E6)
    figA  met?   E1 placement      (E4: table only, no figure)
    figB  cost   E2 makespan       figC  cost   E5 pod -> NIC time
    figD  holds? E3 re-placement   figE  holds? E6 emission phase under load

usage: ../.venv/bin/python make_figures.py
Reads experiments/eN_*/results/paper4 (E2: paper4 + paper4-n10 + paper4-ext, the
same cell-replacement rule as e2_scale/summarize.py) and writes, next to this
file, figA..figE (.png 600 dpi and .pdf), summary_table.md and captions.md.
No cluster access. Every number drawn or written is computed from the data;
check() then asserts that the key numbers appear verbatim in each summary.md.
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
from thesis_colors import BLUE, GREY, BLUE_BG, GREY_BG, INK, GRID, HATCH, GREY_LS, DPI, RC
from paperstats import time_stats

W1, W2 = 8 / 2.54, 17 / 2.54          # final print widths: 1 column, 2 columns (inch)
FS = 8                                # smallest text at final size (pt)
plt.rcParams.update({**RC, "font.size": FS, "axes.titlesize": FS + 1, "axes.labelsize": FS,
                     "xtick.labelsize": FS, "ytick.labelsize": FS, "legend.fontsize": FS,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "axes.titlelocation": "left", "axes.titleweight": "bold",
                     "pdf.fonttype": 42, "ps.fonttype": 42})
NAME = {"dratsn": "DRA-TSN", "baseline": "baseline", "label": "baseline"}
COL = {"dratsn": BLUE, "baseline": GREY, "label": GREY}
HAT = {"dratsn": None, "baseline": HATCH, "label": HATCH}


def R(exp, run="paper4"):
    return os.path.join(EXP, exp, "results", run)


def env_of(d):
    return dict(l.rstrip("\n").split("=", 1) for l in open(os.path.join(d, "run.env"))
                if "=" in l and not l.startswith("next_"))


def rows_of(path):
    return list(csv.DictReader(open(path)))


def grid(ax, axis="y"):
    ax.grid(axis=axis, color=GRID, lw=0.5); ax.set_axisbelow(True)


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
def figA(e1):
    fig, ax = plt.subplots(figsize=(W1, 2.35), layout="constrained")
    x = np.arange(len(e1["nodes"])); w = 0.36
    for i, x0 in enumerate(x):
        if e1["nodes"][i] not in e1["stream"]:
            ax.axvspan(x0 - 0.5, x0 + 0.5, color=GREY_BG, alpha=0.45, lw=0, zorder=0)
    top = max(max(c.values()) for c in e1["cnt"].values())
    for k, a in enumerate(("dratsn", "baseline")):
        v = [e1["cnt"][a][n] for n in e1["nodes"]]
        b = ax.bar(x + (k - 0.5) * w, v, w, color=COL[a], hatch=HAT[a], edgecolor="white", lw=0,
                   label=NAME[a])
        for xi, vi in zip(x + (k - 0.5) * w, v):
            if vi == 0:   # a zero bar is invisible: mark it on the axis
                ax.plot([xi - w / 2, xi + w / 2], [0, 0], color=COL[a], lw=3, solid_capstyle="butt", clip_on=False, zorder=3)
                ax.text(xi, top * 0.04, "0", ha="center", va="bottom", color=COL[a], fontweight="bold", fontsize=FS + 1)
            else:
                ax.text(xi, vi + top * 0.02, str(vi), ha="center", va="bottom", fontsize=FS)
    ax.set_xticks(x, [n + ("\n(stream)" if n in e1["stream"] else "\n(no stream)") for n in e1["nodes"]])
    ax.set_xlim(-0.5, len(x) - 0.5); ax.set_ylim(0, top * 1.75)
    ax.set_ylabel("pods placed")
    ax.set_title("Placement target")
    ax.legend(frameon=False, loc="upper left", ncol=2, handlelength=1.2, borderaxespad=0.2)
    ax.text(0.02, 0.83, f"on stream nodes:\nDRA-TSN {e1['on']['dratsn']}/{e1['n']['dratsn']}, "
                        f"baseline {e1['on']['baseline']}/{e1['n']['baseline']}",
            transform=ax.transAxes, va="top", ha="left")
    grid(ax)
    save(fig, "figA_placement")


def _e2_panel(ax, e2, xmax, slopes):
    MK = {e2["devs"][0]: "o", e2["devs"][1]: "s"}
    for arm in ("baseline", "dratsn"):
        for D in e2["devs"]:
            P = [(n, s) for n, s in e2["pts"][(arm, D)] if n <= xmax]
            xs = [n for n, _ in P]; m = [s["mean"] for _, s in P]
            ci = [s["mean"] - s["ci_lo"] for _, s in P]
            ax.errorbar(xs, m, yerr=ci, fmt=MK[D], ms=3.5, color=COL[arm], mfc=COL[arm] if D == e2["devs"][1] else "white",
                        mew=1, capsize=2, elinewidth=0.8, lw=0, zorder=3)
            a, b = e2["fits"][(arm, D)]
            xx = np.array([0, xmax])
            ax.plot(xx, a + b * xx, color=COL[arm], lw=1, ls="-" if arm == "dratsn" else GREY_LS, zorder=2)
    ax.set_xlim(0, xmax * 1.03); ax.set_ylim(0, None)
    ax.set_xlabel("nodes in cluster"); ax.set_ylabel("makespan, 10 pods (ms)")
    grid(ax, "both")


def figB(e2):
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(W2, 2.6), layout="constrained", gridspec_kw={"width_ratios": [1.35, 1]})
    nmax = e2["nmax"]
    _e2_panel(a1, e2, nmax, True)
    a1.set_title("(a) Cost vs. cluster size")
    # slope labels right of each fit's end point
    f = e2["fits"]; d0, d1 = e2["devs"]
    for D, va, dy in ((d1, "bottom", -12), (d0, "top", 12)):
        a, b = f[("dratsn", D)]
        a1.text(nmax * 1.04, a + b * nmax + dy, f"{D} streams\n{b:.3f} ms/node", ha="left", va=va, color=BLUE)
    bs = sorted(f[("baseline", D)][1] for D in e2["devs"])
    yb = np.mean([f[("baseline", D)][0] + f[("baseline", D)][1] * nmax for D in e2["devs"]])
    a1.text(nmax * 1.04, yb, f"baseline\n{bs[0]:.3f}–{bs[1]:.3f}\nms/node", ha="left", va="center", color=GREY)
    a1.set_xlim(0, nmax * 1.3); a1.spines["bottom"].set_bounds(0, nmax)
    a1.set_xticks(np.arange(0, nmax + 1, 1000))
    a1.set_ylim(0, max(s["ci_hi"] for v in e2["pts"].values() for _, s in v) * 1.08)
    zoom = 1000
    _e2_panel(a2, e2, zoom, False)
    a2.set_title(f"(b) Fixed cost (≤ {zoom:,} nodes)")
    a2.set_ylim(0, a1.get_ylim()[1] * 0.55)
    # fixed cost = intercept difference of the linear fits (both stream counts)
    ab = np.mean([f[("baseline", D)][0] for D in e2["devs"]]); ad = np.mean([f[("dratsn", D)][0] for D in e2["devs"]])
    xa = zoom * 0.06
    a2.annotate("", xy=(xa, ad), xytext=(xa, ab), arrowprops=dict(arrowstyle="<->", color=INK, lw=0.8))
    lo, hi = min(e2["fixed"]), max(e2["fixed"])
    a2.text(xa + zoom * 0.025, (ab + ad) / 2, f"fixed cost {lo:.0f}–{hi:.0f} ms\n(fit intercept difference)", va="center")
    h = [Line2D([], [], color=BLUE, lw=1, label="DRA-TSN"), Line2D([], [], color=GREY, lw=1, ls=GREY_LS, label="baseline"),
         Line2D([], [], color=INK, marker="o", mfc="white", lw=0, ms=3.5, label=f"{d0} streams"),
         Line2D([], [], color=INK, marker="s", lw=0, ms=3.5, label=f"{d1} streams")]
    a2.legend(handles=h, frameon=False, loc="lower right", ncol=2, columnspacing=1.0, handlelength=1.6)
    save(fig, "figB_scale")


def figC(e5):
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(W2, 2.7), layout="constrained", gridspec_kw={"width_ratios": [1.55, 1]})
    rates = e5["rates"]; x = np.arange(len(rates)); w = 0.26
    paths = [("noprog", "baseline (no eBPF)", GREY, HATCH), ("cni", "claimed pod, non-stream traffic", GREY_BG, "...."),
             ("tsn", "DRA-TSN stream", BLUE, None)]
    for i, (p, lab, col, hat) in enumerate(paths):
        xs = x + (i - 1) * w
        a1.bar(xs, [e5["tot"][(p, r)][0] for r in rates], w, color=col, hatch=hat, edgecolor="white", lw=0, label=lab)
        a1.scatter(xs, [e5["tot"][(p, r)][1] for r in rates], marker="_", s=90, lw=1.2, color=INK, zorder=3,
                   label="p99" if i == 0 else None)
    for j, r in enumerate(rates):
        dd = e5["tot"][("tsn", r)][0] - e5["tot"][("noprog", r)][0]
        top = max(e5["tot"][(p, r)][1] for p, *_ in paths)
        a1.text(x[j], top + 0.8, f"Δp50 {dd:+.2f} µs".replace("-", "−"), ha="center", va="bottom", color=BLUE)
    a1.set_xticks(x, [f"{r:,} frames/s" for r in rates]); a1.set_ylabel("pod send → NIC tap (µs)")
    a1.set_ylim(0, max(v[1] for v in e5["tot"].values()) * 1.5)
    a1.set_title("(a) Pod-to-NIC time by path (bar p50, mark p99)")
    a1.legend(frameon=False, loc="upper right", handlelength=1.4)
    grid(a1)
    segs = [("t0-t1", "pod → veth", GREY_BG, None), ("t1-t2", "eBPF tag + redirect", BLUE, None),
            ("t2-t_nic", "NIC hook → tap", GREY, HATCH)]
    bottom = np.zeros(len(rates))
    for k, lab, col, hat in segs:
        v = np.array([e5["seg"][(k, r)] for r in rates])
        a2.bar(x, v, 0.5, bottom=bottom, color=col, hatch=hat, edgecolor="white", lw=0, label=lab)
        bottom += v
    for xi, r, b0 in zip(x, rates, bottom):
        a2.text(xi, b0 + 0.12, f"eBPF\n{e5['seg'][('t1-t2', r)]:.2f} µs", ha="center", va="bottom", color=BLUE)
    a2.set_xticks(x, [f"{r:,}" for r in rates]); a2.set_xlabel("frames/s"); a2.set_ylabel("p50 (µs)")
    a2.set_xlim(-0.5, len(rates) - 0.5)
    a2.set_ylim(0, bottom.max() * 1.85)
    a2.set_title("(b) DRA-TSN path by segment")
    a2.legend(frameon=False, loc="upper right", handlelength=1.4)
    grid(a2)
    save(fig, "figC_overhead")


def figD(e3):
    A = e3["arms"]
    fig = plt.figure(figsize=(W2, 3.0), layout="constrained")
    gs = fig.add_gridspec(2, 2, width_ratios=[1, 1.7], height_ratios=[1, 1.35])
    a1 = fig.add_subplot(gs[:, 0]); top = fig.add_subplot(gs[0, 1]); zm = fig.add_subplot(gs[1, 1])
    x = np.arange(2); w = 0.36
    for k, a in enumerate(("dratsn", "label")):
        v = [A[a]["on"], A[a]["off"]]
        a1.bar(x + (k - 0.5) * w, v, w, color=COL[a], hatch=HAT[a], edgecolor="white", lw=0, label=f"{NAME[a]} (n={A[a]['n']})")
        for xi, vi in zip(x + (k - 0.5) * w, v):
            if vi == 0:
                a1.plot([xi - w / 2, xi + w / 2], [0, 0], color=COL[a], lw=3, solid_capstyle="butt", clip_on=False, zorder=3)
                a1.text(xi, A[a]["n"] * 0.04, "0", ha="center", va="bottom", color=COL[a], fontweight="bold", fontsize=FS + 1)
            else:
                a1.text(xi, vi + 2, str(vi), ha="center", va="bottom")
    a1.axvspan(0.5, 1.5, color=GREY_BG, alpha=0.45, lw=0, zorder=0)
    a1.set_xticks(x, ["stream node", "node without\nstream"]); a1.set_xlim(-0.5, 1.5)
    a1.set_ylabel("re-placements"); a1.set_ylim(0, max(A[a]["n"] for a in A) * 1.3)
    a1.set_title("(a) Re-placement target"); a1.legend(frameon=False, loc="upper right", handlelength=1.2)
    grid(a1)
    # (b) mean time per phase, stacked; the phases after detection in a zoom below
    SEG = [("detect", "failure detection"), ("evict", "eviction"), ("schedule", "scheduling"), ("start", "start (Ready)")]
    SHADE = {"detect": (BLUE_BG, GREY_BG, None), "evict": (BLUE_BG, GREY_BG, "...."),
             "schedule": (BLUE, GREY, None), "start": (BLUE_BG, GREY_BG, "////")}
    Y = {"dratsn": 1, "label": 0}

    def bars(ax):
        for a in ("dratsn", "label"):
            left = 0.0
            for k, _ in SEG:
                m = A[a]["seg"][k]["mean"]; c = SHADE[k][0 if a == "dratsn" else 1]
                ax.barh(Y[a], m, left=left, height=0.62, color=c, hatch=SHADE[k][2], edgecolor=COL[a], lw=0.6)
                left += m
        ax.set_yticks([1, 0], ["DRA-TSN", "baseline"]); ax.set_ylim(-0.5, 1.5)
        grid(ax, "x")
    bars(top)
    det = A["dratsn"]["seg"]["detect"]["mean"]
    tot = max(sum(A[a]["seg"][k]["mean"] for k, _ in SEG) for a in A)
    top.set_xlim(0, tot * 1.02)
    g = e3["env"].get("node_monitor_grace_period", "")
    top.text(det / 2, 1, f"failure detection {det:.2f} s\nKubernetes default ({'grace period ' + g if g else 'unchanged'})",
             ha="center", va="center")
    top.set_title("(b) Time to recover (mean, from node stop)")
    bars(zm)
    lo = min(A[a]["seg"]["detect"]["mean"] for a in A) - 0.1; hi = tot + 0.05
    zm.set_xlim(lo, hi); zm.set_ylim(-0.5, 2.55)
    zm.set_xlabel("time from node stop (s)")
    sd, sl = A["dratsn"]["seg"]["schedule"]["mean"], A["label"]["seg"]["schedule"]["mean"]
    zm.text(0.01, 0.98, f"zoom: scheduling DRA-TSN {sd*1000:.0f} ms, baseline {sl*1000:.0f} ms",
            transform=zm.transAxes, ha="left", va="top")
    h = [Patch(facecolor="white", edgecolor=INK, lw=0.6, hatch=SHADE[k][2], label=lab) for k, lab in SEG[1:]]
    h[1] = Patch(facecolor=INK, edgecolor=INK, lw=0.6, label=SEG[2][1])
    zm.legend(handles=h, frameon=False, loc="upper left", bbox_to_anchor=(0, 0.86), ncol=3, handlelength=1.4, columnspacing=1.0)
    # zoom frame on the full-scale bars, joined to the zoom axes
    from matplotlib.patches import Rectangle
    top.add_patch(Rectangle((lo, -0.45), hi - lo, 1.9, fill=False, ec=INK, lw=0.6, clip_on=False))
    top.annotate("zoom below", xy=(lo, 1.45), xytext=(lo - 1.0, 1.45), ha="right", va="center",
                 arrowprops=dict(arrowstyle="-", color=INK, lw=0.6))
    save(fig, "figD_failover")


def figE(e6):
    L = e6["loads"]; cyc, gate, guard = e6["cyc"], e6["gate"], e6["guard"]
    fig, axs = plt.subplots(len(L), 1, figsize=(W2, 3.4), sharex=True, layout="constrained")
    bins = np.arange(0, cyc + 1e-9, 0.05)
    ymax = max(np.histogram(e6["ph"][l], bins=bins)[0].max() for l in L)
    for i, (ax, l) in enumerate(zip(axs, L)):
        ax.axvspan(0, gate - guard, color=BLUE_BG, lw=0, zorder=0)
        ax.axvspan(gate - guard, gate, color=GREY, lw=0, zorder=0)
        ax.axvspan(gate, cyc, color=GREY_BG, alpha=0.45, lw=0, zorder=0)
        ax.hist(e6["ph"][l], bins=bins, color=BLUE, lw=0, zorder=2)
        ax.set_yscale("log"); ax.set_ylim(0.7, ymax * 4); ax.set_xlim(0, cyc)
        ax.set_yticks([1, 100, 10000]); ax.set_yticklabels(["1", "100", "10⁴"]); ax.minorticks_off()
        ax.set_ylabel(f"IT {l}%", rotation=0, ha="right", va="center", fontweight="bold")
        ax.text(0.995, 0.85, f"outside window {e6['out'][l]} / {fmt_int(e6['ph'][l].size)}",
                transform=ax.transAxes, ha="right", va="top", color=BLUE, fontweight="bold")
        if i == 0:
            ax.text((gate - guard) / 2, ymax * 2.0, "OT window", ha="center", va="center")
            ax.text(gate + 0.12, ymax * 2.0, f"guard band ({guard*1000:.0f} µs)", ha="left", va="center")
            ax.text((gate + cyc) / 2, 3, "IT window", ha="center", va="center")
    axs[0].set_title("OT emission phase under IT load (frames per 50 µs bin)")
    axs[-1].set_xlabel(f"emission phase in the {cyc:g} ms cycle (ms)")
    axs[-1].set_xticks(np.arange(0, cyc + 1e-9, 1))
    # one zoom inset around gate close, all loads
    ins = fig.add_axes([0.40, 0.22, 0.30, 0.40])
    lo, hi = gate - 0.2, gate + 0.15
    ins.axvspan(lo, gate - guard, color=BLUE_BG, lw=0); ins.axvspan(gate - guard, gate, color=GREY, lw=0)
    ins.axvspan(gate, hi, color="#F4F4F4", lw=0)
    zb = np.arange(lo, hi + 1e-9, 0.005)
    LS = dict(zip(L, [":", "--", "-"]))
    for l in L:
        ins.hist(e6["ph"][l], bins=zb, histtype="step", color=BLUE, ls=LS[l], lw=1)
    ins.set_xlim(lo, hi); ins.set_yscale("log"); ins.set_ylim(0.7, None); ins.minorticks_off()
    ins.set_yticks([1, 10, 100]); ins.set_yticklabels(["1", "10", "100"])
    ins.set_xticks([lo, gate - guard, gate])
    ins.set_xticklabels([f"{v:.2f}" for v in (lo, gate - guard, gate)])
    ins.legend(handles=[Line2D([], [], color=BLUE, ls=LS[l], lw=1, label=f"{l}%") for l in L],
               frameon=False, title="zoom, 5 µs bins\nIT load", title_fontsize=FS, loc="upper right",
               bbox_to_anchor=(1.0, 1.0), handlelength=1.8)
    for s in ("top", "right"):
        ins.spines[s].set_visible(True)
    save(fig, "figE_load")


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
         "## figA_placement (E1)", "",
         f"DRA-TSN 요구 Pod는 {e1['n']['dratsn']}회 모두 스트림이 있는 노드(alpha-w1 {e1['cnt']['dratsn']['alpha-w1']}회, alpha-w2 {e1['cnt']['dratsn']['alpha-w2']}회)에 배치되었고, 스트림이 없는 alpha-w3에는 한 번도 배치되지 않았다. "
         f"baseline은 스케줄러 점수가 정한 선호 노드를 따라 세 노드에 고르게 갔다({e1['on']['baseline']}/{e1['n']['baseline']}회 스트림 노드). "
         f"구성마다 {e1['n']['dratsn']}회, 회차마다 선호 노드를 바꿨으며 baseline은 장치 요구가 없는 Pod이다.", "",
         "## figB_scale (E2)", "",
         f"배치 완료 시간은 노드 수에 선형으로 늘며, 기울기는 DRA-TSN {sl['dratsn'][0]:.4f}(스트림 {e2['devs'][0]})·{sl['dratsn'][1]:.4f}(스트림 {e2['devs'][1]}) ms/노드, baseline {rng(sl['baseline'], 4)} ms/노드이다. "
         f"노드 {fmt_int(1000)} 이하에서는 고정 비용(선형 적합 절편 차이 {min(e2['fixed']):.0f}–{max(e2['fixed']):.0f} ms)이 차이의 대부분이다. "
         f"KWOK 클러스터에서 Pod 10개를 한꺼번에 만들어 칸마다 {n2} 반복했고, 점은 평균과 95% 신뢰구간, 선은 회차 전체에 대한 최소제곱 적합이며 baseline은 장치 요구가 없는 Pod이다.", "",
         "## figC_overhead (E5)", "",
         f"Pod → NIC 시간 p50의 차이(DRA-TSN − baseline)는 {', '.join(f'{v:.2f}' for v in d5).replace('-', '−')} µs(속도 {', '.join(fmt_int(r) for r in e5['rates'])} 프레임/초)로 DRA-TSN 스트림 경로가 더 짧았고, eBPF 태깅·전달 구간은 p50 {', '.join(f'{e5['seg'][('t1-t2', r)]:.2f}' for r in e5['rates'])} µs였다. "
         f"속도·경로마다 {fmt_int(e5['n'])}프레임(실행 {e5['runs']}회 합계)을 한 노드의 시계로 쟀다. baseline은 eBPF 프로그램이 붙지 않은 요구 없는 Pod이며, 가운데 막대는 요구 Pod가 스트림이 아닌 목적지로 보낸 경우다.", "",
         "## figD_failover (E3)", "",
         f"노드를 멈춘 뒤 DRA-TSN Pod는 {A['dratsn']['n']}회 모두 스트림 노드로 다시 배치되었고(태깅 {A['dratsn']['tagged']}/{A['dratsn']['n']}), baseline은 {A['label']['on']}/{A['label']['n']}회만 스트림 노드로 갔다. "
         f"정지부터 새 Pod Ready까지 평균 {A['dratsn']['ready']['mean']:.2f} s(DRA-TSN), {A['label']['ready']['mean']:.2f} s(baseline) 중 {sd['detect']['mean']:.2f} s가 Kubernetes 기본 설정(node-monitor-grace-period {g})에 따른 이상 감지이고, 두 구성의 차이는 주로 스케줄 구간(DRA-TSN {sd['schedule']['mean']*1000:.0f} ms, baseline {sl3['schedule']['mean']*1000:.0f} ms)에 있다. "
         f"구성마다 {A['dratsn']['n']}회 kubelet과 containerd를 정지했으며, baseline은 노드 라벨과 nodeSelector로 TSN 노드를 지정한 Pod이다.", "",
         "## figE_load (E6)", "",
         f"IT 부하 {', '.join(l + '%' for l in e6['loads'])}에서 OT 프레임은 하나도 할당 구간 밖으로 나가지 않았다({e6s}). "
         f"주기 {e6['cyc']:g} ms, OT 구간 {e6['gate'] - e6['guard']:g} ms, 가드 밴드 {e6['guard']*1000:.0f} µs의 taprio(소프트웨어 모드)에서 실행 {', '.join(str(e6['runs'][l]) for l in e6['loads'])}회, 실행마다 {fmt_int(e6['ph'][e6['loads'][0]].size // e6['runs'][e6['loads'][0]])}프레임을 eno1 송신 캡처로 판정했다. "
         f"가드 밴드 안 방출은 {', '.join(f'{l}% {e6['ing'][l]}건' for l in e6['loads'])}이며 구간 안으로 센다.", ""]
    open(os.path.join(HERE, "captions.md"), "w").write("\n".join(C))
    print("wrote summary_table.md captions.md")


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
    only = set(sys.argv[1:])            # e.g. "A D": redraw only those figures (no tables)
    if only:
        need = {"A": (figA, load_e1), "B": (figB, load_e2), "C": (figC, load_e5), "D": (figD, load_e3), "E": (figE, load_e6)}
        for k in sorted(only):
            need[k][0](need[k][1]())
        sys.exit(0 if check() else 1)
    e1, e2, e3, e4, e5, e6 = load_e1(), load_e2(), load_e3(), load_e4(), load_e5(), load_e6()
    ok = check()
    figA(e1); figB(e2); figC(e5); figD(e3); figE(e6)
    tables(e1, e2, e3, e4, e5, e6)
    sys.exit(0 if ok else 1)
