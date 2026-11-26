from __future__ import annotations

import json

import pytest

from citense.cli import main
from citense.config import Settings, load_settings
from citense.observability.tracing import Tracer

from .conftest import SAMPLE_PAPERS, SAMPLE_PDFS, FakeLLM


# ------------------------------------------------------------------ service
def test_ingest_dedup_delete_and_stats(make_app):
    app = make_app(samples=False)
    p = SAMPLE_PAPERS / "01_sparse_still_matters.md"
    doc, new = app.ingest_file(p)
    assert new and doc.year == 2021 and doc.n_chunks > 3
    again, new2 = app.ingest_file(p)
    assert not new2 and again.doc_id == doc.doc_id
    assert app.db.stats()["documents"] == 1
    assert len(app.retriever.chunks) == doc.n_chunks
    assert app.delete_document(doc.doc_id)
    assert app.db.stats() == {"documents": 0, "chunks": 0, "extractions": 0, "questions": 0}
    assert app.retriever.chunks == []


def test_ingest_pdf_bytes_and_text(make_app):
    app = make_app(samples=False)
    pdf = SAMPLE_PDFS / "06_biomedical_retrieval.pdf"
    if pdf.exists():
        doc, new = app.ingest_bytes(pdf.read_bytes(), pdf.name, tags=["bio"])
        assert new and doc.source == "upload" and doc.tags == ["bio"]
        stored = app.db.get_file_path(doc.doc_id)
        assert stored and stored.endswith(".pdf")
    doc2, _ = app.ingest_text("## Results\nOur method reaches 77.7 accuracy on PubMedQA in all runs. " * 3,
                              title="Pasted note", year=2020)
    assert doc2.title == "Pasted note" and doc2.year == 2020
    ans = app.ask("What accuracy on PubMedQA does the method reach?", doc_ids=[doc2.doc_id])
    assert "77.7" in ans.answer


def test_reindex_applies_new_chunk_size(make_app):
    app = make_app()
    before = app.db.count_chunks()
    new = app.settings.model_copy(update={"chunk_size": 60, "chunk_overlap": 10})
    changed = app.apply_settings(new, persist=False)
    assert any("chunking" in c for c in changed)
    after = app.reindex()
    assert after > before
    assert len(app.retriever.chunks) == after


def test_apply_settings_swaps_llm_and_persists(make_app):
    app = make_app(samples=False)
    new = app.settings.model_copy(update={"llm_provider": "ollama", "llm_model": "llama3.2:3b", "top_k": 4})
    changed = app.apply_settings(new)
    assert "llm" in changed and app.llm.name == "ollama/llama3.2:3b"
    saved = json.loads(app.settings.settings_file.read_text())
    assert saved["llm_model"] == "llama3.2:3b" and saved["top_k"] == 4
    assert "llm_api_key" not in saved, "secrets must never be written to settings.json"


def test_history_logging_and_rating(make_app):
    app = make_app()
    ans = app.ask("When is BM25 more robust than dense retrieval?")
    hist = app.db.list_history()
    assert hist and hist[0]["question"].startswith("When is BM25")
    app.db.rate_answer(hist[0]["id"], 1)
    assert app.db.list_history()[0]["rating"] == 1
    items = list(app.ask_stream("What is HyRAG?"))
    assert items[-1].status in ("ok", "low_confidence")
    assert app.db.stats()["questions"] == 2
    assert ans.trace_id


def test_extract_all_and_dataframes(make_app):
    app = make_app()
    exs = app.extract_all(use_llm=False)
    assert len(exs) == 8
    assert app.extract_all(use_llm=False) == []  # only_missing
    df = app.results_df()
    assert {"method", "dataset", "metric", "value", "verified"} <= set(df.columns)
    assert len(df) > 30 and df["year"].notna().all()
    assert len(app.studies_df()) == 8
    with pytest.raises(KeyError):
        app.extract("missing")


def test_extract_with_llm_uses_llm(make_app):
    reply = json.dumps({"objective": "o", "methods": ["M"], "datasets": ["NQ"], "results": [
        {"method": "BM25", "dataset": "SciFact", "metric": "nDCG@10", "value": 66.5,
         "evidence": "On SciFact, BM25 achieves an nDCG@10 of 66.5, whereas DPR scores only 31.8 nDCG@10."}]})
    app = make_app(llm=FakeLLM(fn=lambda m: reply))
    doc = next(d for d in app.documents() if d.title.startswith("Sparse"))
    ex = app.extract(doc.doc_id)
    assert ex.extractor == "llm:fake-llm" and ex.results[0].verified


def test_health_report(make_app):
    h = make_app(samples=False).health()
    assert {"LLM", "Embeddings", "Reranker", "Vector index", "Streamlit", "LangSmith"} <= set(h)
    assert h["LLM"][0] is True  # extractive mode is always available


# ------------------------------------------------------------------ config + tracing
def test_settings_env_and_file(tmp_path, monkeypatch):
    monkeypatch.setenv("CITENSE_TOP_K", "9")
    monkeypatch.setenv("GROQ_API_KEY", "secret")
    s = load_settings(tmp_path / "w")
    assert s.top_k == 9 and s.llm_api_key == "secret"
    assert (tmp_path / "w" / "pdfs").is_dir()
    s2 = s.model_copy(update={"chunk_size": 333})
    s2.save()
    monkeypatch.delenv("CITENSE_TOP_K")
    assert load_settings(tmp_path / "w").chunk_size == 333
    with pytest.raises(ValueError):
        Settings(chunk_size=5)


def test_tracer_nested_spans_and_errors(tmp_path):
    tr = Tracer(tmp_path, enabled=True)
    with tr.span("root", inputs={"q": "x"}) as root:
        with tr.span("child", "retriever") as ch:
            ch.outputs = [1, 2]
        root.outputs = {"ok": True}
    with pytest.raises(RuntimeError):
        with tr.span("failing"):
            raise RuntimeError("boom")
    traces = tr.list_traces()
    assert [t["name"] for t in traces] == ["failing", "root"]
    assert traces[0]["error"].startswith("RuntimeError")
    assert traces[1]["children"][0]["name"] == "child" and traces[1]["children"][0]["outputs"] == [1, 2]
    assert Tracer(tmp_path / "none").list_traces() == []


def test_pipeline_writes_traces(make_app):
    app = make_app()
    app.ask("What is HyRAG?")
    t = app.tracer.list_traces(5)[0]
    assert t["name"] == "ask"
    assert [c["name"] for c in t["children"]][:1] == ["retrieve"]


# ------------------------------------------------------------------ CLI
def test_cli_end_to_end(tmp_path, capsys):
    base = ["--workspace", str(tmp_path / "cli"), "--provider", "extractive", "--embedding", "hashing", "--no-rerank"]
    assert main(base + ["samples"]) == 0
    assert main(base + ["list"]) == 0
    out = capsys.readouterr().out
    assert "HyRAG" in out and "added=8" in out
    assert main(base + ["ask", "How much latency does reranking add?", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["status"] == "ok" and data["citations"]
    assert main(base + ["extract", "--all", "--no-llm"]) == 0
    assert main(base + ["compare", "--metric", "exact match"]) == 0
    assert "Leaderboard" in capsys.readouterr().out
    assert main(base + ["eval", "--k", "3"]) == 0
    assert "Hybrid (RRF)" in capsys.readouterr().out
    assert main(base + ["doctor"]) == 0
    assert "Library" in capsys.readouterr().out
    assert main(base + ["delete", "nonexistent"]) == 1
    assert main(base + ["ingest", str(SAMPLE_PAPERS)]) == 0  # duplicates are skipped, not failures
