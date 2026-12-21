"""Hosted LLM clients over plain HTTP (``requests``) - no vendor SDK, no local models.

* :class:`OpenAICompatibleClient` - any OpenAI-style ``/chat/completions`` endpoint
  (Cloudflare Workers AI, Groq, Google Gemini, OpenRouter, ...), with retries and clear errors.
* :class:`RouterClient` - tries several free providers in order and fails over automatically when one
  is rate-limited, out of quota or down, so the app keeps answering when a single free tier runs out.
* :class:`ExtractiveClient` - *no* LLM: answers are stitched from the best evidence sentences.
  Used when no provider is configured, offline, in tests and as a faithfulness baseline.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass
from typing import Any, Iterator, Optional, Protocol

import requests

from ..observability import calls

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


# --------------------------------------------------------------------------- OpenAI-compatible
RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


def _as_text(content: Any) -> str:
    """Normalise message content: some providers send numeric tokens as JSON numbers (e.g. 5) or a list of
    content parts instead of a string."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(_as_text(p.get("text", "") if isinstance(p, dict) else p) for p in content)
    if isinstance(content, (int, float)) and not isinstance(content, bool):
        return str(content)
    return str(content)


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
                            ("generativelanguage.googleapis", "gemini"), ("openai.com", "openai"),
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
            raise LLMError("Cloudflare account ID missing. Run `citense configure` or set CLOUDFLARE_ACCOUNT_ID "
                           "in the hosting secrets.")
        if not self.api_key:
            raise LLMError(f"No API key set for {self.provider_label}. Run `citense configure` or add it to "
                           "the hosting secrets.")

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
                calls.failure(0)
                last = f"Cannot reach {self.base_url} ({type(e).__name__})"
                # a hung model rarely recovers on retry: give up so the router can try the next provider
                if attempt == self.max_retries or isinstance(e, requests.ReadTimeout):
                    raise LLMError(last) from e
            else:
                if r.status_code < 400:
                    return r
                calls.failure(r.status_code)
                body = r.text[:300]
                if r.status_code in (401, 403):
                    raise LLMError(f"API key rejected by {self.provider_label} ({r.status_code}). "
                                   "Check the key (and the account ID for Cloudflare) with `citense configure`.")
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
            log.warning("LLM request failed. Retrying in %.1fs", delay)
            calls.backoff(time.sleep, delay)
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
            calls.usage(data)
            if "error" in data and not data.get("choices"):
                raise LLMError(f"API error: {str(data['error'])[:300]}")
            out = _as_text(data["choices"][0]["message"].get("content"))
        except (KeyError, IndexError, ValueError) as e:
            raise LLMError(f"Unexpected API response: {e}") from e
        if not out.strip():  # reasoning models can spend the whole budget thinking and return nothing
            raise LLMError(f"{self.provider_label} returned an empty answer")
        return out

    def stream(self, messages, *, temperature=0.1, max_tokens=900) -> Iterator[str]:
        payload = {"model": self.model, "messages": [m.to_dict() for m in messages], "temperature": temperature,
                   "max_tokens": max_tokens, "stream": True}
        with self._post(payload, stream=True) as r:
            try:
                got = False
                for tok in self._iter_sse(r):
                    got = True
                    yield tok
                if not got:
                    raise LLMError(f"{self.provider_label} returned an empty answer")
            except requests.RequestException as e:  # connection dropped mid-stream
                raise LLMError(f"Connection to {self.provider_label} was interrupted ({type(e).__name__})") from e

    @staticmethod
    def _iter_sse(r) -> Iterator[str]:
        if True:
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
                calls.usage(obj)
                choices = obj.get("choices") or [{}]
                delta = _as_text((choices[0].get("delta") or {}).get("content"))
                if delta:
                    yield delta

    def health(self) -> tuple[bool, str]:
        if "{ACCOUNT_ID}" in self.base_url:
            return False, "Cloudflare account ID missing"
        if not self.api_key:
            return False, f"No {self.provider_label} API key"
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


class RouterClient:
    """Fail-over across hosted providers. A provider that is rate-limited, out of quota, unreachable or rejects
    the request is put on cooldown and the next one is tried; streaming falls back only before the first token."""

    is_extractive = False

    def __init__(self, providers: list[tuple[str, OpenAICompatibleClient]], cooldown_s: float = 90.0):
        if not providers:
            raise ValueError("RouterClient needs at least one provider")
        self.providers = providers  # (display label, client)
        self.cooldown_s = cooldown_s
        self._until: dict[str, float] = {}
        self._lock = threading.Lock()
        self.last_used = ""
        self.last_errors: dict[str, str] = {}
        self.name = " → ".join(c.name for _, c in providers)

    @property
    def model_label(self) -> str:
        return self.last_used or self.providers[0][0]

    def _available(self) -> list[tuple[str, OpenAICompatibleClient]]:
        now = time.time()
        with self._lock:
            ready = [(l, c) for l, c in self.providers if self._until.get(c.name, 0) <= now]
        return ready or list(self.providers)  # everything cooling down: try anyway rather than fail instantly

    def _penalise(self, client: OpenAICompatibleClient, err: Exception) -> None:
        msg = str(err).lower()
        long_wait = any(k in msg for k in ("401", "403", "rejected", "credits", "402", "daily", "quota",
                                           "account id missing", "no api key"))
        with self._lock:
            self._until[client.name] = time.time() + (self.cooldown_s * 20 if long_wait else self.cooldown_s)
            self.last_errors[client.name] = str(err)[:300]
        log.warning("Provider %s failed. Trying the next one", client.name)

    def generate(self, messages, *, temperature=0.1, max_tokens=900, json_schema=None) -> str:
        errors = []
        for label, client in self._available():
            try:
                with calls.call(label, getattr(client, "model", ""), "completion", client is not self.providers[0][1]):
                    out = client.generate(messages, temperature=temperature, max_tokens=max_tokens, json_schema=json_schema)
                self.last_used = label
                return out
            except LLMError as e:
                errors.append(f"{label}: {e}")
                self._penalise(client, e)
        raise LLMError("All AI providers are busy or unavailable right now. Please try again in a minute. ("
                       + " | ".join(errors)[:600] + ")")

    def stream(self, messages, *, temperature=0.1, max_tokens=900) -> Iterator[str]:
        errors = []
        for label, client in self._available():
            started = False
            try:
                with calls.call(label, getattr(client, "model", ""), "writer", client is not self.providers[0][1]):
                    for tok in client.stream(messages, temperature=temperature, max_tokens=max_tokens):
                        if not started:
                            calls.first_fragment()
                            started = True
                            self.last_used = label
                        yield tok
                return
            except LLMError as e:
                if started:  # can't silently switch models mid-answer
                    raise
                errors.append(f"{label}: {e}")
                self._penalise(client, e)
        raise LLMError("All AI providers are busy or unavailable right now. Please try again in a minute. ("
                       + " | ".join(errors)[:600] + ")")

    def health(self) -> tuple[bool, str]:
        parts, any_ok = [], False
        for label, client in self.providers:
            ok, msg = client.health()
            any_ok = any_ok or ok
            parts.append(f"{label}: {'ready' if ok else msg}")
        return any_ok, " · ".join(parts)


def build_llm(provider: str, model: str, base_url: str = "", api_key: str = "", timeout: int = 180) -> LLMClient:
    if provider == "openai_compatible":
        return OpenAICompatibleClient(model, base_url or "https://openrouter.ai/api/v1", api_key, timeout)
    if provider == "extractive":
        return ExtractiveClient()
    raise ValueError(f"Unknown LLM provider: {provider} (supported: openai_compatible, extractive)")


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
