"""LLM clients over plain HTTP (``requests``) - no vendor SDK needed.

* :class:`OpenAICompatibleClient` - any OpenAI-style ``/chat/completions`` endpoint. Default:
  Llama 3.3 70B on OpenRouter (free tier). Also Groq, OpenAI, Together, LM Studio, vLLM.
* :class:`OllamaClient` - local models such as Llama 3 via https://ollama.com.
* :class:`ExtractiveClient` - *no* LLM: answers are stitched from the best evidence
  sentences. Useful offline, for tests, and as a faithfulness baseline.
"""
from __future__ import annotations

import json
import logging
import time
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
RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


class OpenAICompatibleClient:
    """OpenAI-style chat client with retries (429 / 5xx, honouring Retry-After) and clear errors."""

    is_extractive = False

    def __init__(self, model: str, base_url: str = "https://openrouter.ai/api/v1", api_key: str = "",
                 timeout: int = 120, max_retries: int = 4, backoff: float = 2.0):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff = backoff
        self.name = f"{self.provider_label}/{model}"

    @property
    def provider_label(self) -> str:
        for host, label in (("cloudflare", "cloudflare"), ("openrouter", "openrouter"), ("groq", "groq"),
                            ("openai.com", "openai"),
                            ("together", "together")):
            if host in self.base_url:
                return label
        return "openai-compatible"

    def _headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        if "openrouter" in self.base_url:  # optional attribution headers recommended by OpenRouter
            h["HTTP-Referer"] = "https://github.com/Ak4shR/citense"
            h["X-Title"] = "Citense"
        return h

    def _require_key(self) -> None:
        if "{ACCOUNT_ID}" in self.base_url:
            raise LLMError("Cloudflare account ID missing. Add it on the Settings page "
                           "(dash.cloudflare.com → Workers AI → 'Use REST API').")
        if not self.api_key and "localhost" not in self.base_url and "127.0.0.1" not in self.base_url:
            raise LLMError(f"No API key set for {self.provider_label}. Add it on the Settings page "
                           "or put OPENROUTER_API_KEY=... in the .env file.")

    def _post(self, payload: dict, stream: bool = False) -> requests.Response:
        """POST with retries on rate limits / transient errors. Returns an OK response or raises LLMError."""
        self._require_key()
        delay = self.backoff
        last = ""
        for attempt in range(self.max_retries + 1):
            try:
                r = requests.post(f"{self.base_url}/chat/completions", json=payload, headers=self._headers(),
                                  stream=stream, timeout=self.timeout)
            except (requests.ConnectionError, requests.Timeout) as e:
                last = f"Cannot reach {self.base_url} ({type(e).__name__})"
                if attempt == self.max_retries:
                    raise LLMError(last) from e
            else:
                if r.status_code < 400:
                    return r
                body = r.text[:300]
                if r.status_code in (401, 403):
                    raise LLMError(f"API key rejected by {self.provider_label} ({r.status_code}). "
                                   "Check it (and the account ID for Cloudflare) on the Settings page.")
                if r.status_code == 402:
                    raise LLMError(f"{self.provider_label}: out of credits (402). Use a ':free' model or add credits.")
                if r.status_code == 400 and "response_format" in payload:
                    payload = {k: v for k, v in payload.items() if k != "response_format"}
                    continue  # some free hosts don't support JSON mode - retry without it
                if r.status_code not in RETRY_STATUS or attempt == self.max_retries:
                    hint = " - free-tier rate limit reached; wait a minute or try again later" \
                        if r.status_code == 429 else ""
                    raise LLMError(f"API error {r.status_code}{hint}: {body}")
                last = f"{r.status_code}: {body}"
                retry_after = r.headers.get("Retry-After", "")
                if retry_after.replace(".", "", 1).isdigit():
                    delay = min(float(retry_after), 30.0)
            log.warning("LLM request failed (%s); retrying in %.1fs", last, delay)
            time.sleep(delay)
            delay = min(delay * 2, 30.0)
        raise LLMError(last or "LLM request failed")

    def generate(self, messages, *, temperature=0.1, max_tokens=900, json_schema=None) -> str:
        payload: dict[str, Any] = {"model": self.model, "messages": [m.to_dict() for m in messages],
                                   "temperature": temperature, "max_tokens": max_tokens}
        if json_schema is not None:
            payload["response_format"] = {"type": "json_object"}
        r = self._post(payload)
        try:
            data = r.json()
            if "error" in data and not data.get("choices"):
                raise LLMError(f"API error: {str(data['error'])[:300]}")
            return data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, ValueError) as e:
            raise LLMError(f"Unexpected API response: {e}") from e

    def stream(self, messages, *, temperature=0.1, max_tokens=900) -> Iterator[str]:
        payload = {"model": self.model, "messages": [m.to_dict() for m in messages], "temperature": temperature,
                   "max_tokens": max_tokens, "stream": True}
        with self._post(payload, stream=True) as r:
            for raw in r.iter_lines():
                if not raw:
                    continue
                line = raw.decode("utf-8") if isinstance(raw, bytes) else raw
                if not line.startswith("data:"):
                    continue  # SSE comments such as ": OPENROUTER PROCESSING"
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    obj = json.loads(data)
                except ValueError:
                    continue
                if obj.get("error"):
                    raise LLMError(f"API error: {str(obj['error'])[:300]}")
                choices = obj.get("choices") or [{}]
                delta = choices[0].get("delta", {}).get("content")
                if delta:
                    yield delta

    def health(self) -> tuple[bool, str]:
        if "{ACCOUNT_ID}" in self.base_url:
            return False, "Cloudflare account ID missing - add it on the Settings page"
        if not self.api_key and "localhost" not in self.base_url:
            return False, f"No API key - add your {self.provider_label} key on the Settings page"
        try:
            if "cloudflare" in self.base_url:  # no /models route: send a 1-token request instead
                r = requests.post(f"{self.base_url}/chat/completions", headers=self._headers(), timeout=20,
                                  json={"model": self.model, "max_tokens": 1,
                                        "messages": [{"role": "user", "content": "ping"}]})
                if r.status_code in (401, 403):
                    return False, f"API token or account ID rejected ({r.status_code})"
                if r.status_code == 429:
                    return False, "Free daily allocation used up - resets at 00:00 UTC"
            elif "openrouter" in self.base_url:  # /models is public on OpenRouter; /key validates the key
                r = requests.get(f"{self.base_url}/key", headers=self._headers(), timeout=10)
            else:
                r = requests.get(f"{self.base_url}/models", headers=self._headers(), timeout=10)
            if r.status_code == 401:
                return False, "API key rejected (401)"
            r.raise_for_status()
            return True, f"{self.provider_label} - {self.model}"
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
        return OpenAICompatibleClient(model, base_url or "https://openrouter.ai/api/v1", api_key, timeout)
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
