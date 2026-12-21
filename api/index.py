"""Citense web API (FastAPI on Vercel).

The browser signs in with Supabase and sends its access token as ``Authorization: Bearer <token>``. Reads of
projects, papers, saved reports and conversations happen directly from the browser through Supabase (row-level
security); this API does the work that needs the models: ingesting papers, answering questions, running the
report / comparison / review agents, discovery and citation export. Long jobs stream progress as server-sent events.
"""
from __future__ import annotations

import json
import logging
import os
import queue
import sys
import threading
import time
from pathlib import Path
from typing import Annotated, Any, Callable, Iterator, Literal, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the `citense` package lives at the repo root

from fastapi import Depends, FastAPI, Header, Query, Request  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from citense.cloud.service import CloudCitense, CloudRuntime, ServiceError, seed_demo  # noqa: E402
from citense.observability.calls import collect  # noqa: E402
from citense.cloud.timing import RequestTiming, record_event, dispatch  # noqa: E402

logging.basicConfig(level=os.environ.get("CITENSE_LOG_LEVEL", "INFO"))
log = logging.getLogger("citense.api")

# the interactive API docs are off in production (no need to publish a map of the API); set CITENSE_ENABLE_DOCS=1
_docs = os.environ.get("CITENSE_ENABLE_DOCS", "").lower() in ("1", "true", "yes")
app = FastAPI(title="Citense API", version="2.1.0", docs_url="/docs" if _docs else None, redoc_url=None,
              openapi_url="/openapi.json" if _docs else None)

MAX_BODY_BYTES = 2_000_000  # the largest legitimate request (pasted text) is well under this

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Strict-Transport-Security": "max-age=63072000; includeSubDomains; preload",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
    "Cross-Origin-Resource-Policy": "same-site",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
}


@app.middleware("http")
async def _guard(request: Request, call_next):
    """Refuse oversized bodies before reading them, and send security headers with every response."""
    length = request.headers.get("content-length")
    if length and (not length.isdigit() or int(length) > MAX_BODY_BYTES):
        return JSONResponse({"detail": "Request too large."}, status_code=413, headers=SECURITY_HEADERS)
    response = await call_next(request)
    for k, v in SECURITY_HEADERS.items():
        response.headers.setdefault(k, v)
    if request.url.path.startswith("/v1/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response

_origins = [o.strip().rstrip("/") for o in os.environ.get("CITENSE_ALLOWED_ORIGINS", "").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins or ["*"],
    # preview deployments of the web app (citense-web-<hash>.vercel.app)
    allow_origin_regex=os.environ.get("CITENSE_ALLOWED_ORIGIN_REGEX") or None,
    allow_credentials=False,  # auth is a bearer token, never a cookie
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    max_age=86400,
    expose_headers=["X-Request-ID"],
)

app.add_middleware(RequestTiming)

_runtime: Optional[CloudRuntime] = None
_runtime_lock = threading.Lock()


def runtime() -> CloudRuntime:
    global _runtime
    if _runtime is None:
        with _runtime_lock:
            if _runtime is None:
                _runtime = CloudRuntime()
    return _runtime


def set_runtime(rt: Optional[CloudRuntime]) -> None:
    """Tests inject a runtime with fake services."""
    global _runtime
    _runtime = rt


@app.exception_handler(ServiceError)
def _service_error(_: Request, exc: ServiceError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=exc.status)


@app.exception_handler(Exception)
def _unexpected(request: Request, exc: Exception) -> JSONResponse:
    log.error("Unhandled error")
    headers = {**SECURITY_HEADERS, "Cache-Control": "no-store"}
    if request_id := getattr(request.state, "request_id", None):
        headers["X-Request-ID"] = request_id
    return JSONResponse({"detail": "Something went wrong on our side. Please try again."}, status_code=500, headers=headers)


def client_ip(request: Request) -> str:
    """The caller's address. Vercel sets x-real-ip / x-forwarded-for itself and overwrites client-sent values."""
    ip = request.headers.get("x-real-ip") or (request.headers.get("x-forwarded-for") or "").split(",")[0]
    return (ip or (request.client.host if request.client else "")).strip()[:64]


def session(request: Request, authorization: str = Header(default="")) -> CloudCitense:
    token = authorization[7:].strip() if authorization.lower().startswith("bearer ") else ""
    rt = runtime()
    user = rt.authenticate(token)
    return rt.session(token, user, client_ip(request))


# ---------------------------------------------------------------------------- streaming helpers
def _sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str, ensure_ascii=False)}\n\n"


