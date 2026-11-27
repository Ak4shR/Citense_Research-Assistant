"""Paper report and comparison agents: LLM path (FakeLLM), extractive path, caching and validation."""
from __future__ import annotations

import json
import re

import pytest

from citense.agents.paper_intel import (COMPARE_ASPECTS, REPORT_OUTLINE, PaperComparisonAgents, PaperReportAgents,
                                        _merge_contexts, distinctive_keywords, renumber_citations, short_name)
from citense.rag.pipeline import RAGPipeline
from citense.schemas import Citation, ReviewSection

from .conftest import FakeLLM


def _first_sentence(user: str, marker: int = 1) -> str:
    m = re.search(rf"\[{marker}\][^\n]*\n(.+?)(?:\.\s|\n)", user)
    return m.group(1).strip() if m else "Evidence"


def _llm(invent: bool = False, bad_json: bool = False):
    calls = {"analyst": 0, "synth": 0, "writer": 0}

    def fn(messages):
        system, user = messages[0].content, messages[-1].content
        if system.startswith("You analyse ONE research paper"):
            calls["analyst"] += 1
            if bad_json:
                return "not json at all"
            aspects = {a: f"{_first_sentence(user)} [1]." for a, _ in COMPARE_ASPECTS}
            aspects["Limitations"] = "Not reported."
            if invent:
                aspects["Strengths"] = "It cures 97 diseases and solves cold fusion [1]."
            return json.dumps({"aspects": aspects})
        if system.startswith("You compare research papers"):
            calls["synth"] += 1
            names = re.findall(r"^\[([^\]]+)\]", user, flags=re.M)
            return json.dumps({"summary": "Two complementary studies.", "similarities": ["Both study retrieval."],
                               "differences": ["They use different datasets."],
                               "best_for": [{"paper": names[0], "use_when": "you need a baseline"}]})
        calls["writer"] += 1
        return f"{_first_sentence(user)} [1]."

    return FakeLLM(fn=fn), calls


def test_report_agents_with_llm(sample_app):
    llm, calls = _llm()
    pipe = RAGPipeline(sample_app.retriever, llm, sample_app.settings, sample_app.tracer)
    doc = sample_app.documents()[0]
    events = []
    report = PaperReportAgents(sample_app, pipe, use_llm_extraction=False,
                               progress=lambda l, f: events.append(f)).run(doc.doc_id)
    assert [s.title for s in report.sections] == [t for t, _ in REPORT_OUTLINE]
    assert calls["writer"] >= len(REPORT_OUTLINE) and report.overall_faithfulness > 0.9
    assert all(s.status == "verified" for s in report.sections)
    assert [s.agent for s in report.steps][:3] == ["Planner", "Extractor", "Retriever"]
    assert report.steps[-1].agent == "Composer" and report.keywords
    # citations renumbered report-wide and all resolvable, all from this paper
    used = {int(x) for s in report.sections for x in re.findall(r"\[(\d+)\]", s.text)}
    assert used and used <= {r.marker for r in report.references}
    assert {r.doc_id for r in report.references} == {doc.doc_id}
    assert report.report_markdown.startswith(f"# {doc.title}") and events[-1] == 1.0


def test_report_extractive_mode_and_cache(sample_app):
    doc = sample_app.documents()[1]
    assert sample_app.cached_report(doc.doc_id) is None
    r1 = sample_app.paper_report(doc.doc_id)
    assert r1.extraction is not None and any(s.status == "verified" for s in r1.sections)
    for s in r1.sections:
        assert (s.status == "verified") == bool(s.text)
    r2 = sample_app.paper_report(doc.doc_id)  # served from cache
    assert r2.created_at == r1.created_at
    r3 = sample_app.paper_report(doc.doc_id, refresh=True)
    assert r3.created_at >= r1.created_at
    sample_app.delete_document(doc.doc_id)
    assert sample_app.cached_report(doc.doc_id) is None  # cache invalidated with the paper
    with pytest.raises(KeyError):
        sample_app.paper_report("no-such-paper")


