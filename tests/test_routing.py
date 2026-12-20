"""Exercise routing through real service events with the in-memory adapters."""
import pytest

from tests.test_cloud_api import World, PDFS, cloud_service_api
from tests.conftest import FakeLLM


@pytest.fixture()
def service(tmp_path):
    world = World(tmp_path)
    world.upload(PDFS[0])
    try:
        yield world.rt.session(world.token, {"id": world.uid}), world.project
    finally:
        cloud_service_api.set_runtime(None)


def ask(service, question):
    svc, project = service
    events = list(svc.ask_stream(question, project_id=project))
    return events[-1]["data"]


@pytest.mark.parametrize("q, route", [("hi", "small_talk"), ("", "unclear"), ("How do I upload?", "help"),
                                      ("What is gravity?", "general"), ("Which paper is newest?", "library")])
def test_nonresearch_never_retrieves(service, monkeypatch, q, route):
    monkeypatch.setattr(service[0].pipeline, "ask_stream", lambda *a, **kw: pytest.fail("unexpected search"))
    service[0].rt.llm = FakeLLM(['{"route":"' + route + '"}'])
    result = ask(service, q)
    assert len(service[0].rt.llm.calls) == int(q not in ("", "hi"))
    assert result["route"] == route and result["answer"] and not result["citations"] and not result["sentences"]


def test_real_question_wins_over_greeting(service):
    assert ask(service, "Hi, what does this paper say about dense retrieval?")["route"] == "paper"


def test_bad_router_output_defaults_to_papers():
    from citense.cloud.routing import classify
    for reply in ('{"route":"other"}', '[]', 'not JSON', '{"route":"general","extra":0}', '{"route":null}'):
        llm = FakeLLM([reply])
        assert classify("Can you shed light on that finding?", llm, False) == "paper"
        assert len(llm.calls) == 1


def test_cloud_requires_confirmation_of_zero_retention(monkeypatch):
    from citense.cloud.service import CloudRuntime
    from citense.config import Settings
    runtime = CloudRuntime.__new__(CloudRuntime)
    runtime.settings = Settings(groq_api_key="fixture", gemini_api_key="fixture")
    monkeypatch.setenv("CITENSE_ALLOW_GEMINI", "1")
    monkeypatch.delenv("CITENSE_GROQ_ZDR", raising=False)
    assert runtime._build_llm().is_extractive
    monkeypatch.setenv("CITENSE_GROQ_ZDR", "1")
    llm = runtime._build_llm()
    assert not llm.is_extractive
    assert len(llm.providers) == 1 and llm.providers[0][0] == "Groq"


def test_general_opt_in_keeps_history_separate(service):
    svc, project = service
    generator = FakeLLM(['{"route":"general"}', '{"route":"general"}', "An explanation [1]."])
    svc.rt.llm = generator
    events = list(svc.ask_stream("What is gravity?", project_id=project))
    assert len(generator.calls) == 1 and events[-1]["data"]["route"] == "general"
    cid = events[0]["data"]["conversation_id"]
    result = list(svc.ask_stream("General explanation: What is gravity?", project_id=project,
                                 conversation_id=cid))[-1]["data"]
    assert result["answer"].startswith("General knowledge") and "[1]" not in result["answer"]
    assert not result["citations"] and not svc._history(cid)


@pytest.mark.parametrize("question", ["Do I have evidence for the hypothesis?", "What is gravity?", "How do I upload?"])
def test_nontrivial_intent_comes_from_model(question):
    from citense.cloud.routing import classify
    llm = FakeLLM(['{"route":"paper"}'])
    assert classify(question, llm, False) == "paper"
    assert len(llm.calls) == 1


@pytest.mark.parametrize("prefix", ["", "General explanation: "])
@pytest.mark.parametrize("word", ["attention", "crystallization"])
def test_general_request_checks_selected_source(service, prefix, word, monkeypatch):
    from types import SimpleNamespace
    svc, project = service
    svc.rt.llm = FakeLLM(['{"route":"general"}'])
    monkeypatch.setattr(svc.store, "documents_for", lambda ids: {i: SimpleNamespace(title="Attention Is All You Need") for i in ids})
    monkeypatch.setattr(svc.store, "get_full_text", lambda pid: "Study of crystallization.")
    assert ask(service, prefix + "What is " + word + "?")["route"] == "paper"
