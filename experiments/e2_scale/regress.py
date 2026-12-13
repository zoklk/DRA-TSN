#!/usr/bin/env python3
"""E2 supplement: how placement time grows with node count.

usage: regress.py <run_dir> [extra_run_dir ...]   -> <run_dir>/regression.md, fig_e2_regression.png
Uses every trial (not cell means). Per (arm, devices) it fits makespan_ms against
the node count N with ordinary least squares for three shapes:
  linear  y = a + b*N
  log     y = a + b*ln N
  shape   y = a + b*N^k  (nonlinear least squares; k ~ 1 linear, k < 1 sub-linear,
          k > 1 super-linear; the fixed cost a is kept out of the shape)
and reports coefficients with 95% CIs, R^2 and AIC (lower = better; models with
the same number of parameters, so AIC ranks by residual error on y).
The shape model's k answers "linear or not"; it needs several node counts.
"""
import csv, math, os, sys
import numpy as np
from scipy import stats
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from thesis_colors import BLUE, GREY, GRID, GREY_LS, GREY_MARKER, DPI, RC
plt.rcParams.update({"font.size": 10, **RC})
NAME = {"baseline": "baseline", "dratsn": "DRA-TSN"}

runs = sys.argv[1:]
# Same rule as summarize.py/plot.py: a (nodes, devices) cell present in a later
# run dir replaces that cell from earlier dirs (e.g. paper4-n10 replaces N=10).
cells = {}
for r in runs:
    by = {}
    for x in csv.DictReader(open(os.path.join(r, "scale.csv"))):
        by.setdefault((x["nodes"], x["devices"]), []).append(x)
    cells.update(by)
rows = [x for v in cells.values() for x in v]
rows = [r for r in rows if r["makespan_ms"]]


def ols(x, y):
    X = np.column_stack([np.ones_like(x), x])
    beta, res, *_ = np.linalg.lstsq(X, y, rcond=None)
    n = len(y); yhat = X @ beta; rss = float(((y - yhat) ** 2).sum())
    s2 = rss / (n - 2); cov = s2 * np.linalg.inv(X.T @ X)
    t = stats.t.ppf(0.975, n - 2); se = np.sqrt(np.diag(cov))
    r2 = 1 - rss / float(((y - y.mean()) ** 2).sum())
    aic = n * math.log(rss / n) + 2 * 2
    return beta, beta - t * se, beta + t * se, r2, aic


L = ["# E2 보강: 노드 수에 따른 배치 완료 시간의 증가 형태", "",
     f"- 입력: {', '.join(os.path.basename(r) for r in runs)}. 회차 단위 전부(칸 평균이 아님)로 최소제곱 적합.",
     "- 선형 y = a + b·N, 로그 y = a + b·ln N, 형태 y = a + b·N^k (비선형 최소제곱; 고정 비용 a를 따로 두고 k≈1 선형, k<1 선형보다 완만, k>1 선형보다 가파름).",
     "- ΔAIC = AIC(선형) − AIC(로그). 음수이면 선형이 더 잘 맞는다(같은 y, 같은 모수 수).", "",
     "| 구성 | 장치 | 노드 수 | n | 선형 b (ms/노드) [95% CI] | 선형 R² | 로그 b (ms/ln N) [95% CI] | 로그 R² | ΔAIC (선형−로그) | 형태 k [95% CI] |",
     "|---|---|---|---|---|---|---|---|---|---|"]
fig, axes = plt.subplots(1, 2, figsize=(9, 3.4), sharey=False)
for ai, D in enumerate(sorted({int(r["devices"]) for r in rows})):
    ax = axes[ai]
    for arm, col, mk, ls in (("baseline", GREY, GREY_MARKER, GREY_LS), ("dratsn", BLUE, "o", "-")):
        sel = [r for r in rows if r["arm"] == arm and int(r["devices"]) == D]
        if not sel:
            continue
        N = np.array([float(r["nodes"]) for r in sel]); y = np.array([float(r["makespan_ms"]) for r in sel])
        bl, lo_l, hi_l, r2l, aicl = ols(N, y)
        bg, lo_g, hi_g, r2g, aicg = ols(np.log(N), y)
        try:
            from scipy.optimize import curve_fit
            f = lambda n, a, b, k: a + b * np.power(n, k)
            popt, pcov = curve_fit(f, N, y, p0=[bl[0], max(bl[1], 1e-4), 1.0], maxfev=20000)
            kse = math.sqrt(pcov[2, 2]); tq = stats.t.ppf(0.975, len(y) - 3)
            kstr = f"{popt[2]:.2f} [{popt[2]-tq*kse:.2f}, {popt[2]+tq*kse:.2f}]"
        except Exception as e:
            kstr = f"적합 실패 ({type(e).__name__})"
        Ns = sorted({int(n) for n in N})
        L.append(f"| {arm} | {D} | {','.join(map(str, Ns))} | {len(y)} | {bl[1]:.4f} [{lo_l[1]:.4f}, {hi_l[1]:.4f}] | {r2l:.3f} | "
                 f"{bg[1]:.2f} [{lo_g[1]:.2f}, {hi_g[1]:.2f}] | {r2g:.3f} | {aicl - aicg:+.1f} | {kstr} |")
        m = [np.mean(y[N == n]) for n in Ns]
        ci = [stats.t.ppf(0.975, (N == n).sum() - 1) * np.std(y[N == n], ddof=1) / math.sqrt((N == n).sum()) for n in Ns]
        ax.errorbar(Ns, m, yerr=ci, fmt=mk, color=col, ms=4, capsize=3, label=f"{NAME[arm]} mean ±95% CI")
        xx = np.linspace(min(Ns), max(Ns), 200)
        ax.plot(xx, bl[0] + bl[1] * xx, color=col, lw=1, ls=ls, label=f"{NAME[arm]} linear fit")
    ax.set_xscale("log"); ax.set_xlabel("nodes"); ax.set_title(f"{D} streams", fontsize=10)
    ax.set_ylabel("makespan of 10 pods (ms)"); ax.grid(color=GRID); ax.set_axisbelow(True); ax.legend(fontsize=7, frameon=False)
fig.tight_layout()
fig.savefig(os.path.join(runs[0], "fig_e2_regression.png"), dpi=DPI, bbox_inches="tight")
open(os.path.join(runs[0], "regression.md"), "w").write("\n".join(L) + "\n")
print("\n".join(L))
