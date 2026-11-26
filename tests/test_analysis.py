from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from scipy import stats as sstats

from citense.analysis.compare import (
    best_per_dataset,
    corpus_summary,
    coverage_matrix,
    filter_results,
    leaderboard,
    results_frame,
    studies_frame,
    trend_frame,
)
from citense.analysis.stats import (
    bootstrap_ci_diff,
    cohens_d,
    compare_groups,
    describe_by,
    mean_ci,
    paired_comparison,
    trend_test,
)
from citense.schemas import PaperExtraction, ResultRecord


def R(method, dataset, value, metric="exact match"):
    return ResultRecord(method=method, dataset=dataset, metric=metric, value=value, verified=True)


@pytest.fixture
def extractions():
    return [
        PaperExtraction(doc_id="p1", title="P1", year=2021, results=[R("BM25", "NQ", 32.6), R("DPR", "NQ", 41.5),
                                                                      R("BM25", "TQA", 52.4), R("DPR", "TQA", 56.8)]),
        PaperExtraction(doc_id="p2", title="P2", year=2022, results=[R("BM25", "NQ", 33.0), R("DPR", "NQ", 41.0),
                                                                      R("HyRAG", "NQ", 45.8)]),
        PaperExtraction(doc_id="p3", title="P3", year=2023, results=[R("HyRAG", "NQ", 48.2), R("DPR", "NQ", 42.0),
                                                                      R("HyRAG", "HQA", 42.3, "f1")]),
    ]


@pytest.fixture
def df(extractions):
    return results_frame(extractions)


def test_results_and_studies_frames(df, extractions):
    assert len(df) == 10
    assert list(df.columns[:7]) == ["doc_id", "title", "year", "method", "dataset", "metric", "value"]
    st = studies_frame(extractions)
    assert st.loc[st.doc_id == "p1", "n_results"].item() == 4
    assert results_frame([]).empty


def test_leaderboard_and_best(df):
    lb = leaderboard(df, "exact match")
    assert lb.loc["HyRAG", "NQ"] == 48.2  # best (max) per cell
    assert list(lb["mean"]) == sorted(lb["mean"], reverse=True)  # sorted by mean, best first
    assert np.isnan(lb.loc["HyRAG", "TQA"])
    best = best_per_dataset(df, "exact match")
    assert best.set_index("dataset").loc["NQ", "method"] == "HyRAG"
    assert leaderboard(df, "nope").empty


def test_filters_trend_and_coverage(df):
    assert len(filter_results(df, "exact match", ["NQ"], ["DPR"])) == 3
    tf = trend_frame(df, "exact match", "NQ")
    assert list(tf["year"]) == [2021, 2022, 2023]
    assert tf.loc[tf.year == 2023, "best"].item() == 48.2
    cov = coverage_matrix(df)
    assert cov.loc["P1", "NQ"] == 2


def test_describe_by_matches_scipy(df):
    d = describe_by(df, "method", "exact match").set_index("method")
    v = np.array([41.5, 56.8, 41.0, 42.0])
    assert d.loc["DPR", "n"] == 4 and d.loc["DPR", "mean"] == pytest.approx(v.mean(), abs=1e-3)
    half = sstats.t.ppf(0.975, 3) * sstats.sem(v)
    assert d.loc["DPR", "ci95_low"] == pytest.approx(v.mean() - half, abs=1e-3)


def test_compare_groups_matches_scipy(df):
    gc = compare_groups(df, "exact match", "DPR", "BM25")
    a = np.array([41.5, 56.8, 41.0, 42.0])
    b = np.array([32.6, 52.4, 33.0])
    assert gc.welch_p == pytest.approx(sstats.ttest_ind(a, b, equal_var=False).pvalue)
    assert gc.mannwhitney_p == pytest.approx(sstats.mannwhitneyu(a, b, alternative="two-sided").pvalue)
    assert gc.mean_diff == pytest.approx(a.mean() - b.mean())
    assert gc.ci_low < gc.mean_diff < gc.ci_high
    assert "DPR" in gc.interpretation
    tiny = compare_groups(df, "f1", "HyRAG", "DPR")
    assert "Too few" in tiny.interpretation


def test_paired_comparison(df):
    pc = paired_comparison(df, "exact match", "DPR", "BM25")
    assert pc.n_pairs == 3  # (p1,NQ) (p1,TQA) (p2,NQ)
    assert pc.wins_a == 3 and pc.wins_b == 0
    assert pc.mean_diff == pytest.approx(np.mean([41.5 - 32.6, 56.8 - 52.4, 41.0 - 33.0]))
    none = paired_comparison(df, "exact match", "HyRAG", "BM25")
    assert none.n_pairs == 1


def test_trend_test_recovers_slope():
    rows = [{"doc_id": f"d{y}", "year": y, "metric": "f1", "dataset": "X", "value": 10 + 2.0 * (y - 2020),
             "higher_is_better": True, "method": "m"} for y in range(2018, 2025)]
    tr = trend_test(pd.DataFrame(rows), "f1")
    assert tr.slope_per_year == pytest.approx(2.0) and tr.r == pytest.approx(1.0)
    assert "improving" in tr.interpretation
    assert trend_test(pd.DataFrame(rows[:2]), "f1") is None


def test_small_helpers():
    assert np.isnan(mean_ci(np.array([1.0]))[1])
    assert np.isnan(cohens_d(np.array([1.0]), np.array([2.0, 3.0])))
    assert cohens_d(np.array([1.0, 2, 3]), np.array([1.0, 2, 3])) == 0
    lo, hi = bootstrap_ci_diff(np.array([10.0, 11, 12]), np.array([1.0, 2, 3]))
    assert lo > 5 and hi < 13


def test_corpus_summary(sample_app):
    sample_app.extract_all(use_llm=False)
    s = corpus_summary(sample_app.documents(), sample_app.db.list_extractions())
    assert s["documents"] == 8 and s["year_span"] == "2021–2025"
    assert s["results"] > 30 and 0 < s["verified_share"] <= 1
