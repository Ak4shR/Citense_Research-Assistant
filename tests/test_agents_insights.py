"""Tests for the LangGraph literature-review agents, insights (topics/clusters/trends),
the LangChain LCEL generator and the hallucination benchmark."""
from __future__ import annotations

import json
import re
import sys
import types

import numpy as np
import pandas as pd
import pytest

from citense.agents.graph import END, START, GraphRecursionError, MiniStateGraph, new_graph
from citense.agents.review import LiteratureReviewAgents
from citense.analysis.insights import cluster_papers, compute_insights, keyword_trends, topic_model
from citense.evaluation.runner import evaluate_hallucination, groundedness, load_eval_set
from citense.rag.pipeline import RAGPipeline
from citense.rag.prompts import INSUFFICIENT
from citense.service import SAMPLE_DIR

from .conftest import FakeLLM


# ------------------------------------------------------------------ graph runtime
def test_mini_state_graph_flow_and_conditional_loop():
    g = MiniStateGraph(dict)
    g.add_node("a", lambda s: {"n": s.get("n", 0) + 1})
    g.add_node("b", lambda s: {"done": True})
    g.add_edge(START, "a")
    g.add_conditional_edges("a", lambda s: "again" if s["n"] < 3 else "finish", {"again": "a", "finish": "b"})
    g.add_edge("b", END)
    out = g.compile().invoke({})
    assert out == {"n": 3, "done": True}


def test_mini_state_graph_guards():
    g = MiniStateGraph(dict)
    g.add_node("loop", lambda s: {})
    g.add_edge(START, "loop")
    g.add_edge("loop", "loop")
    with pytest.raises(GraphRecursionError):
        g.compile().invoke({}, {"recursion_limit": 5})
    with pytest.raises(ValueError):
        g.add_node("loop", lambda s: {})
    bad = MiniStateGraph(dict)
    bad.add_node("x", lambda s: "not a dict")
    bad.set_entry_point("x")
    with pytest.raises(TypeError):
        bad.compile().invoke({})
    with pytest.raises(ValueError):
        MiniStateGraph(dict).compile()
    _, backend = new_graph(dict, prefer_langgraph=False)
    assert backend == "builtin"


# ------------------------------------------------------------------ literature review agents
def _review_llm(bad_first: bool = False):
    """Planner returns JSON; writer cites the first source; optionally the first draft hallucinates."""
    state = {"writes": 0}

    def fn(messages):
        system, user = messages[0].content, messages[-1].content
        if "plan a short literature review" in system:
            return json.dumps({"sections": [
                {"title": "Hybrid retrieval", "question": "How does hybrid sparse-dense retrieval perform?"},
                {"title": "Reranking", "question": "What does cross-encoder reranking change in RAG?"},
            ]})
        if "search queries" in system:
            return json.dumps({"queries": [user.split(":")[-1].strip()]})
        if "hypothetical" in system.lower() or "60" in system[:400] and "paragraph" in system:
            return "Hybrid retrieval combines BM25 with dense embeddings and reranking."
        state["writes"] += 1
        if bad_first and state["writes"] <= 2:
            return "Quantum annealing completely replaces retrieval in all modern systems [1]."
        m = re.search(r"\[1\][^\n]*\n(.+?)(?:\.\s|\n)", user)
        return f"{m.group(1).strip()} [1]."

    return FakeLLM(fn=fn), state


