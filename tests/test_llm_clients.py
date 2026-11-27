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
    OllamaClient,
    OpenAICompatibleClient,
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


def test_ollama_generate_sends_expected_payload(monkeypatch):
    seen = {}

    def fake_post(url, json=None, timeout=None, stream=False):
        seen.update(url=url, payload=json)
        return FakeResp(payload={"message": {"content": "hello [1]"}})

    monkeypatch.setattr(clients.requests, "post", fake_post)
    out = OllamaClient("llama3.1:8b", "http://h:11434/").generate(MSGS, temperature=0.2, max_tokens=50)
    assert out == "hello [1]"
    assert seen["url"] == "http://h:11434/api/chat"
    assert seen["payload"]["options"]["temperature"] == 0.2
    assert seen["payload"]["options"]["num_predict"] == 50
    assert seen["payload"]["stream"] is False and "format" not in seen["payload"]


def test_ollama_json_schema_and_fallback_on_400(monkeypatch):
    payloads = []

    def fake_post(url, json=None, timeout=None, stream=False):
        payloads.append(json)
        if len(payloads) == 1:
            return FakeResp(status=400, payload={}, text="bad format")
        return FakeResp(payload={"message": {"content": "{}"}})

    monkeypatch.setattr(clients.requests, "post", fake_post)
    OllamaClient().generate(MSGS, json_schema={"type": "object"})
    assert payloads[0]["format"] == {"type": "object"}
    assert payloads[1]["format"] == "json"


def test_ollama_stream(monkeypatch):
    lines = [json.dumps({"message": {"content": p}, "done": False}).encode() for p in ["Hel", "lo"]]
    lines.append(json.dumps({"message": {"content": ""}, "done": True}).encode())
    monkeypatch.setattr(clients.requests, "post", lambda *a, **k: FakeResp(lines=lines))
    assert "".join(OllamaClient().stream(MSGS)) == "Hello"


def test_ollama_connection_error_is_friendly(monkeypatch):
    def boom(*a, **k):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(clients.requests, "post", boom)
    with pytest.raises(LLMError, match="Is it running"):
        OllamaClient().generate(MSGS)
    with pytest.raises(LLMError):
        list(OllamaClient().stream(MSGS))


def test_ollama_health(monkeypatch):
    monkeypatch.setattr(clients.requests, "get",
                        lambda *a, **k: FakeResp(payload={"models": [{"name": "llama3.1:8b"}]}))
    assert OllamaClient("llama3.1:8b").health()[0] is True
    ok, msg = OllamaClient("llama3.2:3b").health()
    assert not ok and "ollama pull llama3.2:3b" in msg

    def boom(*a, **k):
        raise requests.ConnectionError()

    monkeypatch.setattr(clients.requests, "get", boom)
    assert OllamaClient().health()[0] is False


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
    assert isinstance(build_llm("ollama", "m"), OllamaClient)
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
    # local servers (LM Studio, vLLM) need no key
    monkeypatch.setattr(clients.requests, "post",
                        lambda *a, **k: FakeResp(payload={"choices": [{"message": {"content": "local"}}]}))
    assert OpenAICompatibleClient("m", "http://localhost:1234/v1").generate(MSGS) == "local"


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
