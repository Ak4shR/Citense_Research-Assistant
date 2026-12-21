"""The cloud back end of Citense: one shared :class:`CloudRuntime` per process (model clients, settings) and a
lightweight :class:`CloudCitense` per request, bound to the signed-in person's Supabase token.

Everything the person can read or change is decided by Postgres row-level security, because every query runs with
their token. The service-role client (optional) is used only for the shared demo library and its cached results.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Iterator, Optional

from ..agents.paper_intel import PaperComparisonAgents, PaperReportAgents
from ..agents.review import LiteratureReviewAgents, ResearchNotes
from ..config import Settings, llm_config_problem, llm_providers, load_settings
from ..extraction.extractor import extract_paper
from ..ingest import arxiv_client
from ..ingest.chunker import chunk_pages
from ..ingest.loaders import LoaderError, ParsedDocument, load_pdf, load_text
from ..llm.clients import ExtractiveClient, LLMClient, OpenAICompatibleClient, RouterClient
from ..observability.tracing import Tracer
from ..rag.guardrails import GuardrailError, validate_question
from ..rag.pipeline import AskStage
from ..rag.verification import LexicalNLI
from ..schemas import Document, GroundedAnswer, PaperComparison, PaperExtraction, PaperReport
from .cite import format_references
from .discovery import DiscoveryError, ScholarPaper, SemanticScholar, download_open_pdf, paper_ref
from .routing import classify, overlaps_sources, reply
from .limitations import direct_answer
from .judge import JudgedNLI, JudgedPipeline
from .models import CloudflareModels, ModelError
from .retriever import SupabaseRetriever
from .store import CloudStore, PAPER_COLUMNS, paper_to_document
from .supabase import Supabase, SupabaseError, vector_literal

log = logging.getLogger(__name__)

RESULTS_VERSION = "cloud-5"  # bump when report/comparison logic changes: saved copies are rebuilt once
BUCKET = "papers"
MAX_PAGES = 120
MAX_CHUNKS = 900
EventSink = Optional[Callable[[dict], None]]



# What a short, subject-less question is really asking for, in the words papers use for it.
QUESTION_HINTS: list[tuple[tuple[str, ...], str]] = [
    (("limitation", "weakness", "drawback", "shortcoming", "future work", "downside"),
     "limitation future work leave drawback however fails conclusion"),
    (("contribution", "novel", "new about", "propose", "main idea"),
     "we propose we introduce we present contribution novel"),
    (("evaluat", "experiment", "tested", "benchmark", "baseline"),
     "experiments evaluation dataset baseline metric setup"),
    (("result", "perform", "accuracy", "finding", "how well", "outperform"),
     "results outperforms improves accuracy achieves table"),
    (("dataset", "data used", "training data", "corpus"), "dataset data training corpus benchmark"),
    (("method", "approach", "architecture", "how does it work", "how it works", "model work"),
     "method approach architecture model framework"),
    (("problem", "motivation", "why"), "problem challenge motivation introduction"),
]


def question_hint(question: str) -> str:
    q = question.lower()
    if len(q.split()) > 12:  # a detailed question already says what it is looking for
        return ""
    return " ".join(words for keys, words in QUESTION_HINTS if any(k in q for k in keys))[:200]


class ServiceError(RuntimeError):
    """An error that is safe to show to the person, with an HTTP status."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


@dataclass
class CloudConfig:
    supabase_url: str = ""
    supabase_key: str = ""  # publishable (anon) key
    service_key: str = ""  # optional service-role key: demo library + shared results
    cf_account_id: str = ""
    cf_api_token: str = ""
    s2_api_key: str = ""
    allowed_origins: list[str] = field(default_factory=list)
    llm_judge: bool = True
    quotas: dict[str, int] = field(default_factory=lambda: {"ask": 60, "job": 12, "ingest": 40})
    # per network address and hour, across every account on it (stops one machine minting guest accounts)
    ip_quotas: dict[str, int] = field(default_factory=lambda: {"ask": 150, "job": 25, "ingest": 80, "seed": 20,
                                                               "account": 10})

    @classmethod
    def from_env(cls) -> "CloudConfig":
        env = os.environ.get
        origins = [o.strip().rstrip("/") for o in (env("CITENSE_ALLOWED_ORIGINS") or "").split(",") if o.strip()]
        quotas = {"ask": int(env("CITENSE_QUOTA_ASK", "60")), "job": int(env("CITENSE_QUOTA_JOB", "12")),
                  "ingest": int(env("CITENSE_QUOTA_INGEST", "40"))}
        ip_quotas = {k: int(env(f"CITENSE_IP_QUOTA_{k.upper()}", str(v)))
                     for k, v in {"ask": 150, "job": 25, "ingest": 80, "seed": 20, "account": 10}.items()}
        return cls(
            supabase_url=env("SUPABASE_URL") or env("NEXT_PUBLIC_SUPABASE_URL") or "",
            supabase_key=env("SUPABASE_PUBLISHABLE_KEY") or env("SUPABASE_ANON_KEY")
            or env("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY") or env("NEXT_PUBLIC_SUPABASE_ANON_KEY") or "",
            service_key=env("SUPABASE_SERVICE_KEY") or env("SUPABASE_SERVICE_ROLE_KEY") or env("SUPABASE_SECRET_KEY")
            or "",
            cf_account_id=env("CLOUDFLARE_ACCOUNT_ID") or "", cf_api_token=env("CLOUDFLARE_API_TOKEN") or "",
            s2_api_key=env("SEMANTIC_SCHOLAR_API_KEY") or "", allowed_origins=origins,
            llm_judge=(env("CITENSE_LLM_JUDGE") or "1").lower() not in ("0", "false", "no"), quotas=quotas,
            ip_quotas=ip_quotas)


def _slim_answer(ans: GroundedAnswer) -> dict:
    """What the browser needs: the answer, its citations and checks, and the cited passages (for highlighting)."""
    cited = {c.chunk_id for c in ans.citations}
    data = ans.model_dump(mode="json", exclude={"contexts", "raw_answer"})
    # Retain the count and explanation, never the rejected draft or its numbers.
    data["sentences"] = [item for item in data["sentences"] if not item["removed"]]
    data["warnings"] = [w for w in data["warnings"] if not w.startswith(("Number(s) not found", "Removed citation(s)"))]
    data["contexts"] = [{"chunk_id": rc.chunk.chunk_id, "doc_id": rc.chunk.doc_id, "title": rc.title,
                         "page": rc.chunk.page, "section": rc.chunk.section, "text": rc.chunk.text[:1500],
                         "score": round(rc.rerank_score if rc.rerank_score is not None else rc.score, 4),
                         "cited": rc.chunk.chunk_id in cited} for rc in ans.contexts]
    return data


