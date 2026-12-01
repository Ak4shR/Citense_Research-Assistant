"""``Citense`` - a single facade used by both the Streamlit UI and the CLI.

Keeping business logic here (not in UI code) makes it testable and reusable:
the UI only renders what this class returns.
"""
from __future__ import annotations

import copy
import importlib.util
import logging
import threading
import time
from pathlib import Path
from typing import Callable, Iterable, Iterator, Optional, Union

import pandas as pd

from .analysis.compare import results_frame, studies_frame
from .config import PROJECT_ROOT, Settings, load_settings
from .extraction.extractor import extract_paper
from .ingest import arxiv_client
from .ingest.chunker import chunk_pages
from .ingest.loaders import LoaderError, ParsedDocument, load_file, load_pdf, load_text
from .ingest.text_utils import stable_id
from .llm.clients import LLMClient, build_llm
from .observability.tracing import Tracer
from .rag.pipeline import RAGPipeline
from .rag.verification import NLIScorer, build_nli
from .retrieval.embeddings import Embedder, build_embedder
from .retrieval.reranker import NoReranker, Reranker, build_reranker
from .retrieval.retriever import HybridRetriever
from .retrieval.vector_index import HAS_FAISS
from .schemas import Document, GroundedAnswer, PaperExtraction
from .store.database import Database, expiry_from_now

log = logging.getLogger(__name__)

SAMPLE_DIR = PROJECT_ROOT / "data" / "sample"
PAGE_SEP = "\f"
Progress = Optional[Callable[[float, str], None]]


