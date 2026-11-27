"""Agent-activity events + network view, comparison insights, and hardening of answer generation."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from citense.analysis.compare_insights import (Benchmark, benchmarks, coverage, head_to_head, most_similar_pair,
                                               set_overlap, takeaways, win_counts)
from citense.llm.clients import LLMError
from citense.schemas import AgentStep, ComparisonCell, GroundedAnswer, PaperComparison

from .conftest import FakeLLM

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
from flow import FLOWS, FlowState, ask_flow_state, flow_from_steps, render_flow  # noqa: E402


# ----------------------------------------------------------------------------- events from the real agents
def _collect(make_app, run):
    app = make_app()
    events: list[dict] = []
    result = run(app, events.append)
    return app, events, result


def _order(events):
    return [e["node"] for e in events if e["status"] == "running"]


def test_report_agents_emit_events_in_graph_order(make_app):
    app, events, report = _collect(make_app, lambda a, sink: a.paper_report(a.documents()[0].doc_id, on_event=sink))
    order = _order(events)
    assert order[:4] == ["planner", "extractor", "retriever", "writer"] and order[-1] == "composer"
    done = [e for e in events if e["status"] == "done"]
    assert {e["node"] for e in done} == set(FLOWS["report"].nodes)
    assert all(e["ms"] >= 0 for e in done) and report.sections
    # every running event is followed by a matching done event
    for node in FLOWS["report"].nodes:
        assert sum(e["node"] == node and e["status"] == "running" for e in events) == \
               sum(e["node"] == node and e["status"] == "done" for e in events)


def test_compare_and_review_agents_emit_events(make_app):
    app = make_app()
    ids = [d.doc_id for d in app.documents()[:2]]
    ev: list[dict] = []
    app.compare_papers(ids, on_event=ev.append)
    assert _order(ev)[0] == "planner" and "synthesizer" in _order(ev) and _order(ev)[-1] == "composer"
    ev2: list[dict] = []
    app.literature_review("hybrid retrieval", max_sections=2, max_rounds=1, on_event=ev2.append)
    assert set(_order(ev2)) == set(FLOWS["review"].nodes)


def test_retry_round_is_visible_in_events(make_app):
    # the fact-checker rejects the first drafts (invented claim), so the retriever runs a second round
    calls = {"n": 0}

    def reply(messages):
        calls["n"] += 1
        return "Quantum teleportation of cats was proven in 1850 [1]." if calls["n"] <= 6 else \
            "The provided sources do not contain enough information to answer this question."

    app = make_app(llm=FakeLLM(fn=reply))
    ev: list[dict] = []
    app.literature_review("hybrid retrieval", max_sections=2, max_rounds=2, on_event=ev.append)
    rounds = [e.get("round") for e in ev if e["node"] == "retriever" and e["status"] == "running"]
    assert rounds == [1, 2]
    fs = FlowState(FLOWS["review"])
    for e in ev:
        fs.apply(e)
    assert fs.retries == 1 and fs.nodes["retriever"].runs == 2 and "1×" in render_flow(fs)


def test_broken_event_sink_never_breaks_a_run(make_app):
    app = make_app()

    def boom(event):
        raise RuntimeError("UI crashed")

    report = app.paper_report(app.documents()[0].doc_id, on_event=boom)
    assert report.sections


def test_agent_failure_is_reported_as_error_event():
    from citense.agents.events import observed

    class Owner:
        def __init__(self):
            self.events = []
            self.on_event = self.events.append

    o = Owner()

    def bad(state):
        raise ValueError("nope")

    with pytest.raises(ValueError):
        observed(o, "writer", bad)({"round": 1})
    assert [e["status"] for e in o.events] == ["running", "error"] and "nope" in o.events[1]["detail"]


# ----------------------------------------------------------------------------- flow view
def test_flow_state_and_render():
    fs = FlowState(FLOWS["compare"])
    html0 = render_flow(fs)
    assert html0.count('class="cz-node waiting"') == len(FLOWS["compare"].nodes) and "0/7 steps" in html0
    fs.apply({"node": "planner", "status": "running"})
    assert fs.active == "planner" and "Now: Planner" in render_flow(fs) and "cz-node running" in render_flow(fs)
    fs.apply({"node": "planner", "status": "done", "ms": 1500, "detail": "plan <b>&</b>"})
    fs.apply({"node": "bogus", "status": "running"})  # ignored
    fs.apply({"node": "extractor", "status": "weird"})  # ignored
    out = render_flow(fs)
    assert "1.5 s" in out and "<b>&</b>" not in out and "&lt;b&gt;&amp;&lt;/b&gt;" in out  # escaped
    assert fs.total_ms == 1500 and fs.active is None
    assert render_flow(fs, compact=True).count("cz-flow-row") == 0


def test_flow_retry_resets_downstream_nodes():
    fs = FlowState(FLOWS["report"])
    for n in ("planner", "extractor", "retriever", "writer", "fact_checker"):
        fs.apply({"node": n, "status": "running"})
        fs.apply({"node": n, "status": "done", "ms": 10})
    fs.apply({"node": "retriever", "status": "running"})
    assert fs.retries == 1 and fs.nodes["writer"].status == "waiting" and fs.nodes["planner"].status == "done"


def test_flow_from_steps_and_ask_flow():
    steps = [AgentStep(agent="Planner", action="plan", ms=5), AgentStep(agent="Retriever", action="s", ms=7),
             AgentStep(agent="Fact-checker", action="v", ms=3), AgentStep(agent="Retriever", action="s", ms=4),
             AgentStep(agent="Unknown", action="x")]
    fs = flow_from_steps("review", steps)
    assert fs.nodes["retriever"].runs == 2 and fs.nodes["retriever"].ms == 11 and fs.retries == 1
    assert fs.nodes["writer"].status == "waiting"
    ask = ask_flow_state({"query_transform": 120, "retrieve_dense": 4, "retrieve_bm25": 2, "retrieve_rerank": 30,
                          "generate": 900, "verify": 40}, "ok", n_queries=3, n_sources=6, n_checked=4)
    assert all(n.status == "done" for n in ask.nodes.values()) and ask.nodes["query"].detail == "3 search queries"
    refused = ask_flow_state({"retrieve_dense": 4}, "insufficient_evidence")
    assert refused.nodes["writer"].status == "skipped" and refused.nodes["rerank"].status == "skipped"
    assert "Skipped" in render_flow(refused)


# ----------------------------------------------------------------------------- comparison insights
R = [
    {"doc_id": "a", "paper": "A", "method": "A-net", "dataset": "SQuAD", "metric": "f1", "value": 88.0,
     "higher_is_better": True},
    {"doc_id": "a", "paper": "A", "method": "baseline", "dataset": "squad ", "metric": "F1", "value": 80.0},
    {"doc_id": "b", "paper": "B", "method": "B-net", "dataset": "SQuAD", "metric": "f1", "value": 91.5},
    {"doc_id": "c", "paper": "C", "method": "C-net", "dataset": "SQuAD", "metric": "f1", "value": 85.0},
    {"doc_id": "a", "paper": "A", "method": "A-net", "dataset": "NQ", "metric": "latency ms", "value": 30,
     "higher_is_better": False},
    {"doc_id": "b", "paper": "B", "method": "B-net", "dataset": "NQ", "metric": "latency ms", "value": 45,
     "higher_is_better": False},
    {"doc_id": "c", "paper": "C", "method": "C-net", "dataset": "Only-C", "metric": "em", "value": 50},
    {"doc_id": "b", "paper": "B", "method": "x", "dataset": "NQ", "metric": "f1", "value": "not a number"},
]


def test_benchmarks_rank_best_value_per_paper():
    benches = benchmarks(R)
    assert [b.label for b in benches] == ["F1 on SQuAD", "Latency ms on NQ"]  # 'Only-C' has one paper
    squad = benches[0]
    assert [e["doc_id"] for e in squad.entries] == ["b", "a", "c"] and squad.entries[1]["method"] == "A-net"
    assert squad.winner == "b" and squad.margin == pytest.approx(3.5) and not squad.tied
    assert squad.gap_to_best(85.0) == pytest.approx(6.5)
    lat = benches[1]
    assert lat.winner == "a" and lat.gap_to_best(45) == pytest.approx(15)  # lower is better
    assert win_counts(benches, ["a", "b", "c"]) == {"a": 1, "b": 1, "c": 0}
    h = head_to_head(benches, ["a", "b", "c"])
    assert h[("a", "b")] == (1, 2) and h[("b", "a")] == (1, 2) and h[("c", "a")] == (0, 1)
    tie = Benchmark("D", "m", True, [{"doc_id": "x", "value": 1.0}, {"doc_id": "y", "value": 1.0}])
    assert tie.tied and win_counts([tie], ["x", "y"]) == {"x": 0, "y": 0}
    assert benchmarks([]) == [] and benchmarks([{"value": float("nan"), "dataset": "d", "metric": "m"}]) == []


def test_metric_label():
    from citense.analysis.compare_insights import metric_label

    assert [metric_label(m) for m in ("f1", "ndcg@10", "accuracy", "latency ms", "em", "rouge-l")] == \
        ["F1", "NDCG@10", "Accuracy", "Latency ms", "EM", "ROUGE-L"]


def test_set_overlap_is_case_insensitive():
    ov = set_overlap({"a": ["SQuAD", "NQ"], "b": ["squad", "TriviaQA"], "c": ["SQuAD ", "NQ"]})
    assert ov["all"] == ["SQuAD"] and ov["some"] == {"NQ": ["a", "c"]}
    assert ov["unique"] == {"a": [], "b": ["TriviaQA"], "c": []}
    assert set_overlap({"a": ["x"]})["all"] == []  # one paper shares nothing


def _comp():
    cells = [ComparisonCell(doc_id=d, aspect=a, text="t [1]", status="verified" if (d, a) != ("c", "Limitations")
                            else "not_reported") for d in "abc" for a in ("Key results", "Limitations")]
    return PaperComparison(doc_ids=["a", "b", "c"], titles={"a": "Alpha", "b": "Beta", "c": "Gamma"},
                           years={"a": 2019, "b": 2023, "c": None}, aspects=["Key results", "Limitations"],
                           cells=cells, results=R, datasets={"a": ["SQuAD"], "b": ["squad"], "c": ["SQuAD"]},
                           similarity=[[1, .2, .7], [.2, 1, .3], [.7, .3, 1]])


def test_takeaways_and_coverage():
    comp = _comp()
    names = {"a": "Alpha", "b": "Beta", "c": "Gamma"}
    cov = coverage(comp)
    assert cov["c"] == {"Key results": True, "Limitations": False}
    assert most_similar_pair(comp) == ("a", "c", 0.7)
    text = " ".join(t["text"] for t in takeaways(comp, names))
    assert "best reported result on 1 of 2" in text and "SQuAD" in text and "2019–2023" in text
    assert "**Alpha** and **Gamma** are the most alike" in text and "Gamma** says little about limitations" in text
    empty = PaperComparison(doc_ids=["a", "b"], titles={"a": "A", "b": "B"}, aspects=[])
    assert takeaways(empty, {"a": "A", "b": "B"}) == []


# ----------------------------------------------------------------------------- generation hardening
class NumericStreamLLM(FakeLLM):
    """Mimics Cloudflare: digits arrive as JSON numbers, plus empty/None chunks."""

    def stream(self, messages, **kw):
        self.calls.append(messages)
        yield from ["Reranking improves faithfulness by ", 1, 2, None, "", " points [1]."]


def test_pipeline_stream_handles_non_string_tokens(make_app):
    app = make_app(llm=NumericStreamLLM())
    items = list(app.ask_stream("How much does cross-encoder reranking improve faithfulness?"))
    final = items[-1]
    assert isinstance(final, GroundedAnswer) and final.status != "error"
    assert all(isinstance(i, str) for i in items[:-1]) and "by 12 points" in "".join(items[:-1])


def test_pipeline_stream_turns_unexpected_errors_into_a_message(make_app):
    class Broken(FakeLLM):
        def stream(self, messages, **kw):
            yield "partial "
            raise TypeError("validation error for AIMessageChunk")

    app = make_app(llm=Broken())
    final = list(app.ask_stream("Does reranking improve faithfulness?"))[-1]
    assert final.status == "error" and "unexpected response" in final.answer and "AIMessageChunk" not in final.answer


def test_provider_failure_message_is_friendly(make_app):
    app = make_app(llm=FakeLLM(fail=True))
    final = list(app.ask_stream("Does reranking improve faithfulness?"))[-1]
    assert final.status == "error" and "fake failure" in final.answer


def test_langchain_generator_uses_citense_client(make_app):
    pytest.importorskip("langchain_core")
    from citense.rag.lc_chain import LangChainGenerator

    app = make_app(llm=NumericStreamLLM())
    gen = LangChainGenerator(app.settings, app.llm)
    assert gen.backend.startswith("Runnable(")
    out = "".join(gen.stream("[1] some context", "q?"))
    assert out == "Reranking improves faithfulness by 12 points [1]."


def test_refusal_hides_meaningless_scores(monkeypatch):
    """A refusal used to show 'Faithfulness 100% · Cited sentences 100%'."""
    from .fake_streamlit import FakeStreamlit

    st = FakeStreamlit()
    monkeypatch.setitem(sys.modules, "streamlit", st)
    try:
        sys.modules.pop("ui", None)
        import ui

        refusal = GroundedAnswer(question="q?", answer="The provided sources do not contain enough information.",
                                 status="insufficient_evidence", faithfulness=1.0, citation_coverage=1.0)
        ui.render_answer(refusal, key="r")
        html_out = " ".join(str(v) for k, v in st.rendered if k == "markdown")
        assert "Faithfulness" not in html_out and "Cited Sentences" not in html_out and "0 Sources" not in html_out
        assert "Not enough evidence" in html_out
    finally:
        sys.modules.pop("ui", None)


def test_llm_error_subclass_preserved():
    assert issubclass(LLMError, Exception)
