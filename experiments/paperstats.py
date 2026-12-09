"""Statistics shared by the paper4 experiments (paper/experiments.md section 2).

Trial experiments (E1, E2, E3):
  - success/failure: count + one-sided 95% upper bound of the failure rate
    (Clopper-Pearson; with 0 failures this is 1 - 0.05**(1/n)).
  - time: mean, sd, CV, 95% CI of the mean, p50, p90, min, max (no p99).
  - required n for mean within +-E (C2): n = (1.96 * CV / E)^2, E = 0.05.
"""
import math

import numpy as np
from scipy import stats as _st

E_REL = 0.05  # C2: mean within +-5%


def fail_upper95(n, k):
    """One-sided 95% upper bound of a failure rate (Clopper-Pearson)."""
    if n <= 0:
        return float("nan")
    if k >= n:
        return 1.0
    if k == 0:
        return 1.0 - 0.05 ** (1.0 / n)
    return float(_st.beta.ppf(0.95, k + 1, n - k))


def required_n(cv, e=E_REL):
    """C2: trials needed so the mean's 95% CI is within +-e (relative)."""
    return math.ceil((1.96 * cv / e) ** 2)


def time_stats(xs):
    """Trial-time summary: mean, sd, cv, 95% CI of the mean, p50, p90, min, max."""
    a = np.asarray(xs, dtype=float)
    n = a.size
    if n == 0:
        return {"n": 0}
    mean = a.mean()
    sd = a.std(ddof=1) if n > 1 else 0.0
    half = _st.t.ppf(0.975, n - 1) * sd / math.sqrt(n) if n > 1 else float("nan")
    cv = sd / mean if mean else float("nan")
    return {
        "n": n, "mean": mean, "sd": sd, "cv": cv,
        "ci_lo": mean - half, "ci_hi": mean + half,
        "p50": float(np.percentile(a, 50)), "p90": float(np.percentile(a, 90)),
        "min": a.min(), "max": a.max(),
        "n_required": required_n(cv) if mean else None,
    }


def fmt_time_row(label, s, unit="ms", nd=1):
    """Markdown table row for time_stats() output."""
    f = lambda v: f"{v:.{nd}f}"
    return (f"| {label} | {s['n']} | {f(s['mean'])} | {f(s['sd'])} | {100*s['cv']:.1f}% | "
            f"[{f(s['ci_lo'])}, {f(s['ci_hi'])}] | {f(s['p50'])} | {f(s['p90'])} | "
            f"{f(s['min'])} | {f(s['max'])} |")


TIME_HDR = ("| 구성 | n | 평균 | 표준편차 | CV | 평균의 95% CI | p50 | p90 | 최소 | 최대 |\n"
            "|---|---|---|---|---|---|---|---|---|---|")
