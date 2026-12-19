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
