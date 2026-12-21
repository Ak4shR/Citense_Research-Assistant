"""HTTP-level tests for the LLM clients, with ``requests`` mocked (no server needed)."""
from __future__ import annotations

import json

import pytest
import requests

from citense.llm import clients
from citense.llm.clients import (
    ExtractiveClient,
    LLMError,
    Message,
    OpenAICompatibleClient,
    RouterClient,
    build_llm,
    parse_json_response,
)

MSGS = [Message("system", "s"), Message("user", "u")]


class FakeResp:
    def __init__(self, status=200, payload=None, lines=None, text="", headers=None):
        self.status_code = status
        self.headers = headers or {}
        self._payload = payload
        self._lines = lines or []
        self.text = text or json.dumps(payload or {})

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(response=self)

    def iter_lines(self):
        yield from self._lines

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _sse(*objs):
    return [("data: " + json.dumps(o)).encode() for o in objs] + [b"data: [DONE]"]


def test_stream_coerces_numeric_and_list_tokens(monkeypatch):
    """Cloudflare streams digits as JSON numbers ({"content": 5}); that used to crash generation."""
    lines = _sse({"choices": [{"delta": {"content": "Top-"}}]}, {"choices": [{"delta": {"content": 5}}]},
                 {"choices": [{"delta": {"content": 0.5}}]}, {"choices": [{"delta": {"content": None}}]},
                 {"choices": [{"delta": {}}]}, {"choices": []},
                 {"choices": [{"delta": {"content": [{"type": "text", "text": " acc"}]}}]})
    monkeypatch.setattr(clients.requests, "post", lambda *a, **k: FakeResp(lines=lines))
    out = list(OpenAICompatibleClient("m", "https://x/v1", "k").stream(MSGS))
    assert all(isinstance(t, str) for t in out)
    assert "".join(out) == "Top-50.5 acc"


@pytest.mark.parametrize("content,expected", [(7, "7"), ([{"text": "a"}, "b"], "ab"), ("s", "s")])
def test_generate_coerces_content(monkeypatch, content, expected):
    monkeypatch.setattr(clients.requests, "post",
                        lambda *a, **k: FakeResp(payload={"choices": [{"message": {"content": content}}]}))
    assert OpenAICompatibleClient("m", "https://x/v1", "k").generate(MSGS) == expected


def test_stream_error_event_and_dropped_connection(monkeypatch):
    monkeypatch.setattr(clients.requests, "post",
                        lambda *a, **k: FakeResp(lines=_sse({"error": {"message": "quota"}})))
    with pytest.raises(LLMError, match="quota"):
        list(OpenAICompatibleClient("m", "https://x/v1", "k").stream(MSGS))

    class Dropping(FakeResp):
        def iter_lines(self):
            yield b'data: {"choices":[{"delta":{"content":"a"}}]}'
            raise requests.exceptions.ChunkedEncodingError("reset")

    monkeypatch.setattr(clients.requests, "post", lambda *a, **k: Dropping())
    with pytest.raises(LLMError, match="interrupted"):
        list(OpenAICompatibleClient("m", "https://x/v1", "k").stream(MSGS))


def test_missing_credentials_errors():
    with pytest.raises(LLMError, match="account ID"):
        OpenAICompatibleClient("m", "https://api.cloudflare.com/client/v4/accounts/{ACCOUNT_ID}/ai/v1", "k").generate(MSGS)
    with pytest.raises(LLMError, match="No API key"):
        OpenAICompatibleClient("m", "https://api.groq.com/openai/v1", "").generate(MSGS)


class ScriptedClient:
    """Stands in for one hosted provider inside the router."""

    def __init__(self, name, fail=None, tokens=("ok",), fail_after=None):
        self.name, self.fail, self.tokens, self.fail_after, self.calls = name, fail, tokens, fail_after, 0

    def generate(self, messages, **kw):
        self.calls += 1
        if self.fail:
            raise LLMError(self.fail)
        return "".join(self.tokens)

    def stream(self, messages, **kw):
        self.calls += 1
        if self.fail:
            raise LLMError(self.fail)
        for i, t in enumerate(self.tokens):
            if self.fail_after is not None and i == self.fail_after:
                raise LLMError("dropped")
            yield t

    def health(self):
        return (not self.fail, self.fail or "ok")


def test_router_fails_over_and_cools_down():
    a = ScriptedClient("cf", fail="API error 429 - free-tier rate limit reached")
    b = ScriptedClient("groq", tokens=("from ", "groq"))
    r = RouterClient([("Cloudflare", a), ("Groq", b)])
    assert r.generate(MSGS) == "from groq" and r.last_used == "Groq"
    assert r.generate(MSGS) == "from groq"
    assert a.calls == 1, "a rate-limited provider is skipped while cooling down"
    assert "cf" in r.last_errors


