"""LLM clients over plain HTTP (``requests``) - no vendor SDK needed.

* :class:`OllamaClient` - local models such as Llama 3 via https://ollama.com (default).
* :class:`OpenAICompatibleClient` - any OpenAI-style ``/chat/completions`` endpoint:
  Groq (hosted Llama 3, free tier), OpenAI, Together, LM Studio, vLLM, llama.cpp server.
* :class:`ExtractiveClient` - *no* LLM: answers are stitched from the best evidence
  sentences. Useful offline, for tests, and as a faithfulness baseline.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Iterator, Optional, Protocol

import requests

log = logging.getLogger(__name__)


@dataclass
class Message:
    role: str  # system | user | assistant
    content: str

    def to_dict(self) -> dict[str, str]:
        return {"role": self.role, "content": self.content}


class LLMError(RuntimeError):
    pass


class LLMClient(Protocol):
    name: str
    is_extractive: bool

    def generate(self, messages: list[Message], *, temperature: float = 0.1, max_tokens: int = 900,
                 json_schema: Optional[dict] = None) -> str: ...

    def stream(self, messages: list[Message], *, temperature: float = 0.1, max_tokens: int = 900) -> Iterator[str]: ...

    def health(self) -> tuple[bool, str]: ...


# --------------------------------------------------------------------------- Ollama
class OllamaClient:
    is_extractive = False

    def __init__(self, model: str = "llama3.1:8b", base_url: str = "http://localhost:11434", timeout: int = 180):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.name = f"ollama/{model}"

    def _payload(self, messages: list[Message], temperature: float, max_tokens: int, stream: bool,
                 json_schema: Optional[dict] = None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [m.to_dict() for m in messages],
            "stream": stream,
            "options": {"temperature": temperature, "num_predict": max_tokens, "num_ctx": 8192},
        }
        if json_schema is not None:
            # Ollama >= 0.5 accepts a full JSON schema ("structured outputs"); older versions accept "json".
            payload["format"] = json_schema or "json"
        return payload

    def generate(self, messages, *, temperature=0.1, max_tokens=900, json_schema=None) -> str:
        try:
            r = requests.post(f"{self.base_url}/api/chat",
                              json=self._payload(messages, temperature, max_tokens, False, json_schema),
                              timeout=self.timeout)
            if r.status_code == 400 and json_schema:  # very old Ollama: retry with plain JSON mode
                r = requests.post(f"{self.base_url}/api/chat",
                                  json=self._payload(messages, temperature, max_tokens, False, {}),
                                  timeout=self.timeout)
            r.raise_for_status()
            return r.json()["message"]["content"]
        except requests.ConnectionError as e:
            raise LLMError(f"Cannot reach Ollama at {self.base_url}. Is it running? (`ollama serve`)") from e
        except requests.HTTPError as e:
            raise LLMError(f"Ollama error: {e.response.text[:300] if e.response is not None else e}") from e
        except (KeyError, ValueError) as e:
            raise LLMError(f"Unexpected Ollama response: {e}") from e

    def stream(self, messages, *, temperature=0.1, max_tokens=900) -> Iterator[str]:
        try:
            with requests.post(f"{self.base_url}/api/chat",
                               json=self._payload(messages, temperature, max_tokens, True),
                               stream=True, timeout=self.timeout) as r:
                r.raise_for_status()
                for line in r.iter_lines():
                    if not line:
                        continue
                    data = json.loads(line)
                    if data.get("error"):
                        raise LLMError(data["error"])
                    piece = data.get("message", {}).get("content", "")
                    if piece:
                        yield piece
                    if data.get("done"):
                        break
        except requests.ConnectionError as e:
            raise LLMError(f"Cannot reach Ollama at {self.base_url}. Is it running? (`ollama serve`)") from e
        except requests.HTTPError as e:
            raise LLMError(f"Ollama error: {e.response.text[:300] if e.response is not None else e}") from e

    def list_models(self) -> list[str]:
        r = requests.get(f"{self.base_url}/api/tags", timeout=10)
        r.raise_for_status()
        return [m["name"] for m in r.json().get("models", [])]

    def health(self) -> tuple[bool, str]:
        try:
            models = self.list_models()
        except Exception as e:
            return False, f"Ollama not reachable at {self.base_url} ({type(e).__name__})"
        if self.model not in models and f"{self.model}:latest" not in models:
            return False, f"Model '{self.model}' not pulled. Run: ollama pull {self.model}"
        return True, f"Ollama OK - {self.model}"


# --------------------------------------------------------------------------- OpenAI-compatible
class OpenAICompatibleClient:
    is_extractive = False

    def __init__(self, model: str, base_url: str = "https://api.groq.com/openai/v1", api_key: str = "",
                 timeout: int = 120):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.name = f"openai-compatible/{model}"

    def _headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    def generate(self, messages, *, temperature=0.1, max_tokens=900, json_schema=None) -> str:
        payload: dict[str, Any] = {"model": self.model, "messages": [m.to_dict() for m in messages],
                                   "temperature": temperature, "max_tokens": max_tokens}
        if json_schema is not None:
            payload["response_format"] = {"type": "json_object"}
        try:
            r = requests.post(f"{self.base_url}/chat/completions", json=payload, headers=self._headers(),
                              timeout=self.timeout)
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"] or ""
        except requests.ConnectionError as e:
            raise LLMError(f"Cannot reach {self.base_url}") from e
        except requests.HTTPError as e:
            raise LLMError(f"API error {e.response.status_code if e.response is not None else ''}: "
                           f"{e.response.text[:300] if e.response is not None else e}") from e
        except (KeyError, IndexError, ValueError) as e:
            raise LLMError(f"Unexpected API response: {e}") from e

    def stream(self, messages, *, temperature=0.1, max_tokens=900) -> Iterator[str]:
        payload = {"model": self.model, "messages": [m.to_dict() for m in messages], "temperature": temperature,
                   "max_tokens": max_tokens, "stream": True}
        try:
            with requests.post(f"{self.base_url}/chat/completions", json=payload, headers=self._headers(),
                               stream=True, timeout=self.timeout) as r:
                r.raise_for_status()
                for raw in r.iter_lines():
                    if not raw:
                        continue
                    line = raw.decode("utf-8") if isinstance(raw, bytes) else raw
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    delta = json.loads(data)["choices"][0].get("delta", {}).get("content")
                    if delta:
                        yield delta
        except requests.ConnectionError as e:
            raise LLMError(f"Cannot reach {self.base_url}") from e
        except requests.HTTPError as e:
            raise LLMError(f"API error: {e.response.text[:300] if e.response is not None else e}") from e

    def health(self) -> tuple[bool, str]:
        try:
            r = requests.get(f"{self.base_url}/models", headers=self._headers(), timeout=10)
            if r.status_code == 401:
                return False, "API key rejected (401)"
            r.raise_for_status()
            return True, f"Endpoint OK - {self.model}"
        except Exception as e:
            return False, f"Endpoint not reachable: {type(e).__name__}"


# --------------------------------------------------------------------------- extractive
class ExtractiveClient:
    """Placeholder client: the RAG pipeline detects ``is_extractive`` and composes the
    answer from evidence sentences instead of calling a model."""

    is_extractive = True
    name = "extractive (no LLM)"

    def generate(self, messages, *, temperature=0.1, max_tokens=900, json_schema=None) -> str:
        raise LLMError("Extractive mode has no generative model.")

    def stream(self, messages, *, temperature=0.1, max_tokens=900) -> Iterator[str]:
        raise LLMError("Extractive mode has no generative model.")

    def health(self) -> tuple[bool, str]:
        return True, "Extractive mode (no LLM) - answers are quoted evidence."


def build_llm(provider: str, model: str, base_url: str = "", api_key: str = "", timeout: int = 180) -> LLMClient:
    if provider == "ollama":
        return OllamaClient(model, base_url or "http://localhost:11434", timeout)
    if provider == "openai_compatible":
        return OpenAICompatibleClient(model, base_url or "https://api.groq.com/openai/v1", api_key, timeout)
    if provider == "extractive":
        return ExtractiveClient()
    raise ValueError(f"Unknown LLM provider: {provider}")


def parse_json_response(text: str) -> Any:
    """Parse JSON from an LLM reply, tolerating ```json fences and leading/trailing chatter."""
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else t[3:]
        t = t.rsplit("```", 1)[0]
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        start, end = t.find(open_ch), t.rfind(close_ch)
        if start != -1 and end > start:
            try:
                return json.loads(t[start:end + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError("No valid JSON found in model output")
