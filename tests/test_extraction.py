from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from citense.extraction.extractor import extract_paper, llm_extract, select_text, verify_evidence
from citense.extraction.heuristics import (
    find_datasets,
    heuristic_extract,
    proposed_method_name,
    results_from_sentences,
    results_from_tables,
)
from citense.ingest.chunker import chunk_pages
from citense.ingest.loaders import load_file
from citense.llm.clients import LLMError
from citense.schemas import PaperExtraction, ResultRecord, normalize_metric

from .conftest import SAMPLE_PAPERS, FakeLLM


def _paper(name):
    doc = load_file(SAMPLE_PAPERS / name)
    return doc, "\n\n".join(doc.pages)


def _has(results, method, dataset, metric, value):
    return any(r.method == method and r.dataset == dataset and r.metric == metric and abs(r.value - value) < 1e-6
               for r in results)


# ------------------------------------------------------------------ schema validators
def test_metric_normalisation_and_percent_scaling():
    assert normalize_metric("EM") == "exact match"
    assert normalize_metric("nDCG@10") == "ndcg@10"
    assert normalize_metric("Recall @ 20") == "recall@20"
    r = ResultRecord(method="X", dataset="NQ", metric="Accuracy", value=0.458)
    assert r.metric == "accuracy" and r.value == pytest.approx(45.8)
    with pytest.raises(ValidationError):
        ResultRecord(method="X", dataset="NQ", metric="f1", value=170)
    assert ResultRecord(method="X", dataset="D", metric="perplexity", value=12.0).higher_is_better is False


def test_paper_extraction_coerces_llm_quirks():
    ex = PaperExtraction(doc_id="d", methods="BM25; DPR", sample_size="n = 1,200", datasets=None)
    assert ex.methods == ["BM25", "DPR"] and ex.sample_size == 1200 and ex.datasets == []
    assert PaperExtraction(doc_id="d", sample_size="unknown").sample_size is None


# ------------------------------------------------------------------ heuristics
def test_table_parsing():
    _, text = _paper("02_hyrag_hybrid_retrieval.md")
    res = results_from_tables(text)
    assert _has(res, "HyRAG", "Natural Questions", "exact match", 45.8)
    assert _has(res, "Contriever", "SciFact", "ndcg@10", 64.9)
    assert all(r.verified for r in res)


def test_sentence_parsing_handles_for_method_pattern():
    text = "On Natural Questions, HyRAG reaches 45.8 EM, compared with 41.5 EM for DPR and 32.6 EM for BM25."
    res = results_from_sentences(text, "HyRAG")
    assert _has(res, "HyRAG", "Natural Questions", "exact match", 45.8)
    assert _has(res, "DPR", "Natural Questions", "exact match", 41.5)
    assert _has(res, "BM25", "Natural Questions", "exact match", 32.6)


def test_sentence_parsing_skips_deltas():
    res = results_from_sentences("HyRAG improves Natural Questions EM by +4.3 points over DPR.", "HyRAG")
    assert not any(r.value == 4.3 for r in res)


def test_heuristic_extract_full_paper():
    doc, text = _paper("08_structured_extraction_trials.md")
    ex = heuristic_extract("d8", doc.title, text, doc.year)
    assert ex.sample_size == 150
    assert ex.year == 2025
    assert ex.objective
    assert ex.limitations and "English" in ex.limitations[0]
    assert any(r.value == 87.3 for r in ex.results)
    assert ex.extractor == "heuristic"


def test_proposed_method_and_datasets():
    doc, text = _paper("02_hyrag_hybrid_retrieval.md")
    assert proposed_method_name(doc.title, text) == "HyRAG"
    assert {"Natural Questions", "HotpotQA", "SciFact"} <= set(find_datasets(text))


def test_table_and_sentence_results_are_not_double_counted():
    doc, text = _paper("03_rerank_or_not.md")
    ex = heuristic_extract("d3", doc.title, text, doc.year)
    vals = [(r.dataset, r.metric, r.value) for r in ex.results]
    assert vals.count(("Natural Questions", "exact match", 48.2)) == 1


# ------------------------------------------------------------------ LLM extraction
def _llm_json(evidence_ok=True):
    ev = "On Natural Questions, HyRAG reaches 45.8 EM, compared with 41.5 EM for DPR and 32.6 EM for BM25."
    return json.dumps({
        "objective": "Combine BM25 and dense retrieval with RRF.",
        "methods": ["HyRAG", "BM25", "DPR"], "datasets": ["NQ", "HotpotQA"], "sample_size": None,
        "key_findings": ["HyRAG improves EM."], "limitations": ["Two indexes."],
        "results": [
            {"method": "HyRAG", "dataset": "NQ", "metric": "EM", "value": 45.8,
             "evidence": ev if evidence_ok else "HyRAG gets 45.8 EM in our imaginary experiment."},
            {"method": "DPR", "dataset": "Natural Questions", "metric": "EM", "value": 412.0, "evidence": ev},
        ],
    })