def test_review_agents_end_to_end_with_llm(sample_app):
    llm, _ = _review_llm()
    pipe = RAGPipeline(sample_app.retriever, llm, sample_app.settings, sample_app.tracer)
    events = []
    review = LiteratureReviewAgents(pipe, progress=lambda label, f: events.append((label, f))).run(
        "hybrid retrieval and reranking")
    assert [s.title for s in review.sections] == ["Hybrid retrieval", "Reranking"]
    assert all(s.status == "verified" for s in review.sections)
    assert review.report_markdown.startswith("# Literature review: hybrid retrieval and reranking")
    assert "## References" in review.report_markdown and review.references
    # global renumbering: markers in the report match the reference list
    used = {int(x) for x in re.findall(r"\[(\d+)\]", review.report_markdown.split("## References")[0])}
    assert used == {r.marker for r in review.references}
    assert [s.agent for s in review.steps] == ["Planner", "Retriever", "Writer", "Fact-checker", "Composer"]
    assert review.rounds == 1 and review.backend in ("builtin", "langgraph")
    assert events[-1] == ("Done", 1.0)


def test_review_fact_checker_sends_weak_sections_back(sample_app):
    llm, state = _review_llm(bad_first=True)
    settings = sample_app.settings.model_copy(update={"strict_mode": True})
    pipe = RAGPipeline(sample_app.retriever, llm, settings, sample_app.tracer)
    review = LiteratureReviewAgents(pipe, max_rounds=2).run("hybrid retrieval and reranking")
    assert review.rounds == 2
    assert [s.agent for s in review.steps].count("Retriever") == 2
    assert all(s.attempts == 2 and s.status == "verified" for s in review.sections)
    assert "Quantum" not in review.report_markdown


def test_review_without_evidence_reports_gaps(sample_app):
    pipe = RAGPipeline(sample_app.retriever, FakeLLM(fn=lambda m: "x"), sample_app.settings, sample_app.tracer)
    review = LiteratureReviewAgents(pipe, max_rounds=1).run("anything", doc_ids=["missing-doc"])
    assert all(s.status == "insufficient" for s in review.sections)
    assert "Not enough evidence" in review.report_markdown and review.papers_cited == 0


def test_review_extractive_mode_and_validation(sample_app):
    review = sample_app.literature_review("cross-encoder reranking", max_sections=3, save=False)
    assert len(review.sections) == 3 and review.overall_faithfulness > 0.9
    assert "Most relevant evidence" not in review.report_markdown
    with pytest.raises(ValueError):
        sample_app.literature_review("  ", save=False)


def test_planner_falls_back_to_template_on_bad_json(sample_app):
    llm = FakeLLM(fn=lambda m: "not json" if "plan a short" in m[0].content else INSUFFICIENT)
    pipe = RAGPipeline(sample_app.retriever, llm, sample_app.settings, sample_app.tracer)
    review = LiteratureReviewAgents(pipe, max_sections=4, max_rounds=1).run("chunking")
    assert [s.title for s in review.sections][0] == "Background"
    assert "template" in review.steps[0].detail


def test_review_with_real_langgraph_if_installed(sample_app):
    pytest.importorskip("langgraph")
    llm, _ = _review_llm()
    pipe = RAGPipeline(sample_app.retriever, llm, sample_app.settings, sample_app.tracer)
    agents = LiteratureReviewAgents(pipe, prefer_langgraph=True)
    assert agents.backend == "langgraph"
    review = agents.run("hybrid retrieval and reranking")
    assert all(s.status == "verified" for s in review.sections)


# ------------------------------------------------------------------ insights
def test_topic_model_on_chunks():
    texts = ["retrieval dense sparse bm25 ranking fusion"] * 4 + ["citation faithfulness verification claims"] * 4
    ids = ["a"] * 4 + ["b"] * 4
    topics, doc_topic = topic_model(texts, ids, n_topics=2)
    assert len(topics) == 2 and set(doc_topic) == {"a", "b"}
    assert int(np.argmax(doc_topic["a"])) != int(np.argmax(doc_topic["b"]))
    assert all(abs(w.sum() - 1) < 1e-6 for w in doc_topic.values())
    assert topic_model(["only one"], ["a"]) == ([], {})


