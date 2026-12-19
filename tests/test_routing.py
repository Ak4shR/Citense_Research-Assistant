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
    result = ask(service, q)
    assert result["route"] == route and result["answer"] and not result["citations"] and not result["sentences"]


def test_real_question_wins_over_greeting(service):
    assert ask(service, "Hi, what does this paper say about dense retrieval?")["route"] == "paper"


def test_bad_router_output_defaults_to_papers():
    from citense.cloud.routing import classify
    for reply in ('{"route":"other"}', '[]', 'not JSON', '{"route":"general","extra":0}', '{"route":null}'):
        llm = FakeLLM([reply])
        assert classify("Can you shed light on that finding?", llm, False) == "paper"
        assert len(llm.calls) == 1