def test_llm_extract_validates_and_verifies():
    doc, text = _paper("02_hyrag_hybrid_retrieval.md")
    chunks = chunk_pages("d2", doc.pages)
    ex = llm_extract(FakeLLM([_llm_json()]), "d2", doc.title, chunks, text, doc.year)
    assert ex.extractor.startswith("llm:")
    assert ex.datasets[0] == "Natural Questions"  # alias normalised
    assert len(ex.results) == 1  # out-of-range 412 EM dropped
    assert ex.results[0].verified is True
    assert any("Dropped result" in w for w in ex.warnings)


def test_llm_extract_flags_unverifiable_evidence():
    doc, text = _paper("02_hyrag_hybrid_retrieval.md")
    ex = llm_extract(FakeLLM([_llm_json(evidence_ok=False)]), "d2", doc.title, [], text)
    assert ex.results[0].verified is False
    assert any("could not be verified" in w for w in ex.warnings)


def test_llm_extract_repairs_invalid_json_once():
    doc, text = _paper("02_hyrag_hybrid_retrieval.md")
    llm = FakeLLM(["this is not json", _llm_json()])
    ex = llm_extract(llm, "d2", doc.title, [], text)
    assert len(llm.calls) == 2
    assert "failed validation" in llm.calls[1][-1].content
    assert ex.results


def test_llm_extract_gives_up_and_extract_paper_falls_back():
    doc, text = _paper("02_hyrag_hybrid_retrieval.md")
    with pytest.raises(LLMError):
        llm_extract(FakeLLM(["nope", "still nope"]), "d2", doc.title, [], text)
    ex = extract_paper(FakeLLM(fail=True), "d2", doc.title, [], text, doc.year)
    assert ex.extractor == "heuristic" and ex.results
    assert any("rule-based" in w for w in ex.warnings)


def test_extract_paper_fills_empty_llm_results_with_heuristics():
    doc, text = _paper("02_hyrag_hybrid_retrieval.md")
    empty = json.dumps({"objective": "x", "methods": [], "datasets": [], "results": []})
    ex = extract_paper(FakeLLM([empty]), "d2", doc.title, [], text, doc.year)
    assert ex.results and ex.extractor.endswith("+heuristic")
    assert ex.datasets


def test_select_text_prioritises_results_sections():
    doc, text = _paper("01_sparse_still_matters.md")
    chunks = chunk_pages("d1", doc.pages, chunk_size=80)
    sel = select_text(chunks, text, max_chars=900)
    assert "Abstract" in sel or "Results" in sel
    assert len(sel) <= 1400


def test_verify_evidence():
    text = "Our model reaches 71.3 accuracy on the test set."
    good = ResultRecord(method="M", dataset="D", metric="accuracy", value=71.3,
                        evidence="Our model reaches 71.3 accuracy on the test set.")
    assert verify_evidence(good, text, 71.3)
    bad = good.model_copy(update={"evidence": "Our model reaches 99.0 accuracy on the test set."})
    assert not verify_evidence(bad, text, 99.0)


def test_result_requires_entire_quote_and_exact_number():
    text = "The model reaches 71.3 accuracy on the test set."
    for value in (1.3, 71, 0, -71.3):
        rec = ResultRecord(method="A", dataset="D", metric="score", value=value, evidence=text)
        assert not verify_evidence(rec, text, value)
    quote = "The model reaches 71.3 accuracy. " * 10
    rec = ResultRecord(method="A", dataset="D", metric="score", value=80, evidence=quote + "Another 80.")
    assert not verify_evidence(rec, quote, 80)


def test_results_are_bound_to_a_unique_value_on_a_real_page():
    from citense.extraction.extractor import located_results
    from citense.schemas import Chunk, PaperExtraction

    text = "Atlas gets 72% accuracy on News."
    rec = ResultRecord(method="Atlas", dataset="News", metric="accuracy", value=72, evidence=text, verified=True)
    chunk = Chunk(chunk_id="1", doc_id="d", index=0, text=text, page=4)
    ex = PaperExtraction(doc_id="d", results=[rec, rec.model_copy(update={"method": "Other"})])
    valid, invalid = located_results(ex, [chunk]).results
    assert valid.verified and valid.page == 4
    assert not invalid.verified
    assert not located_results(ex, []).results[0].verified