def _stream(events: Iterator[str]) -> StreamingResponse:
    return StreamingResponse(events, media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})


def _job(work: Callable[[Callable[[str, Any], None]], Any], result_event: str = "result",
         heartbeat: float = 10.0) -> StreamingResponse:
    """Run ``work(emit)`` in a thread, streaming whatever it emits, then its result (or a readable error)."""
    q: queue.Queue[tuple[str, Any, float]] = queue.Queue()
    metrics = dispatch() if result_event == "done" else None
    submitted = time.perf_counter()

    def emit(event: str, data: Any) -> None:
        q.put((event, data, time.perf_counter()))

    def run() -> None:
        try:
            started = time.perf_counter()
            if metrics is not None:
                metrics["worker_queue_ms"] = round(1000 * (started - submitted), 2)
            with collect(metrics):
                emit(result_event, work(emit))
        except ServiceError as e:
            emit("error", {"message": str(e), "status": e.status})
        except Exception:
            log.error("Job failed")
            emit("error", {"message": "Something went wrong on our side. Please try again.", "status": 500})
        finally:
            if metrics is not None:
                metrics["worker_ms"] = round(1000 * (time.perf_counter() - started), 2)
            emit("__end__", None)

    threading.Thread(target=run, daemon=True).start()

    def events() -> Iterator[str]:
        yield ": stream open\n\n"
        while True:
            try:
                event, data, queued = q.get(timeout=heartbeat)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            if event == "__end__":
                return
            if metrics is not None:
                delay = 1000 * (time.perf_counter() - queued)
                metrics["queue_ms"] = max(metrics.get("queue_ms", 0), round(delay, 2))
            record_event(event, data)
            yield _sse(event, data)

    return _stream(events())


def _agent_hooks(emit: Callable[[str, Any], None]):
    def on_event(e: dict) -> None:
        if e.get("status") == "error":
            e = {**e, "detail": "This step failed. Please try again."}
        emit("agent", e)

    def progress(*args) -> None:  # agents call progress(message, fraction) or progress(fraction, message)
        a, b = (args + (None, None))[:2]
        msg, frac = (a, b) if isinstance(a, str) else (b, a)
        emit("progress", {"message": msg or "", "fraction": round(float(frac or 0.0), 3)})

    return on_event, progress


# ---------------------------------------------------------------------------- models
UUID_RE = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
Id = Annotated[str, Field(pattern=UUID_RE, max_length=36)]
class UploadIn(BaseModel):
    project_id: Id
    pdf_path: str = Field(..., max_length=400, pattern=r"^[0-9a-fA-F-]{36}/[A-Za-z0-9._-]+\.pdf$")
    filename: str = Field("", max_length=300)


class TextIn(BaseModel):
    project_id: Id
    text: str = Field(..., max_length=400_000)
    title: str = Field("", max_length=300)


class ArxivIn(BaseModel):
    project_id: Id
    text: str = Field(..., max_length=5000)


class ScholarIn(BaseModel):
    project_id: Id
    s2_id: str = Field(..., max_length=100, pattern=r"^[A-Za-z0-9:._/-]+$")


class AskIn(BaseModel):
    question: str = Field(..., max_length=2000)
    project_id: Optional[Id] = None
    paper_ids: Optional[list[Id]] = Field(None, max_length=50)
    conversation_id: Optional[Id] = None


class ReportIn(BaseModel):
    refresh: bool = False


class CompareIn(BaseModel):
    paper_ids: list[Id] = Field(..., min_length=2, max_length=6)
    refresh: bool = False


class ReviewIn(BaseModel):
    topic: str = Field(..., max_length=300)
    project_id: Optional[Id] = None
    paper_ids: Optional[list[Id]] = Field(None, max_length=50)
    sections: int = Field(4, ge=2, le=6)
    notes: bool = False