def test_cluster_papers_chooses_k_by_silhouette():
    rng = np.random.default_rng(0)
    centers = np.eye(6)[:3] * 10
    X = np.vstack([c + rng.normal(scale=0.3, size=(5, 6)) for c in centers])
    labels, k, sil, coords = cluster_papers([str(i) for i in range(15)], X)
    assert k == 3 and sil > 0.5 and coords.shape == (15, 2)
    assert len(set(labels[:5])) == 1 and len(set(labels)) == 3
    labels, k, sil, coords = cluster_papers(["a", "b"], X[:2])
    assert k == 1 and np.isnan(sil)
    assert cluster_papers([], np.zeros((0, 6)))[1] == 0


def test_keyword_trends_slopes():
    texts = {"p1": "bm25 sparse retrieval", "p2": "bm25 sparse retrieval dense", "p3": "dense retrieval agents",
             "p4": "agents planning agents"}
    years = {"p1": 2020, "p2": 2021, "p3": 2022, "p4": 2023}
    df, rising, declining = keyword_trends(texts, years, top_n=6)
    assert "agents" in rising and any("bm25" in t or "sparse" in t for t in declining)
    assert set(df.columns) == {"year", "term", "share"}
    empty, r, d = keyword_trends({"p1": "x y"}, {"p1": 2020})
    assert empty.empty and r == [] and d == []


def test_compute_insights_on_sample_library(sample_app):
    ins = compute_insights(sample_app)
    assert ins.n_papers == 8 and 2 <= len(ins.topics) <= 8
    assert set(ins.clusters.columns) >= {"title", "cluster", "x", "y", "cluster_label"}
    assert ins.n_clusters >= 1 and not ins.topic_trends.empty and ins.rising_terms
    assert sum(t.n_papers for t in ins.topics) == 8


def test_compute_insights_empty_library(make_app):
    ins = compute_insights(make_app(samples=False))
    assert ins.n_papers == 0 and ins.warnings and ins.topics == []


# ------------------------------------------------------------------ LangChain generator (fake langchain_core)
@pytest.fixture
def fake_langchain(monkeypatch):
    calls = {"formatted": []}

    class Msg:
        def __init__(self, type_, content):
            self.type, self.content = type_, content

    class PromptValue:
        def __init__(self, msgs):
            self.msgs = msgs

        def to_messages(self):
            return self.msgs

    class Runnable:
        def __or__(self, other):
            return Seq([self, other])

    class Seq(Runnable):
        def __init__(self, steps):
            self.steps = steps

        def __or__(self, other):
            return Seq(self.steps + [other])

        def invoke(self, x):
            for s in self.steps:
                x = s.invoke(x)
            return x

        def stream(self, x):
            yield self.invoke(x)

    class ChatPromptTemplate(Runnable):
        def __init__(self, messages):
            self.messages = messages

        @classmethod
        def from_messages(cls, messages):
            return cls(messages)

        def invoke(self, values):
            out = []
            for role, tmpl in self.messages:
                text = tmpl.format(**values)  # raises on unescaped braces, like the real template
                calls["formatted"].append(text)
                out.append(Msg({"system": "system", "human": "human"}[role], text))
            return PromptValue(out)

    class RunnableLambda(Runnable):
        def __init__(self, fn):
            self.fn = fn

        def invoke(self, x):
            return self.fn(x)

    class StrOutputParser(Runnable):
        def invoke(self, x):
            return str(x)

    core = types.ModuleType("langchain_core")
    for name, obj in {"output_parsers": {"StrOutputParser": StrOutputParser},
                      "prompts": {"ChatPromptTemplate": ChatPromptTemplate},
                      "runnables": {"RunnableLambda": RunnableLambda}}.items():
        mod = types.ModuleType(f"langchain_core.{name}")
        for k, v in obj.items():
            setattr(mod, k, v)
        monkeypatch.setitem(sys.modules, f"langchain_core.{name}", mod)
    monkeypatch.setitem(sys.modules, "langchain_core", core)
    import importlib

    import citense.rag.lc_chain as lc

    importlib.reload(lc)
    yield lc, calls
    monkeypatch.undo()
    importlib.reload(lc)


