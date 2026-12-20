"""No network or developer environment is required to test the live harness."""
from types import SimpleNamespace

import pytest
import requests

from evals.meter import Meter, Pause, stream_cost


def post():
    return requests.Request("POST", "https://api.cloudflare.com/client/v4/accounts/fixture/ai/run/embedding",
                            json={"text": ["public paper"]}).prepare()


def test_resume_without_network_and_persist_budget(tmp_path):
    meter = Meter(tmp_path)
    meter.send = lambda *a, **kw: SimpleNamespace(status_code=200, headers={"cf-ai-neurons": "2.5"},
                                                   content=b'{"success":true}', json=lambda: {"success": True})
    meter.request(None, post())
    meter.db.close()
    replay = Meter(tmp_path, replay=True)
    assert replay.spent == 2.5
    assert replay.request(None, post()).json()["success"]
    assert replay.events[-1]["replay"]
    other = post()
    other.body += b" "
    with pytest.raises(Pause, match="Uncached"):
        replay.request(None, other)
    replay.db.close()


def test_free_budget_and_rate_limit_stop(tmp_path):
    meter = Meter(tmp_path, limit=499)
    meter.send = lambda *a, **kw: pytest.fail("budget exceeded")
    with pytest.raises(Pause, match="budget"):
        meter.request(None, post())
    meter.limit = 501
    meter.send = lambda *a, **kw: SimpleNamespace(status_code=429, json=lambda: {"errors": [{"code": 4006}]})
    with pytest.raises(Pause, match="429"):
        meter.request(None, post())
    assert meter.stopped
    meter.db.close()


def test_meter_handles_cumulative_stream_usage():
    body = (b'data: {"usage":{"neurons":2}}\n'
            b'data: {"usage":{"prompt_tokens":5,"completion_tokens":3,"neurons":3.5}}\n'
            b'data: [DONE]\n')
    assert stream_cost(body) == 3.5


def test_shared_account_daily_ceiling(tmp_path):
    meter = Meter(tmp_path, limit=10000)
    assert meter.limit == 5000
    meter.db.close()


def test_diagnosis_follows_visible_text_across_page_boundaries():
    from evals.diagnose import diagnose
    targets = [dict(id="x", paper="a", page="5", snippet="the correct finding")]
    row = dict(answer=dict(contexts=[dict(chunk_id="c")]), result=dict(correct=0, hits=[]),
               evidence={"c": dict(paper="a", page=4, text="the correct finding")})
    assert diagnose(row, targets)["cause"] == "generation_or_grading"
    row["evidence"]["c"]["text"] = "a " * 1000 + "the correct finding"
    assert diagnose(row, targets)["cause"] == "retrieval"
    row["answer"]["route"] = "general"
    assert diagnose(row, targets)["cause"] == "routing"


def test_disposable_index_keeps_generated_content_out_of_evidence():
    from evals.experiments import index_paper
    from tests.conftest import FakeLLM
    from tests.cloud_fakes import FakeModels
    seen = []
    models = FakeModels()
    models.embed = lambda texts: seen.extend(texts)
    service = SimpleNamespace(rt=SimpleNamespace(llm=FakeLLM(["This describes the protocol."]), models=models))
    service._index = lambda row, parsed: models.embed(["Methods\nOriginal source"])
    parsed = SimpleNamespace(title="A title", pages=["Abstract"])
    original = models.embed
    for experiment in ("title", "context"):
        index_paper(service, {}, parsed, experiment)
        assert models.embed is original
    assert seen == ["A title\nMethods\nOriginal source", "This describes the protocol.\nMethods\nOriginal source"]