class Citense:
    """The shared application: models, index and database are loaded once per process.

    :meth:`for_session` returns a lightweight view of the same app for one visitor - their own preferences and
    their own temporary library on top of the shared one - so a single public deployment serves many people.
    """

    owner: str = ""  # '' = the shared library; a session id inside a visitor view
    visible_owners: Optional[tuple[str, ...]] = None  # None = everything (CLI / admin)

    def __init__(
        self,
        settings: Optional[Settings] = None,
        embedder: Optional[Embedder] = None,
        reranker: Optional[Reranker] = None,
        llm: Optional[LLMClient] = None,
        nli: Optional[NLIScorer] = None,
    ):
        self.settings = settings or load_settings()
        self.settings.ensure_dirs()
        self.db = Database(self.settings.database_url or self.settings.db_path)
        self._last_purge = 0.0
        from .limits import Guard

        self.guard = Guard()  # shared by every visitor view (copy.copy keeps the reference)
        self.purge_expired(force=True)
        self.tracer = Tracer(self.settings.trace_dir, self.settings.enable_tracing, self.settings.langsmith_project)
        self.embedder = embedder or build_embedder(self.settings.embedding_model)
        if reranker is not None:
            self.reranker = reranker
        else:
            self.reranker = build_reranker(self.settings.reranker_model) if self.settings.use_reranker else NoReranker()
        self.llm_problem = ""  # set by _build_llm when the AI service isn't configured
        self.llm = llm or self._build_llm()
        self.nli: Optional[NLIScorer] = nli if nli is not None else build_nli(self.settings.nli_model)
        self.retriever = HybridRetriever(self.db, self.embedder, self.reranker)
        self.retriever.refresh()
        self.pipeline = self._build_pipeline()

    # ------------------------------------------------------------------ configuration
    def _build_pipeline(self) -> RAGPipeline:
        return RAGPipeline(self.retriever, self.llm, self.settings, self.tracer, nli=self.nli)

    def _build_llm(self) -> LLMClient:
        """Build the configured LLM client. If the AI service isn't connected yet, fall back to extractive
        answers (quoted evidence) so the app keeps working, and remember why in ``llm_problem``."""
        from .config import llm_config_problem
        from .llm.clients import ExtractiveClient

        from .config import llm_providers
        from .llm.clients import OpenAICompatibleClient, RouterClient

        s = self.settings
        self.llm_problem = llm_config_problem(s)
        providers = llm_providers(s)
        if self.llm_problem or not providers:
            if self.llm_problem:
                log.warning(self.llm_problem)
            return ExtractiveClient()
        clients = [(label, OpenAICompatibleClient(model, url, key, s.request_timeout,
                                                  max_retries=1 if len(providers) > 1 else 4))
                   for label, model, url, key in providers]
        return RouterClient(clients)

    @property
    def ai_connected(self) -> bool:
        """True when a generative AI service is configured (not the extractive fallback)."""
        return not self.llm_problem and not self.llm.is_extractive

    # ------------------------------------------------------------------ visitors
    PREFERENCE_FIELDS = ("top_k", "max_tokens", "strict_mode", "use_query_rewriting", "use_hyde", "min_faithfulness",
                         "min_rerank_score", "drop_references", "temperature")

    def for_session(self, session_id: str, preferences: Optional[dict] = None) -> "Citense":
        """A view of this app for one visitor: same models, index and database; own preferences, own uploads.
        Visitors see the shared library plus their own temporary papers, and can only delete their own."""
        if not session_id:
            raise ValueError("session_id is required")
        view = self.with_preferences(preferences)
        view.owner = session_id
        view.visible_owners = ("", session_id)
        self.purge_expired()
        return view

    def with_preferences(self, preferences: Optional[dict] = None) -> "Citense":
        """A view with per-person answer preferences, leaving the shared app (and other visitors) untouched."""
        view = copy.copy(self)
        prefs = {k: v for k, v in (preferences or {}).items() if k in self.PREFERENCE_FIELDS}
        if prefs:
            view.settings = Settings.model_validate({**self.settings.model_dump(), **prefs})
            view.pipeline = view._build_pipeline()
        return view

    @property
    def is_session(self) -> bool:
        return bool(self.owner)

    def visible_doc_ids(self) -> Optional[list[str]]:
        """Documents this view may search (None = no restriction)."""
        if self.visible_owners is None:
            return None
        return [d.doc_id for d in self.db.list_documents(self.visible_owners)]

    def _scope(self, doc_ids) -> Optional[list[str]]:
        """Restrict a requested scope to what this view may see."""
        visible = self.visible_doc_ids()
        if visible is None:
            return list(doc_ids) if doc_ids else None
        if not doc_ids:
            return visible or ["__none__"]
        allowed = set(visible)
        return [d for d in doc_ids if d in allowed] or ["__none__"]

    def can_modify(self, doc_id: str) -> bool:
        owner = self.db.document_owner(doc_id)
        return owner is not None and (self.visible_owners is None or owner == self.owner)

    def purge_expired(self, force: bool = False) -> list[str]:
        """Drop temporary uploads past their time-to-live (at most every few minutes)."""
        base = self
        if not force and time.time() - getattr(base, "_last_purge", 0.0) < 300:
            return []
        base._last_purge = time.time()
        try:
            gone = self.db.purge_expired()
        except Exception as e:  # never block the app on housekeeping
            log.warning("Could not purge expired uploads: %s", e)
            return []
        if gone and hasattr(self, "retriever"):
            self.retriever.sync()
        return gone

    def apply_settings(self, new: Settings, persist: bool = True) -> list[str]:
        """Swap in new settings, rebuilding only the components that changed."""
        old, changed = self.settings, []
        self.settings = new
        if new.embedding_model != old.embedding_model:
            self.embedder = build_embedder(new.embedding_model)
            self.retriever = HybridRetriever(self.db, self.embedder, self.reranker)
            self.retriever.refresh()
            changed.append("embedder")
        if (new.reranker_model, new.use_reranker) != (old.reranker_model, old.use_reranker):
            self.reranker = build_reranker(new.reranker_model) if new.use_reranker else NoReranker()
            self.retriever.reranker = self.reranker
            changed.append("reranker")
        llm_keys = ("llm_provider", "llm_model", "llm_base_url", "llm_account_id", "llm_api_key", "request_timeout",
                    "groq_api_key", "groq_model", "gemini_api_key", "gemini_model")
        if any(getattr(new, k) != getattr(old, k) for k in llm_keys):
            self.llm = self._build_llm()
            changed.append("llm")
        if new.nli_model != old.nli_model:
            self.nli = build_nli(new.nli_model)
            changed.append("nli")
        self.tracer = Tracer(new.trace_dir, new.enable_tracing, new.langsmith_project)
        self.pipeline = self._build_pipeline()
        if (new.chunk_size, new.chunk_overlap, new.drop_references) != \
                (old.chunk_size, old.chunk_overlap, old.drop_references):
            changed.append("chunking (run 'Re-index library' to apply)")
        if persist:
            new.save()
        return changed

    # ------------------------------------------------------------------ ingestion
    def _add_parsed(self, parsed: ParsedDocument, source: str, url: Optional[str] = None,
                    pdf_bytes: Optional[bytes] = None, tags: Optional[list[str]] = None,
                    refresh: bool = True, title: Optional[str] = None, year: Optional[int] = None,
                    authors: Optional[list[str]] = None) -> tuple[Document, bool]:
        """Returns (document, is_new)."""
        fingerprint = " ".join(parsed.full_text.split())[:4000]
        if not fingerprint:
            raise LoaderError("No readable text found in this file (is it a scanned image?).")
        if self.owner:  # a visitor's private copy, even if someone else uploaded the same paper
            shared = self.db.get_document(stable_id(fingerprint))
            if shared and self.db.document_owner(shared.doc_id) == "":
                return shared, False
            doc_id = stable_id(self.owner + "\n" + fingerprint)
        else:
            doc_id = stable_id(fingerprint)
        existing = self.db.get_document(doc_id)
        if existing:
            return existing, False
        chunks = chunk_pages(doc_id, parsed.pages, self.settings.chunk_size, self.settings.chunk_overlap,
                             self.settings.drop_references)
        doc = Document(doc_id=doc_id, title=title or parsed.title, authors=authors or parsed.authors,
                       year=year or parsed.year, source=source, url=url, abstract=parsed.abstract,
                       n_pages=len(parsed.pages), n_chunks=len(chunks), tags=tags or [])
        expires = expiry_from_now(self.settings.upload_ttl_hours) if self.owner else None
        self.db.upsert_document(doc, full_text=PAGE_SEP.join(parsed.pages), owner=self.owner, expires_at=expires)
        if pdf_bytes:
            self.db.save_file(doc_id, f"{(title or parsed.title or doc_id)[:80]}.pdf", pdf_bytes)
        self.db.replace_chunks(doc_id, chunks)
        if refresh:
            self.retriever.sync()
        return doc, True

    def ingest_file(self, path: Union[str, Path], tags: Optional[list[str]] = None, refresh: bool = True):
        path = Path(path)
        parsed = load_file(path)
        data = path.read_bytes() if path.suffix.lower() == ".pdf" else None
        source = "sample" if SAMPLE_DIR.resolve() in path.resolve().parents else ("upload" if data else "text")
        return self._add_parsed(parsed, source, pdf_bytes=data, tags=tags, refresh=refresh)

    def ingest_bytes(self, data: bytes, filename: str, tags: Optional[list[str]] = None, refresh: bool = True):
        if filename.lower().endswith(".pdf"):
            return self._add_parsed(load_pdf(data, name=filename), "upload", pdf_bytes=data, tags=tags, refresh=refresh)
        text = data.decode("utf-8", errors="replace")
        return self._add_parsed(load_text(text, name=filename), "text", tags=tags, refresh=refresh)

    def ingest_text(self, text: str, title: Optional[str] = None, year: Optional[int] = None,
                    tags: Optional[list[str]] = None, refresh: bool = True):
        return self._add_parsed(load_text(text, title=title), "text", tags=tags, refresh=refresh, year=year)

    def ingest_many(self, paths: Iterable[Union[str, Path]], progress: Progress = None) -> dict[str, list]:
        paths = list(paths)
        report: dict[str, list] = {"added": [], "skipped": [], "failed": []}
        for i, p in enumerate(paths):
            try:
                doc, new = self.ingest_file(p, refresh=False)
                report["added" if new else "skipped"].append(doc.title)
            except (LoaderError, OSError, ValueError) as e:
                report["failed"].append(f"{Path(p).name}: {e}")
            if progress:
                progress((i + 1) / len(paths), Path(p).name)
        self.retriever.refresh()
        return report

    def ingest_samples(self, progress: Progress = None) -> dict[str, list]:
        files = sorted((SAMPLE_DIR / "papers").glob("*.md"))
        return self.ingest_many(files, progress)

    def search_arxiv(self, query: str, max_results: int = 10) -> list[arxiv_client.ArxivPaper]:
        return arxiv_client.search(query, max_results=max_results)

    def ingest_arxiv(self, paper: arxiv_client.ArxivPaper, refresh: bool = True):
        existing = self.db.find_by_url(paper.abs_url, self.visible_owners)
        if existing:  # already here (shared library or this visitor's): skip the download
            return existing, False
        data = arxiv_client.download_pdf(paper)
        parsed = load_pdf(data, name=f"{paper.arxiv_id}.pdf")
        return self._add_parsed(parsed, "arxiv", url=paper.abs_url, pdf_bytes=data, refresh=refresh,
                                title=paper.title, year=paper.year, authors=paper.authors)

    def import_arxiv_links(self, text: str, limit: int = 10, progress: Progress = None) -> list[dict]:
        """Add papers from pasted arXiv links, DOIs or ids (abs/pdf/html links, arXiv:..., 10.48550/arXiv...).

        Returns one row per reference: {ref, status: added|exists|not_found|failed, title, doc_id, error}."""
        refs = arxiv_client.parse_arxiv_refs(text)[:limit]
        if not refs:
            return []
        self._rate("import")
        try:
            found = {p.arxiv_id: p for p in arxiv_client.fetch_by_ids(refs)}
        except Exception as e:
            return [{"ref": r, "status": "failed", "title": "", "doc_id": "",
                     "error": f"arXiv could not be reached ({type(e).__name__})"} for r in refs]
        rows = []
        for i, ref in enumerate(refs):
            if progress:
                progress(f"Importing arXiv:{ref}", i / len(refs))
            paper = found.get(ref)
            if paper is None:
                rows.append({"ref": ref, "status": "not_found", "title": "", "doc_id": "",
                             "error": "No arXiv paper with this id"})
                continue
            try:
                doc, new = self.ingest_arxiv(paper, refresh=False)
                rows.append({"ref": ref, "status": "added" if new else "exists", "title": doc.title,
                             "doc_id": doc.doc_id, "error": ""})
            except Exception as e:
                rows.append({"ref": ref, "status": "failed", "title": paper.title, "doc_id": "", "error": str(e)[:200]})
        if any(r["status"] == "added" for r in rows):
            self.retriever.sync()
        if progress:
            progress("Done", 1.0)
        return rows

    def delete_document(self, doc_id: str) -> bool:
        if not self.can_modify(doc_id):
            return False
        fp = self.db.get_file_path(doc_id)  # legacy on-disk copy from older versions
        ok = self.db.delete_document(doc_id)
        if fp:
            try:
                Path(fp).unlink(missing_ok=True)
            except OSError:
                pass
        self.retriever.sync()
        return ok

    def reindex(self, progress: Progress = None) -> int:
        """Re-chunk every document with the current chunking settings and re-embed."""
        docs = self.db.list_documents(self.visible_owners and (self.owner,))
        for i, d in enumerate(docs):
            pages = self.db.get_full_text(d.doc_id).split(PAGE_SEP)
            chunks = chunk_pages(d.doc_id, pages, self.settings.chunk_size, self.settings.chunk_overlap,
                                 self.settings.drop_references)
            self.db.replace_chunks(d.doc_id, chunks)
            if progress:
                progress((i + 1) / max(len(docs), 1) * 0.5, d.title)
        self.retriever.refresh(progress=(lambda f: progress(0.5 + f / 2, "embedding")) if progress else None)
        return self.db.count_chunks()

    # ------------------------------------------------------------------ Q&A
    # ------------------------------------------------------------------ fair use (public mode)
    @property
    def limited(self) -> bool:
        """Visitors of a public deployment are rate limited; the CLI and a personal local app are not."""
        return self.visible_owners is not None

    def _rate(self, kind: str) -> None:
        if self.limited:
            self.guard.rates.check(self.owner, kind)

    def _gate(self, kind: str):
        from contextlib import nullcontext

        if not self.limited:
            return nullcontext()
        return self.guard.jobs.slot() if kind == "job" else self.guard.questions.slot()

    def _answer_key(self, question: str, scope, year_range, history, overrides):
        """Answers over the shared library only (no conversation history) can be reused across visitors."""
        if history or not scope or scope == ["__none__"]:
            return None
        if any(self.db.document_owner(d) != "" for d in scope):
            return None
        s = self.settings
        prefs = tuple((k, getattr(s, k)) for k in self.PREFERENCE_FIELDS)
        return (" ".join(question.lower().split()), tuple(sorted(scope)), tuple(year_range or ()),
                tuple(sorted((k, str(v)) for k, v in overrides.items())), prefs, self.llm.name)

    def ask(self, question: str, doc_ids=None, year_range=None, history=None, log_history: bool = True,
            **overrides) -> GroundedAnswer:
        scope = self._scope(doc_ids)
        key = self._answer_key(question, scope, year_range, history, overrides) if self.limited else None
        ans = self.guard.answers.get(key) if key else None
        if ans is None:
            from contextlib import nullcontext

            with self.guard.flight(("answer", key)) if key else nullcontext():  # identical questions share a run
                ans = self.guard.answers.get(key) if key else None
                if ans is None:
                    self._rate("question")
                    with self._gate("question"):
                        ans = self.pipeline.ask(question, doc_ids=scope, year_range=year_range, history=history,
                                                **overrides)
                    if key and ans.status != "error":
                        self.guard.answers.put(key, ans)
        if log_history and ans.status != "error":
            self.db.log_answer(ans, owner=self.owner)
        return ans

    def ask_stream(self, question: str, doc_ids=None, year_range=None, history=None,
                   **overrides) -> Iterator[Union[str, GroundedAnswer]]:
        scope = self._scope(doc_ids)
        key = self._answer_key(question, scope, year_range, history, overrides) if self.limited else None
        cached = self.guard.answers.get(key) if key else None
        if cached is not None:  # same question on the shared library: no AI call, instant
            yield cached.answer
            self.last_qa_id = self.db.log_answer(cached, owner=self.owner)
            yield cached
            return
        self._rate("question")
        with self._gate("question"):
            for item in self.pipeline.ask_stream(question, doc_ids=scope, year_range=year_range, history=history,
                                                 **overrides):
                if isinstance(item, GroundedAnswer):
                    if key and item.status != "error":
                        self.guard.answers.put(key, item)
                    if item.status != "error":
                        self.last_qa_id = self.db.log_answer(item, owner=self.owner)
                yield item

    # ------------------------------------------------------------------ multi-agent literature review
    def literature_review(self, topic: str, doc_ids=None, year_range=None, max_sections: int = 4,
                          max_rounds: int = 2, progress=None, save: bool = True, on_event=None):
        """Run the LangGraph planner -> retriever -> writer -> fact-checker -> composer agents."""
        from .agents.review import LiteratureReviewAgents

        agents = LiteratureReviewAgents(self.pipeline, max_sections=max_sections, max_rounds=max_rounds,
                                        progress=progress)
        agents.on_event = on_event
        self._rate("job")
        with self._gate("job"):
            review = agents.run(topic, doc_ids=self._scope(doc_ids), year_range=year_range)
        if save:
            import re as _re
            from datetime import datetime as _dt

            slug = _re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")[:60] or "review"
            key = f"{_dt.now():%Y%m%d-%H%M%S}_{(self.owner or 'shared')[:12]}_{slug}"
            self.db.save_artifact("review", key, review.report_markdown, owner=self.owner, title=topic[:200],
                                  expires_at=self._expiry())
        return review

    def _expiry(self) -> Optional[str]:
        return expiry_from_now(self.settings.upload_ttl_hours) if self.owner else None

    # ------------------------------------------------------------------ paper reports & comparisons (agents)
    RESULTS_VERSION = "2"  # bump when report/comparison logic changes, so saved copies are regenerated

    @property
    def generator(self) -> str:
        """Identifies what produced a saved report: results version + AI setup (quote mode vs model chain)."""
        return f"v{self.RESULTS_VERSION}|{self.llm.name}|{'ai' if self.ai_connected else 'quotes'}"

    def cached_report(self, doc_id: str):
        """The saved report, unless it was made by an older version or a different AI setup (then it is redone,
        e.g. quote-mode reports are rewritten once an AI key is added)."""
        from .schemas import PaperReport

        raw = self.db.get_artifact("report", doc_id)
        if raw:
            try:
                rep = PaperReport.model_validate_json(raw)
                if rep.generator == self.generator:
                    return rep
            except ValueError:
                self.db.delete_artifact("report", doc_id)
        return None

    def paper_report(self, doc_id: str, refresh: bool = False, progress=None, max_rounds: int = 2, on_event=None):
        """Structured, fact-checked report on one paper (saved in the database; ``refresh`` regenerates it)."""
        from .agents.paper_intel import PaperReportAgents

        if self._scope([doc_id]) != [doc_id]:
            raise KeyError(doc_id)
        if not refresh and (cached := self.cached_report(doc_id)) is not None:
            return cached
        agents = PaperReportAgents(self, self.pipeline, max_rounds=max_rounds, use_llm_extraction=self.ai_connected,
                                   progress=progress)
        agents.on_event = on_event
        with self.guard.flight(("report", doc_id)):
            if not refresh and (cached := self.cached_report(doc_id)) is not None:
                return cached  # someone else finished the same report while this one waited
            self._rate("job")
            with self._gate("job"):
                report = agents.run(doc_id)
            owner = self.db.document_owner(doc_id) or ""
            report.generator = self.generator
            self.db.save_artifact("report", doc_id, report.model_dump_json(), owner=owner, title=report.title[:200])
        return report

    def report_count(self) -> int:
        return len(self.db.list_artifacts("report", self.visible_owners))

    def _comparison_key(self, doc_ids: list[str]) -> Optional[str]:
        """Comparisons of shared papers are saved and reused by every visitor (never visitors' own uploads)."""
        if len(doc_ids) < 2 or any(self.db.document_owner(d) != "" for d in doc_ids):
            return None
        import hashlib

        raw = "|".join(sorted(doc_ids)) + f"|{self.generator}"
        return hashlib.sha1(raw.encode()).hexdigest()[:24]

    def compare_papers(self, doc_ids: list[str], progress=None, max_rounds: int = 2, on_event=None,
                       refresh: bool = False):
        """Side-by-side, fact-checked comparison of 2-6 papers by the comparison agents."""
        from .agents.paper_intel import PaperComparisonAgents
        from .schemas import PaperComparison

        scoped = self._scope(doc_ids)
        if scoped == ["__none__"]:
            scoped = []
        key = self._comparison_key(scoped)
        if key and not refresh and (raw := self.db.get_artifact("comparison", key)):
            try:
                comp = PaperComparison.model_validate_json(raw)
                if set(comp.doc_ids) == set(scoped):
                    return comp
            except ValueError:
                self.db.delete_artifact("comparison", key)
        agents = PaperComparisonAgents(self, self.pipeline, max_rounds=max_rounds,
                                       use_llm_extraction=self.ai_connected, progress=progress)
        agents.on_event = on_event
        from contextlib import nullcontext

        with self.guard.flight(("comparison", key)) if key else nullcontext():
            if key and not refresh and (raw := self.db.get_artifact("comparison", key)):
                return PaperComparison.model_validate_json(raw)  # finished by someone else meanwhile
            self._rate("job")
            with self._gate("job"):
                comp = agents.run(scoped)
            if key and len(comp.doc_ids) >= 2:
                self.db.save_artifact("comparison", key, comp.model_dump_json(), owner="",
                                      title=" vs ".join(comp.titles.get(d, d)[:40] for d in comp.doc_ids)[:200])
        return comp

    def list_reviews(self) -> list[dict]:
        """Saved literature reviews visible here: [{key, title, created_at}] newest first."""
        return self.db.list_artifacts("review", self.visible_owners)

    def get_review(self, key: str) -> str:
        return self.db.get_artifact("review", key) or ""

    # ------------------------------------------------------------------ extraction & analysis
    def extract(self, doc_id: str, use_llm: bool = True) -> PaperExtraction:
        doc = self.db.get_document(doc_id)
        if doc is None:
            raise KeyError(doc_id)
        full = self.db.get_full_text(doc_id).replace(PAGE_SEP, "\n\n")
        with self.tracer.span("extract", "chain", inputs={"doc_id": doc_id, "title": doc.title}) as sp:
            ex = extract_paper(self.llm if use_llm else None, doc_id, doc.title, self.db.list_chunks(doc_id), full,
                               doc.year)
            sp.outputs = {"n_results": len(ex.results), "extractor": ex.extractor, "warnings": ex.warnings}
        self.db.save_extraction(ex)
        return ex

    def extract_all(self, only_missing: bool = True, use_llm: bool = True, progress: Progress = None) -> list[PaperExtraction]:
        docs = self.db.list_documents(self.visible_owners)
        done = {e.doc_id for e in self.db.list_extractions(self.visible_owners)} if only_missing else set()
        todo = [d for d in docs if d.doc_id not in done]
        out = []
        for i, d in enumerate(todo):
            out.append(self.extract(d.doc_id, use_llm=use_llm))
            if progress:
                progress((i + 1) / len(todo), d.title)
        return out

    def documents(self) -> list[Document]:
        return self.db.list_documents(self.visible_owners)

    def my_documents(self) -> list[Document]:
        """Papers this visitor uploaded (all papers outside a visitor view)."""
        return self.db.list_documents((self.owner,) if self.visible_owners is not None else None)

    def stats(self) -> dict[str, int]:
        return self.db.stats(self.visible_owners)

    def history(self, limit: int = 100) -> list[dict]:
        return self.db.list_history(limit, owners=(self.owner,) if self.visible_owners is not None else None)

    def get_file(self, doc_id: str):
        if self._scope([doc_id]) != [doc_id]:
            return None
        return self.db.get_file(doc_id)

    def results_df(self) -> pd.DataFrame:
        docs = {d.doc_id: d for d in self.db.list_documents(self.visible_owners)}
        return results_frame(self.db.list_extractions(self.visible_owners), docs)

    def studies_df(self) -> pd.DataFrame:
        docs = {d.doc_id: d for d in self.db.list_documents(self.visible_owners)}
        return studies_frame(self.db.list_extractions(self.visible_owners), docs)

    # ------------------------------------------------------------------ diagnostics
    def health(self) -> dict[str, tuple[bool, str]]:
        def has(mod: str) -> bool:
            try:
                return importlib.util.find_spec(mod) is not None
            except (ValueError, ImportError):  # already-imported module without a spec
                import sys

                return mod in sys.modules

        llm_ok, llm_msg = (False, self.llm_problem) if self.llm_problem else self.llm.health()
        return {
            "LLM": (llm_ok, llm_msg),
            "Embeddings": (not self.embedder.name.startswith("hashing"),
                           f"{self.embedder.name} ({self.embedder.dim}-d)"
                           + ("" if not self.embedder.name.startswith("hashing")
                              else " - install sentence-transformers for semantic search")),
            "Reranker": (self.reranker.name not in ("none", "lexical"), self.reranker.name),
            "NLI verifier": (self.nli is not None and self.nli.name != "lexical",
                             self.nli.name if self.nli else "off"),
            "Generation": (self.pipeline.generator is not None or self.llm.is_extractive,
                           self.pipeline.generation_backend),
            "Vector index": (HAS_FAISS, "FAISS" if HAS_FAISS else "NumPy (install faiss-cpu for speed)"),
            "Streamlit": (has("streamlit"), "installed" if has("streamlit") else "missing"),
            "Plotly": (has("plotly"), "installed" if has("plotly") else "missing"),
            "LangSmith": (self.tracer.use_langsmith, "tracing to LangSmith" if self.tracer.use_langsmith
                          else "off (local JSONL traces only)"),
            "RAGAS": (has("ragas"), "installed" if has("ragas") else "optional - not installed"),
        }