class CloudRuntime:
    """Process-wide state: settings, the LLM router, hosted embedding/reranking models, Semantic Scholar."""

    def __init__(self, config: Optional[CloudConfig] = None, settings: Optional[Settings] = None,
                 llm: Optional[LLMClient] = None, models: Optional[CloudflareModels] = None,
                 scholar: Optional[SemanticScholar] = None, http=None, base: Optional[Supabase] = None,
                 admin: Optional[Supabase] = None):
        self.config = config or CloudConfig.from_env()
        if not self.config.supabase_url or not self.config.supabase_key:
            raise RuntimeError("SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY must be set for the API.")
        self.settings = settings or load_settings(workspace=os.path.join(tempfile.gettempdir(), "citense"),
                                                  enable_tracing=False, request_timeout=60)
        self.tracer = Tracer(self.settings.trace_dir, enabled=False)
        self.llm_problem = ""
        self.llm = llm or self._build_llm()
        if models is not None:
            self.models: Optional[CloudflareModels] = models
        elif self.config.cf_account_id and self.config.cf_api_token:
            self.models = CloudflareModels(self.config.cf_account_id, self.config.cf_api_token)
        else:
            self.models = None
        self.scholar = scholar or SemanticScholar(self.config.s2_api_key)
        self.key_problem = ""
        if self.config.service_key.startswith("sb_publishable_"):  # a common mix-up: it can't write the demo
            self.key_problem = ("SUPABASE_SECRET_KEY holds a publishable key (sb_publishable_...). Use the secret "
                                "key (sb_secret_...) from Supabase Settings > API Keys > Secret keys.")
            self.config.service_key = ""
        self.base = base or Supabase(self.config.supabase_url, self.config.supabase_key, session=http)
        if admin is not None:
            self.admin: Optional[Supabase] = admin
        else:
            self.admin = (Supabase(self.config.supabase_url, self.config.service_key, session=http)
                          if self.config.service_key else None)
        self._users: dict[str, tuple[float, dict]] = {}
        self._lock = threading.Lock()
        self._flights: dict[Any, threading.Lock] = {}

    def _build_llm(self) -> LLMClient:
        s = self.settings
        self.llm_problem = llm_config_problem(s)
        providers = llm_providers(s)
        # The cloud service handles private content. Keep Groq off until an operator has
        # confirmed zero data retention in the provider's organization settings.
        zdr = os.environ.get("CITENSE_GROQ_ZDR") == "1"
        providers = [p for p in providers if (p[0] == "Groq" and zdr) or
                     (p[0] == "Cloudflare Workers AI" and
                      re.fullmatch(r"https://api[.]cloudflare[.]com/client/v4/accounts/[a-zA-Z0-9_-]+/ai/v1/?", p[2]))]
        if self.llm_problem or not providers:
            return ExtractiveClient()
        return RouterClient([(label, OpenAICompatibleClient(model, url, key, s.request_timeout,
                                                            max_retries=1 if len(providers) > 1 else 3))
                             for label, model, url, key in providers])

    @property
    def ai_connected(self) -> bool:
        return not self.llm.is_extractive

    @property
    def generator(self) -> str:
        return f"{RESULTS_VERSION}|{self.llm.name}|{'ai' if self.ai_connected else 'quotes'}"

    @property
    def result_kind(self) -> str:
        """What makes a saved result reusable: the results format and whether a model wrote it (or quotes did).
        Which provider answered doesn't matter, so changing the fail-over chain keeps everyone's saved work."""
        return f"{RESULTS_VERSION}|{'ai' if self.ai_connected else 'quotes'}"

    def same_kind(self, generator: str) -> bool:
        parts = generator.split("|")
        return len(parts) >= 2 and f"{parts[0]}|{parts[-1]}" == self.result_kind

    def flight(self, key: Any) -> threading.Lock:
        """One lock per key, so identical expensive jobs in this process run once."""
        with self._lock:
            if len(self._flights) > 5000:
                self._flights.clear()
            return self._flights.setdefault(key, threading.Lock())

    # ------------------------------------------------------------------ auth
    def authenticate(self, token: str) -> dict:
        """Validate a Supabase access token (cached briefly) and return the user."""
        if not token or len(token) > 8192:
            raise ServiceError("Please sign in.", 401)
        digest = hashlib.sha256(token.encode()).hexdigest()
        now = time.time()
        with self._lock:
            hit = self._users.get(digest)
            if hit and now - hit[0] < 60:
                return hit[1]
        try:
            user = self.base.with_token(token).get_user()
        except SupabaseError as e:
            if e.status in (401, 403):
                raise ServiceError("Your session has expired - please sign in again.", 401) from e
            raise ServiceError("Authentication is temporarily unavailable.", 503) from e
        if not user.get("id"):
            raise ServiceError("Please sign in.", 401)
        with self._lock:
            if len(self._users) > 10000:
                self._users.clear()
            self._users[digest] = (now, user)
        return user

    def session(self, token: str, user: dict, client_ip: str = "") -> "CloudCitense":
        svc = CloudCitense(self, self.base.with_token(token), str(user["id"]))
        svc.ip_hash = self.hash_ip(client_ip)
        svc.is_guest = bool(user.get("is_anonymous"))
        return svc

    def hash_ip(self, ip: str) -> str:
        """Keyed SHA-256 of a network address: limits can be counted per address without ever storing one."""
        if not ip:
            return ""
        key = (self.config.service_key or self.config.supabase_key or "citense").encode()
        return hmac.new(key, ip.strip().encode(), hashlib.sha256).hexdigest()

    def ip_quota(self, ip_hash: str, kind: str) -> None:
        """Per-address hourly limit (needs the service key; refuses rather than allows if the check fails)."""
        limit = self.config.ip_quotas.get(kind, 0)
        if limit <= 0 or not ip_hash or self.admin is None:
            return
        try:
            ok = self.admin.rpc("consume_ip_quota", {"p_ip_hash": ip_hash, "p_kind": kind, "p_limit": limit,
                                                     "p_window_seconds": 3600})
        except SupabaseError as e:
            log.warning("IP limit check failed")
            raise ServiceError("Citense is busy right now. Please try again in a minute.", 503) from e
        if not isinstance(ok, bool):
            raise ServiceError("Usage checks are temporarily unavailable. Please try again later.", 503)
        if ok is False:
            raise ServiceError("Too many requests from your network this hour. Please try again later.", 429)

    def purge_stale(self, days: int = 30, limit: int = 50) -> dict:
        """Drop expired rate-limit records and delete guest accounts unused for `days` (files first)."""
        if self.admin is None:
            return {"skipped": "no service key"}
        removed = 0
        for uid in self.admin.rpc("stale_guest_accounts", {"p_days": days, "p_limit": limit}) or []:
            uid = str(uid)
            try:
                files = self.admin.list_objects(BUCKET, uid)
                if files:
                    self.admin.remove(BUCKET, files)
                self.admin.admin_delete_user(uid)
                removed += 1
            except SupabaseError as e:
                log.warning("Could not remove stale guest")
        return {"guests_removed": removed}

    def health(self) -> dict:
        return {"ai": self.ai_connected, "llm": self.llm.name, "embeddings": bool(self.models and self.models.available),
                "fact_check": "llm-judge" if (self.config.llm_judge and self.ai_connected) else "lexical",
                "demo_admin": self.admin is not None, "version": RESULTS_VERSION,
                "problem": self.key_problem or "" if self.ai_connected and self.models else
                ("Add CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN to the API's environment variables: until then "
                 "answers quote the papers and search uses keywords only.")}


