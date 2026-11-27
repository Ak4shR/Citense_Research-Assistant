"""``Citense`` - a single facade used by both the Streamlit UI and the CLI.

Keeping business logic here (not in UI code) makes it testable and reusable:
the UI only renders what this class returns.
"""
from __future__ import annotations

import importlib.util
import logging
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
from .store.database import Database

log = logging.getLogger(__name__)

SAMPLE_DIR = PROJECT_ROOT / "data" / "sample"
PAGE_SEP = "\f"
Progress = Optional[Callable[[float, str], None]]


class Citense:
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
        self.db = Database(self.settings.db_path)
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
        doc_id = stable_id(fingerprint)
        existing = self.db.get_document(doc_id)
        if existing:
            return existing, False
        file_path = None
        if pdf_bytes:
            fp = self.settings.pdf_dir / f"{doc_id}.pdf"
            fp.write_bytes(pdf_bytes)
            file_path = str(fp)
        chunks = chunk_pages(doc_id, parsed.pages, self.settings.chunk_size, self.settings.chunk_overlap,
                             self.settings.drop_references)
        doc = Document(doc_id=doc_id, title=title or parsed.title, authors=authors or parsed.authors,
                       year=year or parsed.year, source=source, url=url, abstract=parsed.abstract,
                       n_pages=len(parsed.pages), n_chunks=len(chunks), tags=tags or [])
        self.db.upsert_document(doc, file_path=file_path, full_text=PAGE_SEP.join(parsed.pages))
        self.db.replace_chunks(doc_id, chunks)
        if refresh:
            self.retriever.refresh()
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
        data = arxiv_client.download_pdf(paper)
        parsed = load_pdf(data, name=f"{paper.arxiv_id}.pdf")
        return self._add_parsed(parsed, "arxiv", url=paper.abs_url, pdf_bytes=data, refresh=refresh,
                                title=paper.title, year=paper.year, authors=paper.authors)

    def delete_document(self, doc_id: str) -> bool:
        fp = self.db.get_file_path(doc_id)
        ok = self.db.delete_document(doc_id)
        self._report_path(doc_id).unlink(missing_ok=True)
        if fp:
            try:
                Path(fp).unlink(missing_ok=True)
            except OSError:
                pass
        self.retriever.refresh()
        return ok

    def reindex(self, progress: Progress = None) -> int:
        """Re-chunk every document with the current chunking settings and re-embed."""
        docs = self.db.list_documents()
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
    def ask(self, question: str, doc_ids=None, year_range=None, history=None, log_history: bool = True,
            **overrides) -> GroundedAnswer:
        ans = self.pipeline.ask(question, doc_ids=doc_ids, year_range=year_range, history=history, **overrides)
        if log_history and ans.status != "error":
            self.db.log_answer(ans)
        return ans

    def ask_stream(self, question: str, doc_ids=None, year_range=None, history=None,
                   **overrides) -> Iterator[Union[str, GroundedAnswer]]:
        for item in self.pipeline.ask_stream(question, doc_ids=doc_ids, year_range=year_range, history=history,
                                             **overrides):
            if isinstance(item, GroundedAnswer) and item.status != "error":
                self.db.log_answer(item)
            yield item

    # ------------------------------------------------------------------ multi-agent literature review
    def literature_review(self, topic: str, doc_ids=None, year_range=None, max_sections: int = 4,
                          max_rounds: int = 2, progress=None, save: bool = True):
        """Run the LangGraph planner -> retriever -> writer -> fact-checker -> composer agents."""
        from .agents.review import LiteratureReviewAgents

        agents = LiteratureReviewAgents(self.pipeline, max_sections=max_sections, max_rounds=max_rounds,
                                        progress=progress)
        review = agents.run(topic, doc_ids=doc_ids, year_range=year_range)
        if save:
            out_dir = self.settings.workspace / "reviews"
            out_dir.mkdir(parents=True, exist_ok=True)
            import re as _re
            from datetime import datetime as _dt

            slug = _re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")[:60] or "review"
            (out_dir / f"{_dt.now():%Y%m%d-%H%M%S}_{slug}.md").write_text(review.report_markdown, encoding="utf-8")
        return review

    # ------------------------------------------------------------------ paper reports & comparisons (agents)
    def _report_path(self, doc_id: str) -> Path:
        safe = "".join(ch for ch in doc_id if ch.isalnum() or ch in "-_")[:80] or "paper"
        return self.settings.workspace / "reports" / f"{safe}.json"

    def cached_report(self, doc_id: str):
        from .schemas import PaperReport

        p = self._report_path(doc_id)
        if p.exists():
            try:
                return PaperReport.model_validate_json(p.read_text(encoding="utf-8"))
            except ValueError:
                p.unlink(missing_ok=True)
        return None

    def paper_report(self, doc_id: str, refresh: bool = False, progress=None, max_rounds: int = 2):
        """Structured, fact-checked report on one paper (cached on disk; ``refresh`` regenerates it)."""
        from .agents.paper_intel import PaperReportAgents

        if not refresh and (cached := self.cached_report(doc_id)) is not None:
            return cached
        report = PaperReportAgents(self, self.pipeline, max_rounds=max_rounds, use_llm_extraction=self.ai_connected,
                                   progress=progress).run(doc_id)
        p = self._report_path(doc_id)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(report.model_dump_json(), encoding="utf-8")
        return report

    def compare_papers(self, doc_ids: list[str], progress=None, max_rounds: int = 2):
        """Side-by-side, fact-checked comparison of 2-6 papers by the comparison agents."""
        from .agents.paper_intel import PaperComparisonAgents

        return PaperComparisonAgents(self, self.pipeline, max_rounds=max_rounds,
                                     use_llm_extraction=self.ai_connected, progress=progress).run(doc_ids)

    def list_reviews(self) -> list[Path]:
        d = self.settings.workspace / "reviews"
        return sorted(d.glob("*.md"), reverse=True) if d.exists() else []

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
        docs = self.db.list_documents()
        done = {e.doc_id for e in self.db.list_extractions()} if only_missing else set()
        todo = [d for d in docs if d.doc_id not in done]
        out = []
        for i, d in enumerate(todo):
            out.append(self.extract(d.doc_id, use_llm=use_llm))
            if progress:
                progress((i + 1) / len(todo), d.title)
        return out

    def documents(self) -> list[Document]:
        return self.db.list_documents()

    def results_df(self) -> pd.DataFrame:
        docs = {d.doc_id: d for d in self.db.list_documents()}
        return results_frame(self.db.list_extractions(), docs)

    def studies_df(self) -> pd.DataFrame:
        docs = {d.doc_id: d for d in self.db.list_documents()}
        return studies_frame(self.db.list_extractions(), docs)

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
