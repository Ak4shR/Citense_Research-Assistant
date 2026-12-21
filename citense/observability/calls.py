"""Request-local Ask diagnostics. Never capture a prompt, URL, header or response text."""
from contextlib import contextmanager
from contextvars import ContextVar
from time import perf_counter

_role = ContextVar("ask_role", default="completion")
_record = ContextVar("ask_record", default=None)
_call = ContextVar("provider_attempt", default=None)
_MODELS = {"@cf/meta/llama-3.3-70b-instruct-fp8-fast", "@cf/meta/llama-4-scout-17b-16e-instruct",
           "openai/gpt-oss-120b", "openai/gpt-oss-20b", "@cf/baai/bge-base-en-v1.5", "@cf/baai/bge-reranker-base"}


def current_role():
    return _role.get()


@contextmanager
def role(name):
    token = _role.set(name)
    try:
        yield
    finally:
        _role.reset(token)


@contextmanager
def collect(record):
    token = _record.set(record)
    try:
        yield
    finally:
        _record.reset(token)


@contextmanager
def call(provider, model, role, fallback=False):
    record = _record.get()
    if record is None:
        yield
        return
    if role == "completion":
        role = _role.get()
    data = dict(provider=provider if provider in ("Cloudflare Workers AI", "Groq") else "other",
                model=model if model in _MODELS else "other", role=role,
                fallback=fallback, retries=0, wait_ms=0, errors=[])
    started = perf_counter()
    token = _call.set((data, started))
    try:
        yield
        data["ok"] = True
    finally:
        _call.reset(token)
        seconds = perf_counter() - started
        data.setdefault("ok", False)
        data["elapsed_ms"] = round(seconds * 1000, 2)
        if seconds and "tokens" in data:
            data["tokens_s"] = round(data["tokens"] / seconds, 2)
        record.setdefault("calls", []).append(data)


def first_fragment():
    active = _call.get()
    if active and "ttft_ms" not in active[0]:
        active[0]["ttft_ms"] = round((perf_counter() - active[1]) * 1000, 2)


def usage(response):
    active = _call.get()
    info = response.get("usage") if isinstance(response, dict) else None
    if info is None and isinstance(response, dict) and isinstance(response.get("x_groq"), dict):
        info = response["x_groq"].get("usage")
    count = info.get("completion_tokens") if isinstance(info, dict) else None
    if active and type(count) is int and 0 <= count < 1000000:
        active[0]["tokens"] = count


def failure(status):
    active = _call.get()
    if active:
        active[0]["errors"].append(status if type(status) is int else 0)


def backoff(sleep, delay, *, database=False):
    start = perf_counter()
    sleep(delay)
    record = _record.get()
    active = _call.get()
    if record is not None and (database or active):
        data = record if database else active[0]
        prefix = "db_" if database else ""
        data[prefix + "retries"] = data.get(prefix + "retries", 0) + 1
        key = prefix + "wait_ms"
        data[key] = round(data.get(key, 0) + 1000 * (perf_counter() - start), 2)


@contextmanager
def database():
    record = _record.get()
    start = perf_counter()
    try:
        yield
    finally:
        if record is not None:
            elapsed = 1000 * (perf_counter() - start)
            record["db_ms"] = round(record.get("db_ms", 0) + elapsed, 2)
            record["db_calls"] = record.get("db_calls", 0) + 1