class CiteIn(BaseModel):
    paper_ids: list[Id] = Field(..., min_length=1, max_length=200)
    style: Literal["bibtex", "ris", "apa", "mla", "ieee"] = "bibtex"


# ---------------------------------------------------------------------------- routes
@app.get("/")
@app.get("/health")
def health(db: bool = False) -> dict:
    """What is connected. `?db=1` also runs a tiny database query: the scheduled keep-alive uses it so the free
    Supabase project, which pauses after a week without activity, stays awake."""
    try:
        rt = runtime()
        state = rt.health()
        info = {key: state[key] for key in ("ai", "embeddings", "fact_check")}
    except RuntimeError:
        return {"ok": False}
    out = {"ok": True, **info, "time": time.time()}
    if db:
        try:
            rt.base.select("projects", "id", [("is_public", "is", True)], limit=1)
            out["database"] = "ok"
        except Exception as e:  # logged for the owner; the public response only says it failed
            log.warning("Health database check failed")
            out["ok"] = False
            out["database"] = "error"
        _housekeeping(rt)
    return out


_last_housekeeping = 0.0


def _housekeeping(rt: CloudRuntime) -> None:
    """At most every six hours: drop expired rate-limit records and delete guest accounts unused for 30 days."""
    global _last_housekeeping
    if time.time() - _last_housekeeping < 6 * 3600:
        return
    _last_housekeeping = time.time()
    try:
        log.info("Housekeeping: %s", rt.purge_stale())
    except Exception:
        log.error("Housekeeping failed")


@app.get("/v1/me")
def me(svc: CloudCitense = Depends(session)) -> dict:
    return {"id": svc.user_id, "quotas": svc.rt.config.quotas, "ai": svc.rt.ai_connected}


@app.delete("/v1/me")
def delete_me(svc: CloudCitense = Depends(session)) -> dict:
    """Delete the signed-in account and everything in it: projects, papers, files, chats, reports."""
    svc.delete_account()
    return {"ok": True}


@app.post("/v1/papers/upload")
def upload(body: UploadIn, svc: CloudCitense = Depends(session)) -> StreamingResponse:
    return _job(lambda emit: {"paper": svc.ingest_upload(body.project_id, body.pdf_path, body.filename,
                                                         progress=lambda d: emit("progress", d))})


@app.post("/v1/papers/text")
def add_text(body: TextIn, svc: CloudCitense = Depends(session)) -> StreamingResponse:
    return _job(lambda emit: {"paper": svc.ingest_text(body.project_id, body.text, body.title,
                                                       progress=lambda d: emit("progress", d))})


@app.post("/v1/papers/arxiv")
def add_arxiv(body: ArxivIn, svc: CloudCitense = Depends(session)) -> StreamingResponse:
    return _job(lambda emit: {"rows": svc.import_arxiv(body.project_id, body.text,
                                                       progress=lambda d: emit("progress", d))})


@app.post("/v1/papers/scholar")
def add_scholar(body: ScholarIn, svc: CloudCitense = Depends(session)) -> StreamingResponse:
    return _job(lambda emit: svc.import_scholar(body.project_id, body.s2_id, progress=lambda d: emit("progress", d)))


@app.delete("/v1/papers/{paper_id}")
def delete_paper(paper_id: Id, svc: CloudCitense = Depends(session)) -> dict:
    svc.delete_paper(paper_id)
    return {"ok": True}


@app.post("/v1/ask")
def ask(body: AskIn, svc: CloudCitense = Depends(session)) -> StreamingResponse:
    def work(emit):
        from citense.cloud.service import _slim_answer

        sent = False

        def verified(answer):
            nonlocal sent
            if sent:
                return
            sent = True
            preview = _slim_answer(answer)
            preview["contexts"] = []
            emit("verified", preview)

        for ev in svc.ask_stream(body.question, on_verified=verified, project_id=body.project_id, paper_ids=body.paper_ids,
                                 conversation_id=body.conversation_id):
            emit(ev["event"], ev["data"])
        return None

    return _job(work, result_event="done")