def test_router_stream_fails_over_only_before_first_token():
    a = ScriptedClient("cf", fail="API error 503")
    b = ScriptedClient("groq", tokens=("x", "y"))
    assert "".join(RouterClient([("A", a), ("B", b)]).stream(MSGS)) == "xy"
    c = ScriptedClient("cf", tokens=("x", "y", "z"), fail_after=1)
    d = ScriptedClient("groq", tokens=("never",))
    with pytest.raises(LLMError, match="dropped"):
        list(RouterClient([("A", c), ("B", d)]).stream(MSGS))
    assert d.calls == 0, "never switch models in the middle of an answer"


def test_router_all_unavailable_message_and_retry_when_all_cooling():
    a, b = ScriptedClient("cf", fail="401 rejected"), ScriptedClient("groq", fail="API error 500")
    r = RouterClient([("A", a), ("B", b)])
    with pytest.raises(LLMError, match="All AI providers"):
        r.generate(MSGS)
    a.fail = None
    assert r.generate(MSGS) == "ok", "when every provider is cooling down the router still tries them"


def test_router_long_cooldown_for_quota():
    a, b = ScriptedClient("cf", fail="you have used up your daily free allocation"), ScriptedClient("g")
    r = RouterClient([("A", a), ("B", b)], cooldown_s=10)
    r.generate(MSGS)
    assert r._until["cf"] - clients.time.time() > 100


def test_router_health_and_validation():
    r = RouterClient([("A", ScriptedClient("cf", fail="down")), ("B", ScriptedClient("g"))])
    ok, msg = r.health()
    assert ok and "A: down" in msg and "B: ready" in msg
    with pytest.raises(ValueError):
        RouterClient([])


def test_openai_compatible_generate_and_stream(monkeypatch):
    seen = {}

    def fake_post(url, json=None, headers=None, timeout=None, stream=False):
        seen.update(url=url, payload=json, headers=headers)
        if stream:
            return FakeResp(lines=[b'data: {"choices":[{"delta":{"content":"Hi"}}]}', b"",
                                   b'data: {"choices":[{"delta":{"content":" there"}}]}', b"data: [DONE]"])
        return FakeResp(payload={"choices": [{"message": {"content": "answer"}}]})

    monkeypatch.setattr(clients.requests, "post", fake_post)
    c = OpenAICompatibleClient("llama-3.1-8b-instant", "https://api.groq.com/openai/v1", api_key="k")
    assert c.generate(MSGS, json_schema={}) == "answer"
    assert seen["url"].endswith("/chat/completions")
    assert seen["headers"]["Authorization"] == "Bearer k"
    assert seen["payload"]["response_format"] == {"type": "json_object"}
    assert "".join(c.stream(MSGS)) == "Hi there"


def test_openai_compatible_http_error(monkeypatch):
    monkeypatch.setattr(clients.requests, "post", lambda *a, **k: FakeResp(status=401, payload={}, text="bad key"))
    with pytest.raises(LLMError, match="401"):
        OpenAICompatibleClient("m", api_key="x").generate(MSGS)


def test_build_llm_and_extractive():
    with pytest.raises(ValueError):
        build_llm("ollama", "m")  # local models are not supported
    assert isinstance(build_llm("openai_compatible", "m"), OpenAICompatibleClient)
    ex = build_llm("extractive", "")
    assert isinstance(ex, ExtractiveClient) and ex.is_extractive and ex.health()[0]
    with pytest.raises(LLMError):
        ex.generate(MSGS)
    with pytest.raises(ValueError):
        build_llm("nope", "m")


@pytest.mark.parametrize("raw,expected", [
    ('{"a": 1}', {"a": 1}),
    ('```json\n{"a": 2}\n```', {"a": 2}),
    ('Sure! Here is the JSON:\n{"a": 3}\nHope it helps', {"a": 3}),
    ("[1, 2]", [1, 2]),
])
def test_parse_json_response(raw, expected):
    assert parse_json_response(raw) == expected


def test_parse_json_response_failure():
    with pytest.raises(ValueError):
        parse_json_response("no json here")