class CloudCitense:
    """One person's view of Citense for one request."""

    def __init__(self, rt: CloudRuntime, db: Supabase, user_id: Optional[str], admin_mode: bool = False):
        self.rt = rt
        self.sb = db
        self.user_id = user_id
        self.admin_mode = admin_mode  # demo seeding with the service role
        self.ip_hash = ""
        self.is_guest = False
        self.store = CloudStore(db, rt.admin)
        self.retriever = SupabaseRetriever(db, rt.models, self.store.documents_for)
        if rt.config.llm_judge and rt.ai_connected:
            nli = JudgedNLI(rt.llm)
        else:
            nli = LexicalNLI()
        self.pipeline = JudgedPipeline(self.retriever, rt.llm, rt.settings, rt.tracer, nli=nli)
        self._corpus: list[str] = []
        self.embedder = type("CloudEmbedder", (), {"name": rt.models.name if rt.models else "none"})()

    # ---- the interface the agents use -------------------------------------------------------------
    @property
    def db(self) -> CloudStore:
        return self.store

    def documents(self) -> list[Document]:
        return list(self.store.documents_for(self._corpus).values()) if self._corpus else []

    def extract(self, doc_id: str, use_llm: bool = True) -> PaperExtraction:
        doc = self.store.get_document(doc_id)
        if doc is None:
            raise KeyError(doc_id)
        ex = extract_paper(self.rt.llm if use_llm and self.rt.ai_connected else None, doc_id, doc.title,
                           self.store.list_chunks(doc_id), self.store.get_full_text(doc_id), doc.year)
        self.store.save_extraction(ex)
        return ex

    # ---- helpers ------------------------------------------------------------------------------------
    def quota(self, kind: str) -> None:
        if self.admin_mode:
            return
        self.rt.ip_quota(self.ip_hash, kind)
        limit = self.rt.config.quotas.get(kind, 0)
        if limit <= 0:
            return
        try:
            ok = self.sb.rpc("consume_quota", {"p_kind": kind, "p_limit": limit, "p_window_seconds": 3600})
        except SupabaseError as e:  # never let work through unmetered
            log.warning("Quota check failed")
            raise ServiceError("Citense is busy right now. Please try again in a minute.", 503) from e
        if not isinstance(ok, bool):
            raise ServiceError("Usage checks are temporarily unavailable. Please try again later.", 503)
        if ok is False:
            what = {"ask": "questions", "job": "reports, comparisons and reviews", "ingest": "paper imports"}[kind]
            raise ServiceError(f"You've reached the hourly limit for {what} ({limit}/hour). Please try again later.",
                               429)

    def require_paper(self, paper_id: str) -> dict:
        try:
            uuid.UUID(str(paper_id))
        except ValueError:
            raise ServiceError("Unknown paper.", 404)
        row = self.store.paper(str(paper_id))
        if row is None:
            raise ServiceError("Unknown paper.", 404)
        return row

    def require_papers(self, paper_ids: list[str], ready: bool = True) -> dict[str, dict]:
        ids = list(dict.fromkeys(str(p) for p in paper_ids or []))
        for p in ids:
            try:
                uuid.UUID(p)
            except ValueError:
                raise ServiceError("Unknown paper.", 404)
        rows = self.store.papers(ids)
        missing = [p for p in ids if p not in rows]
        if missing:
            raise ServiceError("Some selected papers no longer exist.", 404)
        if ready:
            not_ready = [rows[p]["title"] for p in ids if rows[p].get("status") != "ready"]
            if not_ready:
                raise ServiceError(f"Still processing: {', '.join(not_ready[:3])}", 409)
        return rows

    def project_paper_ids(self, project_id: str) -> list[str]:
        rows = self.sb.select("papers", "id", [("project_id", "eq", project_id), ("status", "eq", "ready")],
                              order="created_at.desc", limit=500)
        return [str(r["id"]) for r in rows]

    def require_project(self, project_id: str, writable: bool = True, *, with_papers: bool = False) -> dict:
        try:
            uuid.UUID(str(project_id))
        except ValueError:
            raise ServiceError("Unknown project.", 404)
        columns = "id,owner,name,is_public"
        if with_papers:
            # PostgREST embeds through papers.project_id with the caller's RLS on both tables.
            columns += ",papers(id,title,year,status,created_at)"
        row = self.sb.select_one("projects", columns, [("id", "eq", project_id)])
        if row is None:
            raise ServiceError("Unknown project.", 404)
        if writable and not self.admin_mode and str(row.get("owner")) != self.user_id:
            raise ServiceError("The demo library is read-only - add papers to one of your own projects.", 403)
        return row

    # ==================================================================== ingestion
    def _db_for_write(self) -> Supabase:
        return self.rt.admin if self.admin_mode and self.rt.admin is not None else self.sb

    def _owner(self) -> Optional[str]:
        return None if self.admin_mode else self.user_id

    def _insert_paper(self, project_id: str, meta: dict) -> dict:
        row = {"project_id": project_id, "status": "processing", **meta}
        if self.admin_mode:
            row.update(owner=None, is_public=True)
        try:
            return self._db_for_write().insert("papers", row)[0]
        except SupabaseError as e:
            if e.code == "23505":
                raise ServiceError("This paper is already in the project.", 409) from e
            raise

    def _index(self, paper: dict, parsed: ParsedDocument, progress: EventSink = None) -> dict:
        """Chunk, embed and store a parsed paper; mark it ready (or failed, with a reason)."""
        db = self._db_for_write()
        pid = str(paper["id"])
        try:
            pages = parsed.pages[:MAX_PAGES]
            chunks = chunk_pages(pid, pages, self.rt.settings.chunk_size, self.rt.settings.chunk_overlap,
                                 self.rt.settings.drop_references)[:MAX_CHUNKS]
            if not chunks:
                raise LoaderError("No readable text found in this file (is it a scanned image?).")
            vectors: list = [None] * len(chunks)
            if self.rt.models is not None and self.rt.models.available:
                if progress:
                    progress({"stage": "embedding", "chunks": len(chunks)})
                try:
                    vectors = list(self.rt.models.embed([f"{c.section}\n{c.text}".strip() for c in chunks]))
                except ModelError as e:
                    log.warning("Embedding failed")
            rows = [{"id": f"{pid}:{c.index}", "paper_id": pid, "owner": self._owner(), "idx": c.index,
                     "page": c.page, "section": c.section[:200], "text": c.text,
                     "embedding": vector_literal(v) if v is not None else None} for c, v in zip(chunks, vectors)]
            if progress:
                progress({"stage": "saving", "chunks": len(rows)})
            for i in range(0, len(rows), 60):
                db.insert("chunks", rows[i:i + 60], upsert=True, on_conflict="id", returning=False)
            updated = db.update("papers", {"status": "ready", "pages": pages, "n_pages": len(parsed.pages),
                                           "n_chunks": len(rows), "error": None}, [("id", "eq", pid)])
            row = updated[0] if updated else {**paper, "status": "ready"}
            self.store.remember(row)
            return row
        except Exception as e:
            msg = str(e) if isinstance(e, (LoaderError, ServiceError)) else "Processing failed. Try uploading this file again."
            if not isinstance(e, (LoaderError, ServiceError)):
                log.warning("Indexing failed")
            try:
                db.update("papers", {"status": "failed", "error": msg[:300]}, [("id", "eq", pid)], returning=False)
            except SupabaseError:
                pass
            raise ServiceError(msg, 422) from e

    def ingest_upload(self, project_id: str, pdf_path: str, filename: str = "", progress: EventSink = None) -> dict:
        """Index a PDF the browser already uploaded to storage at ``<user id>/<file>.pdf``."""
        self.require_project(project_id)
        if not self.admin_mode and (not pdf_path.startswith(f"{self.user_id}/") or ".." in pdf_path):
            raise ServiceError("That file isn't in your upload folder.", 403)
        self.quota("ingest")
        try:
            data = self._db_for_write().download(BUCKET, pdf_path)
        except SupabaseError as e:
            raise ServiceError("The uploaded file could not be read - please upload it again.", 404) from e
        if len(data) > 25 * 1024 * 1024:
            raise ServiceError("This PDF exceeds the 25 MB upload limit.", 413)
        if not data.lstrip().startswith(b"%PDF-"):
            raise ServiceError("This file isn't a PDF.", 415)
        # Primary-key uniqueness also serializes concurrent requests across serverless workers.
        digest = hashlib.sha256(uuid.UUID(project_id).bytes + data).digest()
        pid = str(uuid.UUID(bytes=digest[:16], version=4))
        with self.rt.flight(("pdf", pid)):
            return self._upload_once(pid, project_id, data, filename, pdf_path, progress)

    def _upload_once(self, pid, project_id, data, filename, pdf_path, progress):
        db = self._db_for_write()
        filters = [("project_id", "eq", project_id), ("id", "eq", pid)]
        existing = db.select_one("papers", "*", filters)
        if existing and existing["status"] == "ready":
            return existing
        if existing and existing["status"] != "failed":
            raise ServiceError("This PDF is being processed. Refresh the project.", 409)
        try:
            parsed = load_pdf(data, max_pages=MAX_PAGES, name=filename or pdf_path.rsplit("/", 1)[-1])
        except LoaderError as e:
            raise ServiceError(str(e), 422) from e
        except Exception as e:
            raise ServiceError("This PDF could not be read (it may be encrypted or damaged).", 422) from e
        metadata = {
            "title": (parsed.title or filename or "Untitled paper")[:500], "authors": parsed.authors[:50],
            "year": parsed.year if parsed.year and 1600 <= parsed.year <= 2200 else None,
            "abstract": (parsed.abstract or "")[:5000] or None, "source": "upload", "pdf_path": pdf_path}
        if existing:
            # Only one worker can claim a failed upload.
            claimed = db.update("papers", {**metadata, "status": "processing", "error": None},
                                [*filters, ("status", "eq", "failed")])
            if not claimed:
                raise ServiceError("This PDF is being processed. Refresh the project.", 409)
            paper = claimed[0]
        else:
            try:
                paper = self._insert_paper(project_id, {"id": pid, **metadata})
            except ServiceError as exc:
                if exc.status == 409:
                    winner = db.select_one("papers", "*", filters)
                    if winner and winner["status"] == "ready":
                        return winner
                raise
        return self._index(paper, parsed, progress)

    def ingest_text(self, project_id: str, text: str, title: str = "", progress: EventSink = None) -> dict:
        self.require_project(project_id)
        if len(text.split()) < 30:
            raise ServiceError("Paste at least a few paragraphs of text.", 422)
        self.quota("ingest")
        parsed = load_text(text[:400_000], title=title or None)
        paper = self._insert_paper(project_id, {"title": (title or parsed.title or "Pasted text")[:500],
                                                "source": "text", "abstract": (parsed.abstract or "")[:5000] or None})
        return self._index(paper, parsed, progress)

    def _store_pdf(self, paper_id: str, data: bytes) -> Optional[str]:
        path = f"{'public' if self.admin_mode else self.user_id}/{paper_id}.pdf"
        try:
            self._db_for_write().upload(BUCKET, path, data)
            return path
        except SupabaseError as e:
            log.warning("Could not store the PDF")
            return None

    def _ingest_pdf_bytes(self, project_id: str, data: bytes, meta: dict, progress: EventSink = None) -> dict:
        try:
            parsed = load_pdf(data, max_pages=MAX_PAGES, name=meta.get("title", "paper"))
        except Exception as e:
            raise ServiceError("The paper's PDF could not be read.", 422) from e
        meta.setdefault("abstract", (parsed.abstract or "")[:5000] or None)
        paper = self._insert_paper(project_id, meta)
        path = self._store_pdf(str(paper["id"]), data)
        if path:
            paper = {**paper, "pdf_path": path}
            self._db_for_write().update("papers", {"pdf_path": path}, [("id", "eq", str(paper["id"]))], returning=False)
        return self._index(paper, parsed, progress)

    def _existing(self, project_id: str, column: str, value: str) -> Optional[dict]:
        return self.sb.select_one("papers", PAPER_COLUMNS, [("project_id", "eq", project_id), (column, "eq", value)])

    def import_arxiv(self, project_id: str, text: str, limit: int = 8, progress: EventSink = None) -> list[dict]:
        """Add papers from pasted arXiv links / ids. One row per reference: {ref, status, title, paper}."""
        self.require_project(project_id)
        refs = arxiv_client.parse_arxiv_refs(text)[:limit]
        if not refs:
            raise ServiceError("No arXiv links or ids found. Paste e.g. https://arxiv.org/abs/1706.03762", 422)
        try:
            found = {re.sub(r"v\d+$", "", p.arxiv_id): p for p in arxiv_client.fetch_by_ids(refs)}
        except Exception as e:
            raise ServiceError(f"arXiv could not be reached ({type(e).__name__}). Please try again.", 503) from e
        rows = []
        for i, ref in enumerate(refs):
            if progress:
                progress({"stage": "importing", "ref": ref, "index": i, "total": len(refs)})
            paper = found.get(re.sub(r"v\d+$", "", ref))
            if paper is None:
                rows.append({"ref": ref, "status": "not_found", "title": "", "error": "No arXiv paper with this id"})
                continue
            base_id = re.sub(r"v\d+$", "", paper.arxiv_id)
            existing = self._existing(project_id, "arxiv_id", base_id)
            if existing:
                rows.append({"ref": ref, "status": "exists", "title": existing["title"], "paper": existing})
                continue
            try:
                self.quota("ingest")
                data = arxiv_client.download_pdf(paper)
                row = self._ingest_pdf_bytes(project_id, data, {
                    "title": " ".join(paper.title.split())[:500], "authors": paper.authors[:50], "year": paper.year,
                    "abstract": " ".join(paper.summary.split())[:5000], "source": "arxiv", "arxiv_id": base_id,
                    "url": paper.abs_url}, progress)
                rows.append({"ref": ref, "status": "added", "title": row["title"], "paper": row})
            except ServiceError as e:
                if e.status == 429:
                    raise
                rows.append({"ref": ref, "status": "failed", "title": paper.title, "error": str(e)})
            except Exception as e:
                log.warning("arXiv import failed")
                rows.append({"ref": ref, "status": "failed", "title": paper.title,
                             "error": f"Download failed ({type(e).__name__})"})
        return rows

    def import_scholar(self, project_id: str, s2_id: str, progress: EventSink = None) -> dict:
        """Add a paper found through discovery: its arXiv PDF, else its open-access PDF, else its abstract."""
        self.require_project(project_id)
        try:
            sp = self.rt.scholar.paper(s2_id)
        except DiscoveryError as e:
            raise ServiceError(str(e), e.status) from e
        if sp.arxiv_id:
            rows = self.import_arxiv(project_id, sp.arxiv_id, limit=1, progress=progress)
            row = rows[0]
            if row["status"] in ("added", "exists"):
                return {"status": row["status"], "paper": row["paper"]}
            if not sp.pdf_url and not sp.abstract:
                raise ServiceError(row.get("error") or "This paper could not be imported.", 502)
        existing = self._existing(project_id, "s2_id", sp.s2_id)
        if existing:
            return {"status": "exists", "paper": existing}
        self.quota("ingest")
        meta = {"title": sp.title[:500], "authors": sp.authors[:50], "year": sp.year, "venue": sp.venue or None,
                "abstract": (sp.abstract or sp.tldr or "")[:5000] or None, "source": "semantic_scholar",
                "s2_id": sp.s2_id, "doi": sp.doi, "url": sp.url}
        if sp.pdf_url:
            try:
                data = download_open_pdf(sp.pdf_url)
                return {"status": "added", "paper": self._ingest_pdf_bytes(project_id, data, meta, progress)}
            except (DiscoveryError, ServiceError) as e:
                log.warning("Open-access PDF unavailable")
        if not sp.abstract and not sp.tldr:
            raise ServiceError("No full text or abstract is openly available for this paper.", 422)
        text = f"{sp.title}\n\nAbstract\n{sp.abstract or sp.tldr}"
        paper = self._insert_paper(project_id, meta)
        row = self._index(paper, ParsedDocument(title=sp.title, pages=[text], authors=sp.authors, year=sp.year,
                                                abstract=sp.abstract), progress)
        return {"status": "added", "paper": row, "note": "Only the abstract is openly available for this paper."}

    def delete_paper(self, paper_id: str) -> None:
        row = self.require_paper(paper_id)
        if row.get("is_public") or str(row.get("owner")) != self.user_id:
            raise ServiceError("Demo papers can't be deleted.", 403)
        if row.get("pdf_path"):
            try:
                self.sb.remove(BUCKET, [row["pdf_path"]])
            except SupabaseError as e:
                log.warning("Could not remove stored PDF")
        self.sb.delete("papers", [("id", "eq", paper_id)])

    def delete_account(self) -> None:
        """Delete this person's account: their uploaded files, then the account, which removes every row they own."""
        if self.admin_mode or not self.user_id:
            raise ServiceError("Not signed in.", 401)
        if self.rt.admin is None:
            raise ServiceError("Account deletion is unavailable right now. Please try again later.", 503)
        self.rt.ip_quota(self.ip_hash, "account")
        try:
            files = self.sb.list_objects(BUCKET, self.user_id)
            if files:
                self.sb.remove(BUCKET, files)
        except SupabaseError as e:  # fall back to the service key for the person's own folder only
            log.warning("Removing files with the user token failed")
            files = self.rt.admin.list_objects(BUCKET, self.user_id)
            if files:
                self.rt.admin.remove(BUCKET, [f for f in files if f.startswith(f"{self.user_id}/")])
        try:
            self.rt.admin.admin_delete_user(self.user_id)
        except SupabaseError as e:
            log.warning("Account deletion failed")
            raise ServiceError("Your account couldn't be deleted. Please try again.", 502) from e
        with self.rt._lock:
            self.rt._users.clear()  # forget cached sessions so the old token stops working here at once

    # ==================================================================== questions
    def _history(self, conversation_id: str, turns: int = 3) -> list[tuple[str, str]]:
        rows = self.sb.select("messages", "role,content,answer", [("conversation_id", "eq", conversation_id)],
                              order="created_at.desc", limit=turns * 2)
        rows.reverse()
        out, q = [], None
        for r in rows:
            if r["role"] == "user":
                q = r["content"]
            elif q is not None:
                if (r.get("answer") or {}).get("route", "paper") == "paper":
                    out.append((q, r["content"]))
                q = None
        return out

    def ask_stream(self, question: str, project_id: Optional[str] = None, paper_ids: Optional[list[str]] = None,
                   conversation_id: Optional[str] = None, **overrides) -> Iterator[dict]:
        """Yields events: meta (conversation id), status, token (final verified text only), answer (final, checked), error."""
        setup = time.perf_counter()
        question = " ".join((question or "").split())
        if len(question) > 1000:
            raise ServiceError("Please keep questions under 1000 characters.", 422)
        project = None
        if paper_ids:
            self.require_papers(paper_ids)
            scope = list(dict.fromkeys(str(p) for p in paper_ids))
            if not project_id:
                project_id = str(self.store.paper(scope[0])["project_id"])
        elif project_id:
            project = self.require_project(project_id, writable=False, with_papers=True)
            ready = [p for p in project.pop("papers") if p["status"] == "ready"]
            ready.sort(key=lambda p: p.get("created_at") or "", reverse=True)
            scope = self.store.remember_documents(ready[:500])
        else:
            raise ServiceError("Choose a project or papers to ask about.", 422)
        self.quota("ask")
        history: list[tuple[str, str]] = []
        if conversation_id:
            conv = self.sb.select_one("conversations", "id", [("id", "eq", conversation_id)])
            if conv is None:
                raise ServiceError("Unknown conversation.", 404)
            history = self._history(conversation_id)
        start = time.perf_counter()
        prepared = None
        if project and project.get("is_public") and project.get("name") == DEMO_PROJECT and not conversation_id:
            from .demo_answers import ANSWERS, prepared_answer
            if question in ANSWERS and len(scope) == len(DEMO_ARXIV):
                prepared = prepared_answer(question, self.require_papers(scope), self.sb)
        route = "paper" if prepared else classify(question, self.rt.llm, bool(history))
        if route == "general" and scope and overlaps_sources(question, scope, self.store):
            route = "paper"
        route_ms = round((time.perf_counter() - start) * 1000, 2)
        log.info("Ask route=%s duration_ms=%s", route, route_ms)
        if route == "paper":
            try:
                validate_question(question)
            except GuardrailError as exc:
                raise ServiceError(str(exc), 422) from exc
        if not scope and route == "paper":
            raise ServiceError("This project has no papers ready yet - add one first.", 409)
        if not question:
            yield {"event": "answer", "data": dict(_slim_answer(GroundedAnswer(
                question="?", answer=reply(route, question, [], self.rt.llm), status="ok")), route=route)}
            return
        if not conversation_id:
            conv = self.sb.insert("conversations", {
                "project_id": project_id, "paper_id": scope[0] if len(scope) == 1 and paper_ids else None,
                "title": question[:120]})[0]
            conversation_id = str(conv["id"])
        yield {"event": "meta", "data": {"conversation_id": conversation_id, "papers": len(scope), "route": route}}
        self.sb.insert("messages", {"conversation_id": conversation_id, "role": "user", "content": question},
                       returning=False)
        if prepared:
            final = prepared
            yield {"event": "status", "data": {"stage": "checked"}}
            yield {"event": "token", "data": final.answer}
        elif route != "paper":
            docs = list(self.store.documents_for(scope).values()) if route == "library" and scope else []
            final = GroundedAnswer(question=question, answer=reply(route, question, docs, self.rt.llm), status="ok")
        else:
            hint = question_hint(question)
            if hint:  # short questions name what they want, not where it is: add the words papers use for it
                overrides.setdefault("search_hint", hint)
            if len(scope) == 1:  # the person chose this paper: the answer can only come from it, so never refuse early
                overrides.setdefault("min_rerank_score", 0.0)
            yield {"event": "status", "data": {"stage": "searching", "papers": len(scope)}}
            final = direct_answer(self, question, scope) if not history else None
            if final is None:
                for item in self.pipeline.ask_stream(question, doc_ids=scope, history=history,
                                                     progress_only=True, **overrides):
                    if isinstance(item, AskStage):
                        yield {"event": "status", "data": {"stage": item.value}}
                    elif isinstance(item, GroundedAnswer):
                        final = item
            if final is None or final.status == "error":
                raise ServiceError("We couldn't finish the answer. Please try again.", 503)
            yield {"event": "status", "data": {"stage": "checked"}}
            if final.citations:
                preview = overrides.get("on_verified")
                if (preview and final.status == "ok" and len(final.sentences) == 1
                        and final.sentences[0].supported and not final.removed_sentences):
                    preview(final)
                yield {"event": "token", "data": final.answer}
        slim = _slim_answer(final)
        slim["route"] = route
        slim["latency_ms"]["route"] = route_ms
        slim["latency_ms"].update(setup=round(1000 * (start - setup), 2))
        saving = time.perf_counter()
        try:
            self.sb.insert("messages", {"conversation_id": conversation_id, "role": "assistant",
                                        "content": final.answer, "answer": slim}, returning=False)
            self.sb.update("conversations", {"updated_at": datetime.now(timezone.utc).isoformat()},
                           [("id", "eq", conversation_id)], returning=False)
        except SupabaseError as e:
            log.warning("Could not save the answer")
        slim["latency_ms"]["save"] = round(1000 * (time.perf_counter() - saving), 2)
        yield {"event": "answer", "data": slim}

    # ==================================================================== agents
    def _corpus_for(self, row: dict) -> list[str]:
        rows = self.sb.select("papers", "id", [("project_id", "eq", str(row["project_id"])), ("status", "eq", "ready")],
                              order="created_at.desc", limit=12)
        return [str(r["id"]) for r in rows]

    def overview(self, project_id: str) -> dict:
        """Read only caller-visible activity. Project the few fields needed, never full answer contexts."""
        project = self.require_project(project_id, writable=False)
        demo = None
        if project["is_public"]:
            from .library import prepared
            rows = self.sb.select("papers", "id,owner,is_public,arxiv_id",
                                  [("project_id", "eq", project_id), ("status", "eq", "ready")],
                                  order="created_at.desc", limit=500)
            visible = {str(row["id"]): row for row in rows}
            ids = list(visible)
            if len(ids) == 5:
                demo = prepared(visible, "overview")
        else:
            ids = self.project_paper_ids(project_id)
        reports = {}
        for start in range(0, len(ids), 40):
            if demo:
                rows = [dict(paper_id=r["doc_id"], generator=self.rt.generator, sections=r["sections"],
                             refs=r["references"]) for r in demo["reports"]]
            else:
                rows = self.sb.select("reports", "paper_id,generator,sections:data->sections,refs:data->references",
                                      [("paper_id", "in", ids[start:start + 40])])
            for row in rows:
                if not self.rt.same_kind(row.get("generator") or ""):
                    continue
                pid = str(row["paper_id"])
                sections = row.get("sections") or []
                refs = [c for c in (row.get("refs") or []) if isinstance(c, dict) and c.get("doc_id") == pid]
                reports[pid] = []
                for section in sections:
                    if not isinstance(section, dict) or section.get("status") != "verified":
                        continue
                    if section.get("title") not in ("Method & architecture", "Limitations & future work", "Summary"):
                        continue
                    # Report text uses global numbers. Review sections retain local numbers.
                    markers = set(re.findall(r"\[(\d+)\]", str(section.get("text", ""))))
                    citations = [c for c in refs if str(c.get("marker")) in markers]
                    if markers and len(citations) == len(markers):
                        reports[pid].append(dict(section, citations=citations))
        conversations = self.sb.select("conversations", "id,paper_id", [("project_id", "eq", project_id)])
        mapping = {str(c["id"]): c.get("paper_id") for c in conversations}
        questions = []
        keys = list(mapping)
        for start in range(0, len(keys), 40):
            filters = [("conversation_id", "in", keys[start:start + 40]), ("role", "eq", "assistant")]
            while True:
                rows = self.sb.select("messages", "id,conversation_id,question:answer->>question,"
                                      "source:answer->citations->0->>doc_id", filters, order="id.asc", limit=500)
                for row in rows:
                    cid = str(row["conversation_id"])
                    if row.get("source") in ids and isinstance(row.get("question"), str):
                        questions.append(dict(conversation=cid, paper=mapping[cid], question=row["question"][:1000]))
                if len(rows) < 500:
                    break
                filters = filters[:2] + [("id", "gt", rows[-1]["id"])]
        out = dict(reports=reports, questions=questions)
        if demo:
            out["notes"] = demo["notes"]
        return out

    def cached_report(self, paper_id: str) -> Optional[PaperReport]:
        rows = self.sb.select("reports", "owner,generator,data", [("paper_id", "eq", paper_id)], limit=5)
        rows.sort(key=lambda r: r.get("owner") is None)  # own copy first, then the shared one
        for r in rows:
            if self.rt.same_kind(r.get("generator") or ""):
                try:
                    return PaperReport.model_validate(r["data"])
                except ValueError:
                    continue
        return None

    def paper_report(self, paper_id: str, refresh: bool = False, on_event: EventSink = None,
                     progress: Optional[Callable[[str, float], None]] = None) -> PaperReport:
        row = self.require_paper(paper_id)
        if row.get("status") != "ready":
            raise ServiceError("This paper is still being processed.", 409)
        if row.get("is_public") and not self.admin_mode:
            refresh = False  # the demo library's reports are shared by everyone: visitors can't overwrite them
        if not refresh and (cached := self.cached_report(paper_id)) is not None:
            return cached
        with self.rt.flight(("report", paper_id, self.user_id if not row.get("is_public") else "")):
            if not refresh and (cached := self.cached_report(paper_id)) is not None:
                return cached
            self.quota("job")
            self._corpus = self._corpus_for(row)
            agents = PaperReportAgents(self, self.pipeline, max_rounds=2, use_llm_extraction=self.rt.ai_connected,
                                       progress=progress)
            agents.on_event = on_event
            report = agents.run(paper_id)
            report.generator = self.rt.generator
            self._save_report(row, report)
        return report

    def _save_report(self, row: dict, report: PaperReport) -> None:
        data = report.model_dump(mode="json")
        pid = str(row["id"])
        try:
            if row.get("is_public") and self.rt.admin is not None:
                self.rt.admin.insert("reports", {"paper_id": pid, "owner": None, "generator": report.generator,
                                                 "data": data}, upsert=True, on_conflict="paper_id,owner",
                                     returning=False)
                if report.keywords:
                    self.rt.admin.update("papers", {"keywords": report.keywords[:8]}, [("id", "eq", pid)],
                                         returning=False)
            else:
                self.sb.insert("reports", {"paper_id": pid, "owner": self.user_id, "generator": report.generator,
                                           "data": data}, upsert=True, on_conflict="paper_id,owner", returning=False)
                if report.keywords and str(row.get("owner")) == self.user_id:
                    self.sb.update("papers", {"keywords": report.keywords[:8]}, [("id", "eq", pid)], returning=False)
        except SupabaseError as e:
            log.warning("Could not save the report")

    def _comparison_key(self, ids: list[str]) -> str:
        return hashlib.sha1(("|".join(sorted(ids)) + "|" + self.rt.result_kind).encode()).hexdigest()[:24]

    def compare(self, paper_ids: list[str], refresh: bool = False, on_event: EventSink = None,
                progress: Optional[Callable[[str, float], None]] = None) -> PaperComparison:
        ids = list(dict.fromkeys(str(p) for p in paper_ids or []))
        if not 2 <= len(ids) <= 6:
            raise ServiceError("Select between 2 and 6 papers to compare.", 422)
        rows = self.require_papers(ids)
        key = self._comparison_key(ids)
        shared = all(r.get("is_public") for r in rows.values())
        if shared and not self.admin_mode:
            from .library import prepared
            if value := prepared(rows, "compare"):
                return PaperComparison.model_validate(value)
            refresh = False  # shared demo comparisons are read-only too

        def cached() -> Optional[PaperComparison]:
            for r in sorted(self.sb.select("comparisons", "owner,data", [("cache_key", "eq", key)], limit=3),
                            key=lambda r: r.get("owner") is None):
                try:
                    return PaperComparison.model_validate(r["data"])
                except ValueError:
                    continue
            return None

        if not refresh and (hit := cached()) is not None:
            return hit
        with self.rt.flight(("compare", key, "" if shared else self.user_id)):
            if not refresh and (hit := cached()) is not None:
                return hit
            self.quota("job")
            self._corpus = ids
            agents = CloudComparisonAgents(self, self.pipeline, max_rounds=2, use_llm_extraction=self.rt.ai_connected,
                                           progress=progress)
            agents.on_event = on_event
            comp = agents.run(ids)
            data = comp.model_dump(mode="json")
            project = str(next(iter(rows.values()))["project_id"])
            try:
                if shared and self.rt.admin is not None:
                    self.rt.admin.insert("comparisons", {"owner": None, "project_id": project, "paper_ids": ids,
                                                         "cache_key": key, "data": data}, upsert=True,
                                         on_conflict="cache_key,owner", returning=False)
                else:
                    self.sb.insert("comparisons", {"owner": self.user_id, "project_id": None if shared else project,
                                                   "paper_ids": ids, "cache_key": key, "data": data}, upsert=True,
                                   on_conflict="cache_key,owner", returning=False)
            except SupabaseError as e:
                log.warning("Could not save the comparison")
        return comp

    def literature_review(self, topic: str, project_id: Optional[str] = None, paper_ids: Optional[list[str]] = None,
                          max_sections: int = 4, notes: bool = False, on_event: EventSink = None,
                          progress: Optional[Callable[[str, float], None]] = None) -> dict:
        project = None
        if paper_ids:
            self.require_papers(paper_ids)
            scope = list(dict.fromkeys(str(p) for p in paper_ids))
            project_id = project_id or str(self.store.paper(scope[0])["project_id"])
        elif project_id:
            project = self.require_project(project_id, writable=False)
            scope = self.project_paper_ids(project_id)
        else:
            raise ServiceError("Choose a project or papers for the review.", 422)
        if len(scope) < 1:
            raise ServiceError("Add some papers first.", 409)
        topic = " ".join((topic or "").split())[:300]
        self.quota("job")
        agents = (ResearchNotes if notes else LiteratureReviewAgents)(self.pipeline, max_sections=max_sections, max_rounds=2, progress=progress)
        agents.on_event = on_event
        try:
            review = agents.run(topic, doc_ids=scope)
        except ValueError as e:
            raise ServiceError(str(e), 422) from e
        data = review.model_dump(mode="json")
        data.update(scope=scope, notes=notes)
        saved_id = None
        try:
            own_project = self.sb.select_one("projects", "id", [("id", "eq", project_id),
                                                                ("owner", "eq", self.user_id)])
            saved = self.sb.insert("reviews", {"project_id": project_id if own_project else None, "topic": topic,
                                               "data": data})
            saved_id = str(saved[0]["id"]) if saved else None
        except SupabaseError as e:
            log.warning("Could not save the review")
        return {"id": saved_id, "review": data}

    # ==================================================================== discovery & citations
    def _ref(self, row: dict) -> str:
        ref = paper_ref(row.get("arxiv_id"), row.get("doi"), row.get("s2_id"))
        if ref:
            return ref
        # find it by title, and remember the match for next time
        hits = self.rt.scholar.search(row.get("title", ""), limit=3)
        title = re.sub(r"\W+", " ", row.get("title", "").lower()).strip()
        for h in hits:
            if re.sub(r"\W+", " ", h.title.lower()).strip() == title:
                try:
                    self._db_for_write().update("papers", {"s2_id": h.s2_id}, [("id", "eq", str(row["id"]))],
                                                returning=False)
                except SupabaseError:
                    pass
                return h.s2_id
        raise ServiceError("This paper couldn't be matched on Semantic Scholar.", 404)

    def discover(self, paper_id: str, kind: str, limit: int = 12) -> list[dict]:
        row = self.require_paper(paper_id)
        try:
            ref = self._ref(row)
            if kind == "related":
                found = self.rt.scholar.recommendations(ref, limit)
            elif kind == "citations":
                found = self.rt.scholar.citations(ref, limit)
            elif kind == "references":
                found = self.rt.scholar.references(ref, limit)
            else:
                raise ServiceError("Unknown discovery type.", 400)
        except DiscoveryError as e:
            raise ServiceError(str(e), e.status) from e
        return [p.to_dict() for p in found]

    def search_scholar(self, query: str, limit: int = 12, year: Optional[str] = None,
                       open_access: bool = False) -> list[dict]:
        try:
            return [p.to_dict() for p in self.rt.scholar.search(query, limit, year, open_access)]
        except DiscoveryError as e:
            raise ServiceError(str(e), e.status) from e

    def cite(self, paper_ids: list[str], style: str) -> str:
        rows = self.require_papers(paper_ids, ready=False)
        try:
            return format_references([rows[p] for p in dict.fromkeys(str(x) for x in paper_ids)], style)
        except ValueError as e:
            raise ServiceError(str(e), 422) from e