@app.get("/v1/projects/{project_id}/overview")
def overview(project_id: Id, svc: CloudCitense = Depends(session)) -> dict:
    return svc.overview(project_id)


@app.get("/v1/papers/{paper_id}/report")
def get_report(paper_id: Id, svc: CloudCitense = Depends(session)) -> Optional[dict]:
    """The saved report, or null when none has been written yet."""
    row = svc.require_paper(paper_id)
    if row.get("is_public"):
        from citense.cloud.library import prepared
        if value := prepared({paper_id: row}, "report"):
            return value
    rep = svc.cached_report(paper_id)
    return rep.model_dump(mode="json") if rep is not None else None


def _step(svc, kind, ids, **options):
    from starlette.background import BackgroundTask
    from citense.cloud.work import poll

    try:
        value, task = poll(svc, kind, ids, **options)
    except ServiceError as exc:
        record_event("error", {})
        return _stream(iter([_sse("error", {"message": str(exc), "status": exc.status})]))
    response = _stream(iter([_sse("result", value)]))
    if task:
        response.background = BackgroundTask(task)
    return response


@app.post("/v1/papers/{paper_id}/report")
def make_report(paper_id: Id, body: ReportIn, steps: bool = False, svc: CloudCitense = Depends(session)) -> StreamingResponse:
    if steps or svc.rt.ai_connected:
        return _step(svc, "report", [paper_id], refresh=body.refresh)

    def work(emit):
        on_event, progress = _agent_hooks(emit)
        return svc.paper_report(paper_id, refresh=body.refresh, on_event=on_event,
                                progress=progress).model_dump(mode="json")

    return _job(work)


@app.post("/v1/compare")
def compare(body: CompareIn, steps: bool = False, svc: CloudCitense = Depends(session)) -> StreamingResponse:
    if steps or svc.rt.ai_connected:
        return _step(svc, "compare", body.paper_ids, refresh=body.refresh)

    def work(emit):
        on_event, progress = _agent_hooks(emit)
        return svc.compare(body.paper_ids, refresh=body.refresh, on_event=on_event,
                           progress=progress).model_dump(mode="json")

    return _job(work)


@app.post("/v1/review")
def review(body: ReviewIn, steps: bool = False, svc: CloudCitense = Depends(session)) -> StreamingResponse:
    if steps or svc.rt.ai_connected:
        return _step(svc, "review", body.paper_ids, topic=body.topic, project=body.project_id,
                     count=body.sections, notes=body.notes)

    def work(emit):
        on_event, progress = _agent_hooks(emit)
        return svc.literature_review(body.topic, project_id=body.project_id, paper_ids=body.paper_ids,
                                     max_sections=body.sections, notes=body.notes, on_event=on_event, progress=progress)

    return _job(work)


@app.get("/v1/papers/{paper_id}/discover")
def discover(paper_id: Id, kind: Literal["related", "citations", "references"] = "related", limit: int = 12,
             svc: CloudCitense = Depends(session)) -> dict:
    return {"papers": svc.discover(paper_id, kind, max(1, min(limit, 30)))}


@app.get("/v1/search")
def search(q: Annotated[str, Query(min_length=1, max_length=300)],
           year: Annotated[Optional[str], Query(max_length=9, pattern=r"^[0-9-]*$")] = None,
           open_access: bool = False, limit: int = 12,
           svc: CloudCitense = Depends(session)) -> dict:
    return {"papers": svc.search_scholar(q, max(1, min(limit, 25)), year, open_access)}


@app.post("/v1/cite")
def cite(body: CiteIn, svc: CloudCitense = Depends(session)) -> PlainTextResponse:
    ext = {"bibtex": "bib", "ris": "ris"}.get(body.style, "txt")
    return PlainTextResponse(svc.cite(body.paper_ids, body.style),
                             headers={"Content-Disposition": f'attachment; filename="citense-references.{ext}"'})


@app.post("/v1/demo/seed")
def demo_seed(svc: CloudCitense = Depends(session)) -> dict:
    """Builds the public demo library the first time anyone signs in (idempotent; needs the service key)."""
    svc.rt.ip_quota(svc.ip_hash, "seed")
    return seed_demo(svc.rt)