def test_comparison_agents_with_llm_catch_inventions(sample_app):
    llm, calls = _llm(invent=True)
    pipe = RAGPipeline(sample_app.retriever, llm, sample_app.settings, sample_app.tracer)
    ids = [d.doc_id for d in sample_app.documents()[:3]]
    comp = PaperComparisonAgents(sample_app, pipe, use_llm_extraction=False).run(ids)
    assert comp.aspects == [a for a, _ in COMPARE_ASPECTS] and len(comp.cells) == 18
    assert calls["analyst"] >= 3 and calls["synth"] == 1 and comp.synthesis_source == "llm"
    for d in ids:
        assert comp.cell(d, "Research problem").status == "verified"
        assert comp.cell(d, "Limitations").status == "not_reported"  # model said "Not reported."
        strengths = comp.cell(d, "Strengths")
        assert "cold fusion" not in strengths.text and strengths.status == "not_reported"  # fact-checker removed it
    assert comp.best_for and comp.summary == "Two complementary studies."
    assert len(comp.similarity) == 3 and all(abs(comp.similarity[i][i] - 1) < 1e-6 for i in range(3))
    assert "| Aspect |" in comp.report_markdown
    agents = [s.agent for s in comp.steps]
    assert agents[:2] == ["Planner", "Extractor"] and agents[-2:] == ["Synthesizer", "Composer"]


def test_comparison_fallbacks_and_validation(sample_app):
    llm, _ = _llm(bad_json=True)
    pipe = RAGPipeline(sample_app.retriever, llm, sample_app.settings, sample_app.tracer)
    ids = [d.doc_id for d in sample_app.documents()[:2]]
    comp = PaperComparisonAgents(sample_app, pipe, max_rounds=1, use_llm_extraction=False).run(ids)
    assert any(c.status == "verified" for c in comp.cells)  # extractive cells after bad JSON
    extractive = sample_app.compare_papers(ids)  # no LLM at all -> rule-based synthesis
    assert extractive.synthesis_source == "rules" and extractive.summary
    assert extractive.results  # extracted numbers flow into the dashboard
    with pytest.raises(ValueError):
        sample_app.compare_papers(ids[:1])
    with pytest.raises(ValueError):
        sample_app.compare_papers([d.doc_id for d in sample_app.documents()[:7]])
    with pytest.raises(KeyError):
        sample_app.compare_papers([ids[0], "missing"])
    dup = sample_app.compare_papers([ids[0], ids[0], ids[1]])  # duplicates collapse
    assert dup.doc_ids == ids


def test_helpers():
    assert short_name("MECA-LiteDPPNet — Colorectal Polyp Segmentation") == "MECA-LiteDPPNet"
    assert short_name("A Very Long Paper Title About Retrieval") == "A Very Long Paper…"
    kws = distinctive_keywords("graph neural networks for molecules graph molecules",
                               ["transformers for text", "vision transformers"])
    assert "molecules" in kws and len(set(kws)) == len(kws)
    assert distinctive_keywords("", ["x"]) == []
    c = lambda m, cid: Citation(marker=m, chunk_id=cid, doc_id="d", title="T", page=m)  # noqa: E731
    s1 = ReviewSection(title="A", question="q", text="One [1]. Two [2].", citations=[c(1, "x"), c(2, "y")])
    s2 = ReviewSection(title="B", question="q", text="Three [1] and bogus [9].", citations=[c(1, "y")])
    texts, refs = renumber_citations([s1, s2])
    assert texts[0] == "One [1]. Two [2]." and texts[1] == "Three [2] and bogus ."
    assert [r.chunk_id for r in refs] == ["x", "y"]

    class R:  # minimal RetrievedChunk stand-in
        def __init__(self, cid):
            self.chunk = type("C", (), {"chunk_id": cid})()

    merged = _merge_contexts([[R("a"), R("b")], [R("b"), R("c")]], limit=3)
    assert [m.chunk.chunk_id for m in merged] == ["a", "b", "c"]
