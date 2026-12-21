"""Supabase-backed read model for the agents.

The agents (paper reports, comparisons) were written against the local ``Database``; :class:`CloudStore` offers the
same handful of methods over Supabase so they run unchanged. Every call uses the signed-in person's token, so row
level security decides what is visible: their own papers plus the public demo library.
"""
from __future__ import annotations

import logging
import threading
from typing import Optional

import numpy as np

from ..schemas import Chunk, Document, PaperExtraction
from .supabase import Supabase, SupabaseError, parse_vector

log = logging.getLogger(__name__)

PAPER_COLUMNS = ("id,owner,project_id,title,authors,year,venue,abstract,source,arxiv_id,doi,s2_id,url,pdf_path,"
                 "n_pages,n_chunks,keywords,status,error,is_public,created_at")


def paper_to_document(row: dict) -> Document:
    return Document(doc_id=str(row["id"]), title=row.get("title") or "Untitled paper", authors=row.get("authors") or [],
                    year=row.get("year"), source=row.get("source") or "upload", url=row.get("url"),
                    abstract=row.get("abstract"), n_pages=row.get("n_pages") or 0, n_chunks=row.get("n_chunks") or 0,
                    added_at=str(row.get("created_at") or ""), tags=row.get("keywords") or [])


def row_to_chunk(row: dict) -> Chunk:
    return Chunk(chunk_id=row["id"], doc_id=str(row["paper_id"]), index=row.get("idx", 0), text=row["text"],
                 page=row.get("page") or 1, section=row.get("section") or "")


class CloudStore:
    """The subset of ``citense.store.Database`` the agents use, with a small per-request cache."""

    def __init__(self, db: Supabase, admin: Optional[Supabase] = None):
        self.db = db
        self.admin = admin  # service-role client, only for shared demo results
        self._lock = threading.Lock()
        self._papers: dict[str, Optional[dict]] = {}
        self._documents: dict[str, Document] = {}
        self._texts: dict[str, str] = {}
        self._chunks: dict[str, list[Chunk]] = {}
        self._extractions: dict[str, Optional[PaperExtraction]] = {}

    # ------------------------------------------------------------------ papers
    def paper(self, paper_id: str) -> Optional[dict]:
        with self._lock:
            if paper_id in self._papers:
                return self._papers[paper_id]
        try:
            row = self.db.select_one("papers", PAPER_COLUMNS, [("id", "eq", paper_id)])
        except SupabaseError as e:
            if e.status in (400, 404):  # malformed id
                row = None
            else:
                raise
        with self._lock:
            self._papers[paper_id] = row
        return row

    def remember(self, row: dict) -> None:
        with self._lock:
            self._papers[str(row["id"])] = row

    def papers(self, paper_ids: list[str]) -> dict[str, dict]:
        missing = [p for p in paper_ids if p not in self._papers]
        if missing:
            rows = self.db.select("papers", PAPER_COLUMNS, [("id", "in", missing)])
            with self._lock:
                for p in missing:
                    self._papers[p] = None
                for r in rows:
                    self._papers[str(r["id"])] = r
        return {p: self._papers[p] for p in paper_ids if self._papers.get(p)}

    def get_document(self, doc_id: str) -> Optional[Document]:
        row = self.paper(doc_id)
        return paper_to_document(row) if row else None

    def remember_documents(self, rows: list[dict]) -> list[str]:
        # A title/year projection must never satisfy a request for a complete paper.
        docs = {str(r["id"]): paper_to_document(r) for r in rows}
        with self._lock:
            self._documents.update(docs)
        return list(docs)

    def documents_for(self, doc_ids: list[str]) -> dict[str, Document]:
        ids = list(doc_ids)
        with self._lock:
            docs = {p: self._documents[p] for p in ids if p in self._documents}
        missing = self.papers([p for p in ids if p not in docs])
        docs.update({p: paper_to_document(r) for p, r in missing.items()})
        return {p: docs[p] for p in ids if p in docs}

    def get_full_text(self, doc_id: str) -> str:
        with self._lock:
            if doc_id in self._texts:
                return self._texts[doc_id]
        row = self.db.select_one("papers", "pages", [("id", "eq", doc_id)])
        text = "\n\n".join((row or {}).get("pages") or [])
        with self._lock:
            self._texts[doc_id] = text
        return text

    # ------------------------------------------------------------------ chunks
    def list_chunks(self, doc_id: Optional[str] = None, doc_ids: Optional[list[str]] = None) -> list[Chunk]:
        ids = [doc_id] if doc_id else list(doc_ids or [])
        out: list[Chunk] = []
        for d in ids:
            with self._lock:
                cached = self._chunks.get(d)
            if cached is None:
                rows = self.db.select("chunks", "id,paper_id,idx,page,section,text", [("paper_id", "eq", d)],
                                      order="idx.asc", limit=5000)
                cached = [row_to_chunk(r) for r in rows]
                with self._lock:
                    self._chunks[d] = cached
            out.extend(cached)
        return out

    def load_embeddings(self, model: str = "", doc_ids: Optional[list[str]] = None) -> tuple[list[str], np.ndarray]:
        """Chunk ids and their (normalised) vectors for the given papers - used for paper-to-paper similarity."""
        if not doc_ids:
            return [], np.zeros((0, 0), dtype=np.float32)
        ids, vecs = [], []
        for d in doc_ids:
            rows = self.db.select("chunks", "id,embedding", [("paper_id", "eq", d), ("embedding", "not.is", None)],
                                  order="idx.asc", limit=5000)
            for r in rows:
                v = parse_vector(r.get("embedding"))
                if v:
                    ids.append(r["id"])
                    vecs.append(v)
        if not vecs:
            return [], np.zeros((0, 0), dtype=np.float32)
        mat = np.asarray(vecs, dtype=np.float32)
        return ids, mat / np.maximum(np.linalg.norm(mat, axis=1, keepdims=True), 1e-9)

    # ------------------------------------------------------------------ extractions
    def get_extraction(self, doc_id: str) -> Optional[PaperExtraction]:
        with self._lock:
            if doc_id in self._extractions:
                return self._extractions[doc_id]
        row = self.db.select_one("extractions", "data", [("paper_id", "eq", doc_id)])
        ex = None
        if row and row.get("data"):
            try:
                ex = PaperExtraction.model_validate(row["data"])
            except ValueError:
                ex = None
        with self._lock:
            self._extractions[doc_id] = ex
        return ex

    def save_extraction(self, ex: PaperExtraction) -> None:
        with self._lock:
            self._extractions[ex.doc_id] = ex
        row = self.paper(ex.doc_id) or {}
        data = ex.model_dump(mode="json")
        try:
            if row.get("is_public"):  # demo papers: only the service role may save shared results
                if self.admin is not None:
                    self.admin.insert("extractions", {"paper_id": ex.doc_id, "owner": None, "data": data},
                                      upsert=True, on_conflict="paper_id", returning=False)
            else:
                self.db.insert("extractions", {"paper_id": ex.doc_id, "owner": row.get("owner"), "data": data},
                               upsert=True, on_conflict="paper_id", returning=False)
        except SupabaseError as e:  # caching is best-effort; the result is still returned
            log.warning("Could not save extraction")
