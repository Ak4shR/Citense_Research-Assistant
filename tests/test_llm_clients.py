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
    def __init__(self, status=200, payload=None, lines=None, text=""):
        self.status_code = status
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
