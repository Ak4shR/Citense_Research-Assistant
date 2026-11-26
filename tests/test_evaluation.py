from __future__ import annotations

import json
import math

import pytest

from citense.evaluation.metrics import (
    answer_relevancy,
    citation_precision,
    context_precision,
    hit_at_k,
    keyword_recall,
    mrr,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    retrieval_scores,
    token_f1,
)
from citense.evaluation.runner import (
    default_ablation,
    evaluate_answers,
    evaluate_retrieval,
    list_reports,
    load_eval_set,
    resolve_relevant,
    save_eval_set,
    save_report,
    synthesize_eval_set,
)
from citense.rag.pipeline import retrieval_config_from
from citense.schemas import EvalExample
from citense.service import SAMPLE_DIR


def test_ranking_metrics_by_hand():
    ranked, rel = ["a", "b", "c", "d"], {"b", "d"}
    assert hit_at_k(ranked, rel, 1) == 0 and hit_at_k(ranked, rel, 2) == 1
    assert recall_at_k(ranked, rel, 2) == 0.5 and recall_at_k(ranked, rel, 4) == 1.0
    assert precision_at_k(ranked, rel, 4) == 0.5
    assert mrr(ranked, rel) == 0.5
    dcg = 1 / math.log2(3) + 1 / math.log2(5)
    idcg = 1 + 1 / math.log2(3)
    assert ndcg_at_k(ranked, rel, 4) == pytest.approx(dcg / idcg)
    assert mrr(["x"], rel) == 0 and recall_at_k(ranked, set(), 3) == 0


def test_retrieval_scores_dedupes_chunks_of_same_doc():
    s = retrieval_scores(["a", "a", "b"], {"b"}, k=2)
    assert s["hit@2"] == 1.0 and s["mrr"] == 0.5


def test_generation_metrics():
    assert context_precision(["r", "x", "r"], {"r"}) == pytest.approx((1 + 2 / 3) / 2)
    assert citation_precision([], {"r"}) is None
    assert citation_precision(["r", "x"], {"r"}) == 0.5
    assert keyword_recall("BM25 wins with 66.5", ["bm25", "66.5", "dpr"]) == pytest.approx(2 / 3)
    assert keyword_recall("x", []) is None
    assert token_f1("HyRAG reaches 45.8 EM", "HyRAG reaches 45.8 EM on NQ") > 0.8
    assert token_f1("x", "") is None
    assert 0 < answer_relevancy("hybrid retrieval quality", "hybrid retrieval improves quality") <= 1


def test_eval_set_io_and_title_resolution(tmp_path, sample_app):
    exs = load_eval_set(SAMPLE_DIR / "eval_set.jsonl")
    assert len(exs) == 16 and exs[0].relevant_doc_ids[0].startswith("title:")
    resolved = resolve_relevant(exs, sample_app.retriever.docs)
    assert all(len(e.relevant_doc_ids) >= 1 for e in resolved), "every title reference should resolve"
    assert all(d in sample_app.retriever.docs for e in resolved for d in e.relevant_doc_ids)
    p = save_eval_set(exs[:3], tmp_path / "x.jsonl")
    assert [e.qid for e in load_eval_set(p)] == [e.qid for e in exs[:3]]
    jp = tmp_path / "x.json"
    jp.write_text(json.dumps({"examples": [{"question": "q?", "relevant_doc_ids": []}]}))
    assert load_eval_set(jp)[0].qid == "q1"


def test_retrieval_ablation_on_sample_corpus(sample_app):
    exs = load_eval_set(SAMPLE_DIR / "eval_set.jsonl")
    configs = default_ablation(retrieval_config_from(sample_app.settings))
    summary, per_q = evaluate_retrieval(sample_app.retriever, exs, configs, k=3)
    assert list(summary["config"]) == list(configs)
    assert len(per_q) == 16 * 4
    for col in ["hit@3", "recall@3", "mrr", "ndcg@3"]:
        assert summary[col].between(0, 1).all()
    hybrid = summary.set_index("config").loc["Hybrid (RRF)"]
    assert hybrid["hit@3"] >= 0.9, summary  # the sample set is easy; retrieval must basically always succeed


def test_answer_evaluation_extractive(sample_app):
    exs = load_eval_set(SAMPLE_DIR / "eval_set.jsonl")[:4]
    summary, df = evaluate_answers(sample_app.pipeline, exs)
    assert len(df) == 4
    assert summary["faithfulness"] == pytest.approx(1.0)  # extractive answers quote sources
    assert 0 <= summary["context_precision"] <= 1
    assert summary["n"] == 4


def test_synthesize_eval_set_without_llm(sample_app):
    docs = sample_app.documents()
    chunks = {d.doc_id: sample_app.db.list_chunks(d.doc_id) for d in docs}
    exs = synthesize_eval_set(docs, chunks, llm=None, per_doc=1)
    assert len(exs) == len(docs)
    assert all(isinstance(e, EvalExample) and e.question.endswith("?") and e.reference_answer for e in exs)
    # reproducible
    assert [e.qid for e in synthesize_eval_set(docs, chunks, None, 1)] == [e.qid for e in exs]


def test_save_and_list_reports(tmp_path):
    import pandas as pd

    p = save_report(tmp_path, "My Run!", {"summary": pd.DataFrame([{"a": 1}]), "n": 3})
    assert p.exists() and "my-run" in p.name
    assert json.loads(p.read_text())["summary"] == [{"a": 1}]
    assert list_reports(tmp_path) == [p]
    assert list_reports(tmp_path / "missing") == []


def test_ragas_adapter_reports_missing_dependency(settings):
    from citense.evaluation import ragas_adapter

    try:
        import ragas  # noqa: F401
        pytest.skip("ragas installed")
    except ImportError:
        pass
    with pytest.raises(ragas_adapter.RagasUnavailable):
        ragas_adapter.ragas_evaluate([], settings)
