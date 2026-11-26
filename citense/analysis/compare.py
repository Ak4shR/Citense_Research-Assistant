"""Turn validated extractions into tidy Pandas tables for cross-study comparison.

"Tidy" = one row per observation (one reported number), which makes grouping, pivoting
and plotting trivial: ``df.groupby("method")["value"].mean()``.
"""
from __future__ import annotations

from typing import Iterable, Optional

import numpy as np
import pandas as pd

from ..schemas import Document, PaperExtraction

RESULT_COLUMNS = ["doc_id", "title", "year", "method", "dataset", "metric", "value", "higher_is_better",
                  "verified", "evidence"]


def results_frame(extractions: Iterable[PaperExtraction], docs: Optional[dict[str, Document]] = None) -> pd.DataFrame:
    rows = []
    for ex in extractions:
        doc = (docs or {}).get(ex.doc_id)
        for r in ex.results:
            rows.append({
                "doc_id": ex.doc_id, "title": ex.title or (doc.title if doc else ex.doc_id),
                "year": ex.year if ex.year is not None else (doc.year if doc else None),
                "method": r.method, "dataset": r.dataset, "metric": r.metric, "value": float(r.value),
                "higher_is_better": r.higher_is_better, "verified": r.verified, "evidence": r.evidence,
            })
    df = pd.DataFrame(rows, columns=RESULT_COLUMNS)
    if not df.empty:
        df["year"] = pd.to_numeric(df["year"], errors="coerce").astype("Int64")
    return df


def studies_frame(extractions: Iterable[PaperExtraction], docs: Optional[dict[str, Document]] = None) -> pd.DataFrame:
    rows = []
    for ex in extractions:
        doc = (docs or {}).get(ex.doc_id)
        rows.append({
            "doc_id": ex.doc_id, "title": ex.title or (doc.title if doc else ex.doc_id),
            "year": ex.year if ex.year is not None else (doc.year if doc else None),
            "objective": ex.objective, "methods": ", ".join(ex.methods), "datasets": ", ".join(ex.datasets),
            "sample_size": ex.sample_size, "n_results": len(ex.results),
            "n_verified": sum(r.verified for r in ex.results),
            "key_findings": " • ".join(ex.key_findings[:3]), "limitations": " • ".join(ex.limitations[:3]),
            "extractor": ex.extractor,
        })
    df = pd.DataFrame(rows)
    if not df.empty:
        df["year"] = pd.to_numeric(df["year"], errors="coerce").astype("Int64")
        df["sample_size"] = pd.to_numeric(df["sample_size"], errors="coerce").astype("Int64")
    return df


def filter_results(df: pd.DataFrame, metric: Optional[str] = None, datasets: Optional[list[str]] = None,
                   methods: Optional[list[str]] = None, verified_only: bool = False) -> pd.DataFrame:
    out = df
    if metric:
        out = out[out["metric"] == metric]
    if datasets:
        out = out[out["dataset"].isin(datasets)]
    if methods:
        out = out[out["method"].isin(methods)]
    if verified_only:
        out = out[out["verified"]]
    return out


def _best(series: pd.Series, higher: bool) -> float:
    return float(series.max() if higher else series.min())


def leaderboard(df: pd.DataFrame, metric: str) -> pd.DataFrame:
    """Method x dataset matrix of the best reported value for ``metric``."""
    sub = df[df["metric"] == metric]
    if sub.empty:
        return pd.DataFrame()
    higher = bool(sub["higher_is_better"].iloc[0])
    pivot = sub.pivot_table(index="method", columns="dataset", values="value",
                            aggfunc="max" if higher else "min")
    pivot["mean"] = pivot.mean(axis=1, skipna=True)
    return pivot.sort_values("mean", ascending=not higher).round(2)


def best_per_dataset(df: pd.DataFrame, metric: str) -> pd.DataFrame:
    sub = df[df["metric"] == metric]
    if sub.empty:
        return pd.DataFrame(columns=["dataset", "method", "value", "title", "year"])
    higher = bool(sub["higher_is_better"].iloc[0])
    idx = sub.groupby("dataset")["value"].idxmax() if higher else sub.groupby("dataset")["value"].idxmin()
    return sub.loc[idx, ["dataset", "method", "value", "title", "year"]].sort_values("dataset").reset_index(drop=True)


def trend_frame(df: pd.DataFrame, metric: str, dataset: Optional[str] = None) -> pd.DataFrame:
    """Per-year best and mean value - "how fast is the field improving?"."""
    sub = df[(df["metric"] == metric) & df["year"].notna()]
    if dataset:
        sub = sub[sub["dataset"] == dataset]
    if sub.empty:
        return pd.DataFrame(columns=["year", "best", "mean", "n"])
    higher = bool(sub["higher_is_better"].iloc[0])
    g = sub.groupby("year")["value"]
    out = pd.DataFrame({"best": g.max() if higher else g.min(), "mean": g.mean(), "n": g.size()}).reset_index()
    out["year"] = out["year"].astype(int)
    return out.sort_values("year")


def coverage_matrix(df: pd.DataFrame) -> pd.DataFrame:
    """How many results each paper reports per dataset (where is evidence dense/sparse?)."""
    if df.empty:
        return pd.DataFrame()
    return pd.crosstab(df["title"], df["dataset"])


def corpus_summary(docs: list[Document], ext: list[PaperExtraction]) -> dict[str, object]:
    years = [d.year for d in docs if d.year]
    rdf = results_frame(ext)
    return {
        "documents": len(docs),
        "chunks": int(sum(d.n_chunks for d in docs)),
        "year_span": f"{min(years)}–{max(years)}" if years else "n/a",
        "extracted": len(ext),
        "results": int(len(rdf)),
        "verified_share": float(np.round(rdf["verified"].mean(), 3)) if len(rdf) else 0.0,
        "datasets": int(rdf["dataset"].nunique()) if len(rdf) else 0,
        "methods": int(rdf["method"].nunique()) if len(rdf) else 0,
    }