# ------------------------------------------------------------------ cloud (OpenRouter) behaviour
def test_cloudflare_llama_is_default_and_account_id_is_filled(monkeypatch):
    from citense.config import Settings

    s = Settings(workspace="/tmp/citense-default-test")
    assert s.llm_provider == "openai_compatible" and "cloudflare.com" in s.llm_base_url
    assert s.llm_model == "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
    assert "{ACCOUNT_ID}" in s.llm_endpoint  # not configured yet
    c = build_llm("openai_compatible", s.llm_model, s.llm_endpoint, "tok")
    with pytest.raises(LLMError, match="account ID"):
        c.generate(MSGS)
    assert not c.health()[0]
    s2 = s.model_copy(update={"llm_account_id": " abc123 "})
    assert s2.llm_endpoint == "https://api.cloudflare.com/client/v4/accounts/abc123/ai/v1"
    seen = {}

    def fake_post(url, json=None, headers=None, timeout=None, stream=False):
        seen.update(url=url, payload=json)
        return FakeResp(status=200, payload={"choices": [{"message": {"content": "pong"}}]})

    monkeypatch.setattr(clients.requests, "post", fake_post)
    c2 = build_llm("openai_compatible", s2.llm_model, s2.llm_endpoint, "tok")
    assert c2.name.startswith("cloudflare/") and c2.generate(MSGS) == "pong"
    assert seen["url"] == "https://api.cloudflare.com/client/v4/accounts/abc123/ai/v1/chat/completions"
    assert c2.health()[0] and seen["payload"]["max_tokens"] == 1
    monkeypatch.setattr(clients.requests, "post", lambda *a, **k: FakeResp(status=429, text="quota"))
    ok, msg = c2.health()
    assert not ok and "00:00 UTC" in msg


def test_openrouter_sends_attribution_headers(monkeypatch):
    seen = {}

    def fake_post(url, json=None, headers=None, timeout=None, stream=False):
        seen.update(headers=headers)
        return FakeResp(payload={"choices": [{"message": {"content": "ok"}}]})

    monkeypatch.setattr(clients.requests, "post", fake_post)
    c = build_llm("openai_compatible", "google/gemma-4-31b-it:free", "https://openrouter.ai/api/v1", "sk-or-test")
    assert c.name.startswith("openrouter/") and c.generate(MSGS) == "ok"
    assert seen["headers"]["X-Title"] == "Citense" and seen["headers"]["Authorization"] == "Bearer sk-or-test"


def test_missing_api_key_gives_clear_error_and_health(monkeypatch):
    monkeypatch.setattr(clients.requests, "post", lambda *a, **k: pytest.fail("must not call the API without a key"))
    c = OpenAICompatibleClient("m", "https://openrouter.ai/api/v1", api_key="")
    with pytest.raises(LLMError, match="No API key"):
        c.generate(MSGS)
    ok, msg = c.health()
    assert not ok and "API key" in msg
    # local model servers are no longer supported: a key is always required
    with pytest.raises(LLMError, match="No API key"):
        OpenAICompatibleClient("m", "http://localhost:1234/v1").generate(MSGS)


def test_retries_on_429_then_succeeds(monkeypatch):
    calls, sleeps = [], []
    seq = [FakeResp(status=429, text="rate limited", headers={"Retry-After": "1"}),
           FakeResp(status=503, text="busy"),
           FakeResp(payload={"choices": [{"message": {"content": "finally"}}]})]
    monkeypatch.setattr(clients.requests, "post", lambda *a, **k: calls.append(1) or seq[len(calls) - 1])
    monkeypatch.setattr(clients.time, "sleep", sleeps.append)
    c = OpenAICompatibleClient("m", api_key="k", backoff=0.5)
    assert c.generate(MSGS) == "finally"
    assert len(calls) == 3 and sleeps == [1.0, 2.0]


def test_gives_up_after_max_retries_with_rate_limit_hint(monkeypatch):
    monkeypatch.setattr(clients.requests, "post", lambda *a, **k: FakeResp(status=429, text="slow down"))
    monkeypatch.setattr(clients.time, "sleep", lambda s: None)
    with pytest.raises(LLMError, match="rate limit"):
        OpenAICompatibleClient("m", api_key="k", max_retries=2).generate(MSGS)


def test_json_mode_unsupported_falls_back(monkeypatch):
    payloads = []

    def fake_post(url, json=None, headers=None, timeout=None, stream=False):
        payloads.append(dict(json))
        if "response_format" in json:
            return FakeResp(status=400, text="response_format not supported")
        return FakeResp(payload={"choices": [{"message": {"content": '{"a": 1}'}}]})

    monkeypatch.setattr(clients.requests, "post", fake_post)
    out = OpenAICompatibleClient("m", api_key="k").generate(MSGS, json_schema={})
    assert out == '{"a": 1}' and len(payloads) == 2 and "response_format" not in payloads[1]


def test_402_and_stream_errors(monkeypatch):
    monkeypatch.setattr(clients.requests, "post", lambda *a, **k: FakeResp(status=402, text="no credits"))
    with pytest.raises(LLMError, match="credits"):
        OpenAICompatibleClient("m", api_key="k").generate(MSGS)
    monkeypatch.setattr(clients.requests, "post", lambda *a, **k: FakeResp(
        lines=[b": OPENROUTER PROCESSING", b'data: {"choices":[{"delta":{"content":"a"}}]}',
               b'data: {"error":{"message":"provider down"}}']))
    with pytest.raises(LLMError, match="provider down"):
        list(OpenAICompatibleClient("m", api_key="k").stream(MSGS))


