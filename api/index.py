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
from typing import Any, Callable, Iterator, Literal, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the `citense` package lives at the repo root

from fastapi import Depends, FastAPI, Header, Request  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from citense.cloud.service import CloudCitense, CloudRuntime, ServiceError, seed_demo  # noqa: E402

logging.basicConfig(level=os.environ.get("CITENSE_LOG_LEVEL", "INFO"))
log = logging.getLogger("citense.api")

app = FastAPI(title="Citense API", version="2.0.0", docs_url="/docs", redoc_url=None)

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
)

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
def _unexpected(_: Request, exc: Exception) -> JSONResponse:
    log.exception("Unhandled error")
    return JSONResponse({"detail": "Something went wrong on our side. Please try again."}, status_code=500)


def session(authorization: str = Header(default="")) -> CloudCitense:
    token = authorization[7:].strip() if authorization.lower().startswith("bearer ") else ""
    rt = runtime()
    user = rt.authenticate(token)
    return rt.session(token, user)


# ---------------------------------------------------------------------------- streaming helpers
def _sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str, ensure_ascii=False)}\n\n"


def _stream(events: Iterator[str]) -> StreamingResponse:
    return StreamingResponse(events, media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})


def _job(work: Callable[[Callable[[str, Any], None]], Any], result_event: str = "result",
         heartbeat: float = 10.0) -> StreamingResponse:
    """Run ``work(emit)`` in a thread, streaming whatever it emits, then its result (or a readable error)."""
    q: "queue.Queue[tuple[str, Any]]" = queue.Queue()

    def emit(event: str, data: Any) -> None:
        q.put((event, data))

    def run() -> None:
        try:
            q.put((result_event, work(emit)))
        except ServiceError as e:
            q.put(("error", {"message": str(e), "status": e.status}))
        except Exception:
            log.exception("Job failed")
            q.put(("error", {"message": "Something went wrong on our side. Please try again.", "status": 500}))
        finally:
            q.put(("__end__", None))

    threading.Thread(target=run, daemon=True).start()

    def events() -> Iterator[str]:
        yield ": stream open\n\n"
        while True:
            try:
                event, data = q.get(timeout=heartbeat)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            if event == "__end__":
                return
            yield _sse(event, data)

    return _stream(events())


def _agent_hooks(emit: Callable[[str, Any], None]):
    def on_event(e: dict) -> None:
        emit("agent", e)

    def progress(*args) -> None:  # agents call progress(message, fraction) or progress(fraction, message)
        a, b = (args + (None, None))[:2]
        msg, frac = (a, b) if isinstance(a, str) else (b, a)
        emit("progress", {"message": msg or "", "fraction": round(float(frac or 0.0), 3)})

    return on_event, progress


# ---------------------------------------------------------------------------- models
class UploadIn(BaseModel):
    project_id: str
    pdf_path: str = Field(..., max_length=400)
    filename: str = Field("", max_length=300)


class TextIn(BaseModel):
    project_id: str
    text: str = Field(..., max_length=400_000)
    title: str = Field("", max_length=300)


class ArxivIn(BaseModel):
    project_id: str
    text: str = Field(..., max_length=5000)


class ScholarIn(BaseModel):
    project_id: str
    s2_id: str = Field(..., max_length=100)


class AskIn(BaseModel):
    question: str = Field(..., max_length=2000)
    project_id: Optional[str] = None
    paper_ids: Optional[list[str]] = Field(None, max_length=50)
    conversation_id: Optional[str] = None


class ReportIn(BaseModel):
    refresh: bool = False


class CompareIn(BaseModel):
    paper_ids: list[str] = Field(..., min_length=2, max_length=6)
    refresh: bool = False


class ReviewIn(BaseModel):
    topic: str = Field(..., max_length=300)
    project_id: Optional[str] = None
    paper_ids: Optional[list[str]] = Field(None, max_length=50)
    sections: int = Field(4, ge=2, le=6)


class CiteIn(BaseModel):
    paper_ids: list[str] = Field(..., min_length=1, max_length=200)
    style: Literal["bibtex", "ris", "apa", "mla", "ieee"] = "bibtex"


# ---------------------------------------------------------------------------- routes
@app.get("/")
@app.get("/health")
def health(db: bool = False) -> dict:
    """What is connected. `?db=1` also runs a tiny database query: the scheduled keep-alive uses it so the free
    Supabase project, which pauses after a week without activity, stays awake."""
    try:
        rt = runtime()
        info = rt.health()
    except RuntimeError as e:
        return {"ok": False, "problem": str(e)}
    out = {"ok": True, **info, "time": time.time()}
    if db:
        try:
            rt.base.select("projects", "id", [("is_public", "is", True)], limit=1)
            out["database"] = "ok"
        except Exception as e:  # report, don't fail the health check (messages never contain keys)
            out["database"] = f"error: {getattr(e, 'status', '')} {str(e)[:200]}".strip()
    return out


@app.get("/v1/me")
def me(svc: CloudCitense = Depends(session)) -> dict:
    return {"id": svc.user_id, "quotas": svc.rt.config.quotas, "ai": svc.rt.ai_connected}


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
def delete_paper(paper_id: str, svc: CloudCitense = Depends(session)) -> dict:
    svc.delete_paper(paper_id)
    return {"ok": True}


@app.post("/v1/ask")
def ask(body: AskIn, svc: CloudCitense = Depends(session)) -> StreamingResponse:
    def work(emit):
        for ev in svc.ask_stream(body.question, project_id=body.project_id, paper_ids=body.paper_ids,
                                 conversation_id=body.conversation_id):
            emit(ev["event"], ev["data"])
        return None

    return _job(work, result_event="done")


@app.get("/v1/papers/{paper_id}/report")
def get_report(paper_id: str, svc: CloudCitense = Depends(session)) -> Optional[dict]:
    """The saved report, or null when none has been written yet."""
    svc.require_paper(paper_id)
    rep = svc.cached_report(paper_id)
    return rep.model_dump(mode="json") if rep is not None else None


@app.post("/v1/papers/{paper_id}/report")
def make_report(paper_id: str, body: ReportIn, svc: CloudCitense = Depends(session)) -> StreamingResponse:
    def work(emit):
        on_event, progress = _agent_hooks(emit)
        return svc.paper_report(paper_id, refresh=body.refresh, on_event=on_event,
                                progress=progress).model_dump(mode="json")

    return _job(work)


@app.post("/v1/compare")
def compare(body: CompareIn, svc: CloudCitense = Depends(session)) -> StreamingResponse:
    def work(emit):
        on_event, progress = _agent_hooks(emit)
        return svc.compare(body.paper_ids, refresh=body.refresh, on_event=on_event,
                           progress=progress).model_dump(mode="json")

    return _job(work)


@app.post("/v1/review")
def review(body: ReviewIn, svc: CloudCitense = Depends(session)) -> StreamingResponse:
    def work(emit):
        on_event, progress = _agent_hooks(emit)
        return svc.literature_review(body.topic, project_id=body.project_id, paper_ids=body.paper_ids,
                                     max_sections=body.sections, on_event=on_event, progress=progress)

    return _job(work)


@app.get("/v1/papers/{paper_id}/discover")
def discover(paper_id: str, kind: Literal["related", "citations", "references"] = "related", limit: int = 12,
             svc: CloudCitense = Depends(session)) -> dict:
    return {"papers": svc.discover(paper_id, kind, max(1, min(limit, 30)))}


@app.get("/v1/search")
def search(q: str, year: Optional[str] = None, open_access: bool = False, limit: int = 12,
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
    return seed_demo(svc.rt)
