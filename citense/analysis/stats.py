"""Statistical comparison of reported results with SciPy.

Caveat (shown in the UI too): numbers come from *different papers* with different setups,
so these tests describe the reported literature; they are not a controlled experiment.
Paired comparisons (both methods evaluated in the same paper on the same dataset) are the
fairest view and are reported separately.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Optional

import numpy as np
import pandas as pd
from scipy import stats


@dataclass
class GroupComparison:
    group_a: str
    group_b: str
    n_a: int
    n_b: int
    mean_a: float
    mean_b: float
    mean_diff: float
    ci_low: float
    ci_high: float
    welch_t: float
    welch_p: float
    mannwhitney_u: float
    mannwhitney_p: float
    cohens_d: float
    hedges_g: float
    interpretation: str

    def to_dict(self) -> dict:
        return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in asdict(self).items()}


@dataclass
class PairedComparison:
    method_a: str
    method_b: str
    n_pairs: int
    mean_diff: float
    paired_t_p: float
    wilcoxon_p: float
    wins_a: int
    wins_b: int
    ties: int
    pairs: pd.DataFrame

    def to_dict(self) -> dict:
        d = {k: v for k, v in asdict(self).items() if k != "pairs"}
        return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in d.items()}


@dataclass
class TrendResult:
    n: int
    slope_per_year: float
    intercept: float
    r: float
    p_value: float
    stderr: float
    interpretation: str


def mean_ci(x: np.ndarray, confidence: float = 0.95) -> tuple[float, float, float]:
    x = np.asarray(x, dtype=float)
    x = x[~np.isnan(x)]
    if len(x) == 0:
        return float("nan"), float("nan"), float("nan")
    m = float(x.mean())
    if len(x) < 2:
        return m, float("nan"), float("nan")
    half = stats.t.ppf((1 + confidence) / 2, len(x) - 1) * stats.sem(x)
    return m, m - half, m + half


def describe_by(df: pd.DataFrame, by: str = "method", metric: Optional[str] = None) -> pd.DataFrame:
    sub = df if metric is None else df[df["metric"] == metric]
    if sub.empty:
        return pd.DataFrame(columns=[by, "n", "mean", "std", "min", "median", "max", "ci95_low", "ci95_high"])
    rows = []
    for key, g in sub.groupby(by):
        v = g["value"].to_numpy(dtype=float)
        m, lo, hi = mean_ci(v)
        rows.append({by: key, "n": len(v), "mean": m, "std": float(np.std(v, ddof=1)) if len(v) > 1 else np.nan,
                     "min": float(v.min()), "median": float(np.median(v)), "max": float(v.max()),
                     "ci95_low": lo, "ci95_high": hi})
    return pd.DataFrame(rows).sort_values("mean", ascending=False).round(3).reset_index(drop=True)


def cohens_d(a: np.ndarray, b: np.ndarray) -> float:
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return float("nan")
    pooled = np.sqrt(((na - 1) * np.var(a, ddof=1) + (nb - 1) * np.var(b, ddof=1)) / (na + nb - 2))
    return float((np.mean(a) - np.mean(b)) / pooled) if pooled > 0 else float("nan")


def bootstrap_ci_diff(a: np.ndarray, b: np.ndarray, n_boot: int = 5000, confidence: float = 0.95,
                      seed: int = 0) -> tuple[float, float]:
    if len(a) == 0 or len(b) == 0:
        return float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    da = rng.choice(a, size=(n_boot, len(a)), replace=True).mean(axis=1)
    db = rng.choice(b, size=(n_boot, len(b)), replace=True).mean(axis=1)
    diffs = da - db
    alpha = (1 - confidence) / 2
    return float(np.quantile(diffs, alpha)), float(np.quantile(diffs, 1 - alpha))


def _effect_label(d: float) -> str:
    if np.isnan(d):
        return "n/a"
    ad = abs(d)
    return "negligible" if ad < 0.2 else "small" if ad < 0.5 else "medium" if ad < 0.8 else "large"


def compare_groups(df: pd.DataFrame, metric: str, a: str, b: str, by: str = "method") -> GroupComparison:
    sub = df[df["metric"] == metric]
    va = sub.loc[sub[by] == a, "value"].to_numpy(dtype=float)
    vb = sub.loc[sub[by] == b, "value"].to_numpy(dtype=float)
    nan = float("nan")
    t, tp = (stats.ttest_ind(va, vb, equal_var=False) if len(va) >= 2 and len(vb) >= 2 else (nan, nan))
    u, up = (stats.mannwhitneyu(va, vb, alternative="two-sided") if len(va) >= 1 and len(vb) >= 1 else (nan, nan))
    d = cohens_d(va, vb)
    n = len(va) + len(vb)
    g = d * (1 - 3 / (4 * n - 9)) if n > 3 and not np.isnan(d) else nan
    lo, hi = bootstrap_ci_diff(va, vb)
    ma = float(va.mean()) if len(va) else nan
    mb = float(vb.mean()) if len(vb) else nan
    if len(va) < 2 or len(vb) < 2:
        interp = "Too few observations for a significance test (need >= 2 per group)."
    else:
        sig = "statistically significant" if tp < 0.05 else "not statistically significant"
        interp = (f"{a} averages {ma - mb:+.2f} vs {b}; difference is {sig} (Welch p={tp:.3g}) "
                  f"with a {_effect_label(d)} effect size (d={d:.2f}).")
    return GroupComparison(a, b, len(va), len(vb), ma, mb, ma - mb, lo, hi, float(t), float(tp), float(u), float(up),
                           d, float(g), interp)


def paired_comparison(df: pd.DataFrame, metric: str, a: str, b: str) -> PairedComparison:
    """Compare two methods only where both were reported in the same paper on the same dataset."""
    sub = df[(df["metric"] == metric) & df["method"].isin([a, b])]
    piv = sub.pivot_table(index=["doc_id", "dataset"], columns="method", values="value", aggfunc="max")
    if a not in piv.columns or b not in piv.columns:
        pairs = pd.DataFrame(columns=["doc_id", "dataset", a, b, "diff"])
    else:
        pairs = piv[[a, b]].dropna().reset_index()
        pairs["diff"] = pairs[a] - pairs[b]
    n = len(pairs)
    nan = float("nan")
    diffs = pairs["diff"].to_numpy(dtype=float) if n else np.array([])
    tp = float(stats.ttest_rel(pairs[a], pairs[b]).pvalue) if n >= 2 and np.any(diffs != diffs[0]) else nan
    wp = nan
    if n >= 2 and np.any(diffs != 0):
        try:
            wp = float(stats.wilcoxon(diffs).pvalue)
        except ValueError:
            wp = nan
    return PairedComparison(a, b, n, float(diffs.mean()) if n else nan, tp, wp, int((diffs > 0).sum()),
                            int((diffs < 0).sum()), int((diffs == 0).sum()), pairs)


def trend_test(df: pd.DataFrame, metric: str, dataset: Optional[str] = None, use_best: bool = True) -> Optional[TrendResult]:
    """Linear regression of reported value on publication year."""
    sub = df[(df["metric"] == metric) & df["year"].notna()]
    if dataset:
        sub = sub[sub["dataset"] == dataset]
    if use_best and not sub.empty:
        higher = bool(sub["higher_is_better"].iloc[0])
        sub = sub.groupby(["doc_id", "year"], as_index=False)["value"].agg("max" if higher else "min")
    if len(sub) < 3 or sub["year"].nunique() < 2:
        return None
    res = stats.linregress(sub["year"].astype(float), sub["value"].astype(float))
    direction = "improving" if res.slope > 0 else "declining"
    sig = "significant" if res.pvalue < 0.05 else "not significant"
    interp = (f"Reported {metric} is {direction} by {abs(res.slope):.2f} per year "
              f"(r={res.rvalue:.2f}, p={res.pvalue:.3g}, {sig}; n={len(sub)} papers).")
    return TrendResult(len(sub), float(res.slope), float(res.intercept), float(res.rvalue), float(res.pvalue),
                       float(res.stderr), interp)