class CloudComparisonAgents(PaperComparisonAgents):
    """Comparison agents whose topic-similarity matrix is computed inside Postgres (mean chunk embeddings)."""

    def _similarity(self, doc_ids: list[str]) -> list[list[float]]:
        try:
            rows = self.citense.sb.rpc("paper_similarity", {"paper_ids": doc_ids}) or []
        except SupabaseError as e:
            log.warning("Similarity unavailable")
            return []
        sims = {(str(r["a"]), str(r["b"])): float(r["similarity"]) for r in rows}
        if any((d, d) not in sims for d in doc_ids):
            return []
        return [[round(sims.get((a, b), 0.0), 3) for b in doc_ids] for a in doc_ids]


# ---------------------------------------------------------------------------- demo library
DEMO_PROJECT = "Retrieval-augmented generation (demo)"
DEMO_DESCRIPTION = ("Five landmark papers on retrieval and RAG, ready to explore: open a report, ask a question, "
                    "or compare them.")
DEMO_ARXIV = ["1706.03762", "2005.11401", "2004.04906", "2004.12832", "2310.11511"]


def seed_demo(rt: CloudRuntime, papers: Optional[list[str]] = None) -> dict:
    """Create the public demo project from arXiv (idempotent). Needs the service-role key."""
    if rt.admin is None:
        raise ServiceError("Demo seeding needs SUPABASE_SERVICE_KEY.", 503)
    with rt.flight("seed-demo"):
        project = rt.admin.select_one("projects", "id", [("is_public", "is", True), ("name", "eq", DEMO_PROJECT)])
        if project is None:
            project = rt.admin.insert("projects", {"owner": None, "name": DEMO_PROJECT, "description": DEMO_DESCRIPTION,
                                                   "is_public": True})[0]
        pid = str(project["id"])
        wanted = papers or DEMO_ARXIV
        ready = rt.admin.select("papers", "arxiv_id,title", [("project_id", "eq", pid), ("status", "eq", "ready")])
        if not papers and {r.get("arxiv_id") for r in ready} >= set(wanted):
            return {"project_id": pid, "papers": [{"ref": r["arxiv_id"], "status": "exists", "title": r["title"]}
                                                  for r in ready]}
        svc = CloudCitense(rt, rt.admin, None, admin_mode=True)
        # papers that failed half-way are retried
        rt.admin.delete("papers", [("project_id", "eq", pid), ("status", "neq", "ready")])
        rows = svc.import_arxiv(pid, " ".join(wanted), limit=10)
        return {"project_id": pid, "papers": [{k: r.get(k) for k in ("ref", "status", "title", "error")} for r in rows]}