def test_langchain_generator_runs_lcel_chain(fake_langchain, sample_app):
    lc, calls = fake_langchain
    assert lc.HAS_LANGCHAIN
    llm = FakeLLM(fn=lambda m: f"ANSWER({len(m)} msgs, user has SOURCES={'SOURCES:' in m[-1].content})")
    gen = lc.build_generator(sample_app.settings.model_copy(update={"use_langchain": True}), llm)
    assert gen is not None and gen.backend.startswith("Runnable")
    out = gen.invoke("[1] \"Paper\" p.1\ntext with {braces}", "What is {x}?")
    assert out == "ANSWER(2 msgs, user has SOURCES=True)"
    assert "{braces}" in calls["formatted"][-1]  # user content is inserted, not interpreted
    assert "".join(gen.stream("ctx", "q")).startswith("ANSWER")
    assert lc.build_generator(sample_app.settings.model_copy(update={"use_langchain": False}), llm) is None


# ------------------------------------------------------------------ hallucination benchmark
def test_groundedness_metric():
    ev = ["HyRAG reaches 45.8 EM on Natural Questions, compared with 41.5 EM for DPR."]
    g, hn, n = groundedness("HyRAG reaches 45.8 EM on Natural Questions.", ev)
    assert (g, hn, n) == (1.0, 0.0, 1)
    g, hn, n = groundedness("HyRAG reaches 97.2 EM on Natural Questions. Bananas grow on trees in warm places.", ev)
    assert g == 0.0 and hn == 0.5 and n == 2


def test_hallucination_benchmark_rag_beats_llm_only(sample_app):
    def fn(messages):
        if messages[0].content.startswith("You are a research assistant"):
            return "Reranking improves faithfulness by 37.9 points and doubles accuracy on 14 benchmarks."
        m = re.search(r"\[1\][^\n]*\n(.+?)(?:\.\s|\n)", messages[-1].content)
        return f"{m.group(1).strip()} [1]."

    pipe = RAGPipeline(sample_app.retriever, FakeLLM(fn=fn), sample_app.settings, sample_app.tracer)
    exs = load_eval_set(SAMPLE_DIR / "eval_set.jsonl")[:4]
    summary, rows = evaluate_hallucination(pipe, exs)
    s = summary.set_index("system")
    assert list(s.index) == ["LLM only", "RAG (no verification)", "RAG + verification"]
    assert s.loc["LLM only", "hallucinated_number_rate"] > s.loc["RAG + verification", "hallucinated_number_rate"]
    assert s.loc["RAG + verification", "grounded_rate"] > s.loc["LLM only", "grounded_rate"]
    with pytest.raises(ValueError):
        evaluate_hallucination(sample_app.pipeline, exs)  # extractive pipeline has no generative LLM


def test_composer_dedupes_evidence_across_sections(sample_app):
    review = sample_app.literature_review("hybrid retrieval and reranking", save=False)
    body = review.report_markdown.split("## References")[0]
    bullets = [re.sub(r"\[\d+\]", "", l).strip() for l in body.splitlines() if l.startswith("- ")]
    assert bullets and len(bullets) == len(set(bullets))


def test_exhausted_weak_review_is_never_verified(sample_app, monkeypatch):
    llm, _ = _review_llm()
    pipe = RAGPipeline(sample_app.retriever, llm, sample_app.settings, sample_app.tracer)
    finalize = pipe.finalize
    monkeypatch.setattr(pipe, "finalize", lambda *a, **kw: finalize(*a, **kw).model_copy(update={"faithfulness": 0.01}))
    review = LiteratureReviewAgents(pipe, max_rounds=1).run("hybrid retrieval and reranking")
    assert all(s.status == "insufficient" and not s.text and not s.citations for s in review.sections)
    assert not review.references