def test_openrouter_health_validates_key(monkeypatch):
    urls = []
    monkeypatch.setattr(clients.requests, "get", lambda url, **k: urls.append(url) or FakeResp(status=401))
    ok, msg = OpenAICompatibleClient("m", "https://openrouter.ai/api/v1", api_key="bad").health()
    assert not ok and "401" in msg and urls[-1].endswith("/key")
    monkeypatch.setattr(clients.requests, "get", lambda url, **k: FakeResp(payload={"data": {}}))
    assert OpenAICompatibleClient("m", "https://openrouter.ai/api/v1", api_key="good").health()[0]


def test_update_env_replaces_appends_and_quotes(tmp_path, monkeypatch):
    import os

    from citense.envfile import update_env

    p = tmp_path / ".env"
    p.write_text("# comment\nCITENSE_LLM_PROVIDER=ollama\n# CITENSE_LLM_API_KEY=old\nOTHER=1\nCITENSE_LLM_PROVIDER=dup\n")
    monkeypatch.delenv("CITENSE_LLM_MODEL", raising=False)
    update_env(p, {"CITENSE_LLM_PROVIDER": "openai_compatible", "CITENSE_LLM_API_KEY": "sk-1",
                   "CITENSE_LLM_MODEL": "a b"}, set_process_env=False)
    lines = p.read_text().splitlines()
    assert lines[0] == "# comment" and "OTHER=1" in lines
    assert "# CITENSE_LLM_API_KEY=old" in lines  # commented examples are preserved
    assert lines.count("CITENSE_LLM_PROVIDER=openai_compatible") == 1 and not any("dup" in l for l in lines)
    assert "CITENSE_LLM_API_KEY=sk-1" in lines and 'CITENSE_LLM_MODEL="a b"' in lines
    assert "CITENSE_LLM_MODEL" not in os.environ
    with pytest.raises(ValueError):
        update_env(p, {"bad-key": "x"})
    with pytest.raises(ValueError):
        update_env(p, {"GOOD": "two\nlines"})


def test_empty_answer_is_an_error_so_the_router_fails_over(monkeypatch):
    """Reasoning models can spend the whole budget thinking and return no content."""
    empty = {"choices": [{"message": {"content": "", "reasoning_content": "thinking..."}}]}
    monkeypatch.setattr(clients.requests, "post", lambda *a, **k: FakeResp(payload=empty))
    c = OpenAICompatibleClient("m", "https://x/v1", "k")
    with pytest.raises(LLMError, match="empty"):
        c.generate(MSGS)
    lines = _sse({"choices": [{"delta": {"reasoning_content": "hmm"}}]}, {"choices": [{"delta": {}}]})
    monkeypatch.setattr(clients.requests, "post", lambda *a, **k: FakeResp(lines=lines))
    with pytest.raises(LLMError, match="empty"):
        list(c.stream(MSGS))
    b = ScriptedClient("groq", tokens=("ok",))
    assert "".join(RouterClient([("CF", c), ("Groq", b)]).stream(MSGS)) == "ok"


def test_read_timeout_is_not_retried(monkeypatch):
    calls = []

    def hang(*a, **k):
        calls.append(1)
        raise requests.ReadTimeout("slow")
    monkeypatch.setattr(clients.requests, "post", hang)
    with pytest.raises(LLMError, match="ReadTimeout"):
        OpenAICompatibleClient("m", "https://x/v1", "k", max_retries=3).generate(MSGS)
    assert len(calls) == 1


def test_retry_fallback_stream_metrics_are_numeric_and_private(monkeypatch):
    from citense.observability.calls import collect
    first = OpenAICompatibleClient("private-value", "https://api.cloudflare.com", "fake", max_retries=1)
    second = OpenAICompatibleClient("openai/gpt-oss-120b", "https://api.groq.com", "fake")
    responses = iter([FakeResp(429), FakeResp(503), FakeResp(lines=_sse(
        {"choices": [{"delta": {"content": "private-value"}}]}, {"usage": {"completion_tokens": 4}}))])
    monkeypatch.setattr(clients.requests, "post", lambda *a, **k: next(responses))
    monkeypatch.setattr(clients.time, "sleep", lambda n: None)
    metrics = {}
    with collect(metrics):
        assert list(RouterClient([("Cloudflare Workers AI", first), ("Groq", second)]).stream(MSGS))
    a, b = metrics["calls"]
    assert a["errors"] == [429, 503] and a["retries"] == 1 and a["wait_ms"] >= 0
    assert b["fallback"] and b["provider"] == "Groq" and b["tokens"] == 4
    assert b["ttft_ms"] >= 0 and b["tokens_s"] > 0
    assert "private-value" not in json.dumps(metrics)
