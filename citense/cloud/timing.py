"""One allowlisted record per HTTP request, including streamed response duration."""
import itertools
import json
import logging
import math
from contextvars import ContextVar
from time import perf_counter
from uuid import uuid4

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

log = logging.getLogger("citense.api")
current: ContextVar[dict | None] = ContextVar("request_metrics", default=None)
_requests = itertools.count()
_started = ContextVar('started', default=None)
STAGES = frozenset(("route", "query_transform", "condense", "retrieve_dense", "retrieve_bm25",
                    "retrieve_fusion", "retrieve_rerank", "generate", "verify", "judge", "rewrite", "hyde",
                    "retrieve_metadata", "retrieve_embed", "retrieve_search", "generate_first", "save",
                    "prepared", "author_lookup", "setup", "initial_retrieval", "extra_retrieval",
                    *(f"retrieve_search_{i}" for i in range(1, 6))))


def dispatch():
    record = current.get()
    if record is not None:
        record["dispatch_ms"] = round(1000 * (perf_counter() - _started.get()), 2)
    return record


def record_event(event: str, data: object) -> None:
    record = current.get()
    if record is not None and event in ("verified", "token") and _started.get() is not None:
        record.setdefault("first_verified_ms", round(1000 * (perf_counter() - _started.get()), 2))
    if record is not None and event == "token" and _started.get() is not None:
        record.setdefault("checked_ms", round(1000 * (perf_counter() - _started.get()), 2))
    if record is None or not isinstance(data, dict):
        return
    if event == "error":
        record["stream_error"] = True
    if event == "answer" and isinstance(data.get("latency_ms"), dict):
        record["stages_ms"] = {key: round(value, 2) for key, value in data["latency_ms"].items()
                               if key in STAGES and isinstance(value, (int, float)) and math.isfinite(value)}


class RequestTiming:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        start = perf_counter()
        clock = _started.set(start)
        record = {"first_request": next(_requests) == 0, "request": uuid4().hex, "status": 500}
        scope.setdefault("state", {})["request_id"] = record["request"]
        token = current.set(record)

        def elapsed():
            return round(1000 * (perf_counter() - start), 2)

        async def forward(message: Message):
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["X-Request-ID"] = record["request"]
                record.update(status=message["status"], headers_ms=elapsed())
            before = perf_counter()
            await send(message)
            if "dispatch_ms" in record:
                duration = 1000 * (perf_counter() - before)
                record["send_ms"] = round(record.get("send_ms", 0) + duration, 2)
            if message["type"] == "http.response.body" and not message.get("more_body"):
                record["response_ms"] = elapsed()

        try:
            await self.app(scope, receive, forward)
        finally:
            current.reset(token)
            _started.reset(clock)
            # Use the registered template only. Never serialize the URL or route parameters.
            record.update(route=getattr(scope.get("route"), "path", "unmatched"), total_ms=elapsed())
            if "response_ms" not in record:
                record["incomplete"] = True
            log.info("%s", json.dumps(record, separators=(",", ":")))
