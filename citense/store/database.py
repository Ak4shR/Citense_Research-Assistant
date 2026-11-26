"""SQLite persistence for documents, chunks, embeddings, extractions and Q&A history.

SQLite ships with Python, needs no server, and a single ``citense.db`` file is easy to
back up or delete. Embeddings are stored as float32 blobs keyed by chunk id, so the
in-memory vector index can be rebuilt at start-up and deleting a document is trivial.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

import numpy as np

from ..schemas import Chunk, Document, GroundedAnswer, PaperExtraction, utcnow

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS documents (
    doc_id     TEXT PRIMARY KEY,
    title      TEXT NOT NULL,
    authors    TEXT DEFAULT '[]',
    year       INTEGER,
    source     TEXT,
    url        TEXT,
    abstract   TEXT,
    n_pages    INTEGER DEFAULT 0,
    n_chunks   INTEGER DEFAULT 0,
    added_at   TEXT,
    tags       TEXT DEFAULT '[]',
    file_path  TEXT,
    full_text  TEXT
);
CREATE TABLE IF NOT EXISTS chunks (
    chunk_id TEXT PRIMARY KEY,
    doc_id   TEXT NOT NULL REFERENCES documents(doc_id) ON DELETE CASCADE,
    idx      INTEGER NOT NULL,
    text     TEXT NOT NULL,
    page     INTEGER DEFAULT 1,
    section  TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_chunks_doc ON chunks(doc_id);
CREATE TABLE IF NOT EXISTS embeddings (
    chunk_id TEXT PRIMARY KEY REFERENCES chunks(chunk_id) ON DELETE CASCADE,
    model    TEXT NOT NULL,
    dim      INTEGER NOT NULL,
    vec      BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS extractions (
    doc_id     TEXT PRIMARY KEY REFERENCES documents(doc_id) ON DELETE CASCADE,
    data       TEXT NOT NULL,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS qa_history (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    question   TEXT NOT NULL,
    answer     TEXT NOT NULL,
    status     TEXT,
    faithfulness REAL,
    rating     INTEGER,
    created_at TEXT
);
"""


class Database:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        with self.connect() as con:
            con.executescript(SCHEMA)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            con = sqlite3.connect(self.path, timeout=30)
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA foreign_keys = ON")
            try:
                yield con
                con.commit()
            finally:
                con.close()

    # ------------------------------------------------------------------ documents
    def upsert_document(self, doc: Document, file_path: Optional[str] = None, full_text: str = "") -> None:
        with self.connect() as con:
            con.execute(
                """INSERT INTO documents (doc_id,title,authors,year,source,url,abstract,n_pages,n_chunks,added_at,tags,file_path,full_text)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(doc_id) DO UPDATE SET title=excluded.title, authors=excluded.authors, year=excluded.year,
                     source=excluded.source, url=excluded.url, abstract=excluded.abstract, n_pages=excluded.n_pages,
                     n_chunks=excluded.n_chunks, tags=excluded.tags,
                     file_path=COALESCE(excluded.file_path, documents.file_path),
                     full_text=CASE WHEN excluded.full_text != '' THEN excluded.full_text ELSE documents.full_text END""",
                (doc.doc_id, doc.title, json.dumps(doc.authors), doc.year, doc.source, doc.url, doc.abstract,
                 doc.n_pages, doc.n_chunks, doc.added_at, json.dumps(doc.tags), file_path, full_text),
            )

    @staticmethod
    def _row_to_doc(r: sqlite3.Row) -> Document:
        return Document(
            doc_id=r["doc_id"], title=r["title"], authors=json.loads(r["authors"] or "[]"), year=r["year"],
            source=r["source"] or "upload", url=r["url"], abstract=r["abstract"], n_pages=r["n_pages"] or 0,
            n_chunks=r["n_chunks"] or 0, added_at=r["added_at"] or utcnow(), tags=json.loads(r["tags"] or "[]"),
        )

    def get_document(self, doc_id: str) -> Optional[Document]:
        with self.connect() as con:
            r = con.execute("SELECT * FROM documents WHERE doc_id=?", (doc_id,)).fetchone()
        return self._row_to_doc(r) if r else None

    def list_documents(self) -> list[Document]:
        with self.connect() as con:
            rows = con.execute("SELECT * FROM documents ORDER BY added_at DESC, title").fetchall()
        return [self._row_to_doc(r) for r in rows]

    def get_full_text(self, doc_id: str) -> str:
        with self.connect() as con:
            r = con.execute("SELECT full_text FROM documents WHERE doc_id=?", (doc_id,)).fetchone()
        return (r["full_text"] or "") if r else ""

    def get_file_path(self, doc_id: str) -> Optional[str]:
        with self.connect() as con:
            r = con.execute("SELECT file_path FROM documents WHERE doc_id=?", (doc_id,)).fetchone()
        return r["file_path"] if r else None

    def delete_document(self, doc_id: str) -> bool:
        with self.connect() as con:
            cur = con.execute("DELETE FROM documents WHERE doc_id=?", (doc_id,))
            return cur.rowcount > 0

    def update_tags(self, doc_id: str, tags: list[str]) -> None:
        with self.connect() as con:
            con.execute("UPDATE documents SET tags=? WHERE doc_id=?", (json.dumps(tags), doc_id))

    # ------------------------------------------------------------------ chunks
    def replace_chunks(self, doc_id: str, chunks: list[Chunk]) -> None:
        with self.connect() as con:
            con.execute("DELETE FROM chunks WHERE doc_id=?", (doc_id,))
            con.executemany(
                "INSERT INTO chunks (chunk_id,doc_id,idx,text,page,section) VALUES (?,?,?,?,?,?)",
                [(c.chunk_id, c.doc_id, c.index, c.text, c.page, c.section) for c in chunks],
            )
            con.execute("UPDATE documents SET n_chunks=? WHERE doc_id=?", (len(chunks), doc_id))

    def list_chunks(self, doc_id: Optional[str] = None) -> list[Chunk]:
        q = "SELECT * FROM chunks" + (" WHERE doc_id=?" if doc_id else "") + " ORDER BY doc_id, idx"
        with self.connect() as con:
            rows = con.execute(q, (doc_id,) if doc_id else ()).fetchall()
        return [Chunk(chunk_id=r["chunk_id"], doc_id=r["doc_id"], index=r["idx"], text=r["text"],
                      page=r["page"], section=r["section"] or "") for r in rows]

    def count_chunks(self) -> int:
        with self.connect() as con:
            return con.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]

    # ------------------------------------------------------------------ embeddings
    def save_embeddings(self, chunk_ids: list[str], vectors: np.ndarray, model: str) -> None:
        vectors = np.asarray(vectors, dtype=np.float32)
        with self.connect() as con:
            con.executemany(
                "INSERT OR REPLACE INTO embeddings (chunk_id, model, dim, vec) VALUES (?,?,?,?)",
                [(cid, model, int(vectors.shape[1]), vectors[i].tobytes()) for i, cid in enumerate(chunk_ids)],
            )

    def load_embeddings(self, model: str) -> tuple[list[str], np.ndarray]:
        with self.connect() as con:
            rows = con.execute(
                "SELECT e.chunk_id, e.dim, e.vec FROM embeddings e JOIN chunks c ON c.chunk_id=e.chunk_id "
                "WHERE e.model=? ORDER BY c.doc_id, c.idx", (model,)
            ).fetchall()
        if not rows:
            return [], np.zeros((0, 0), dtype=np.float32)
        ids = [r["chunk_id"] for r in rows]
        mat = np.vstack([np.frombuffer(r["vec"], dtype=np.float32) for r in rows])
        return ids, mat

    def chunks_missing_embeddings(self, model: str) -> list[Chunk]:
        with self.connect() as con:
            rows = con.execute(
                "SELECT c.* FROM chunks c LEFT JOIN embeddings e ON e.chunk_id=c.chunk_id AND e.model=? "
                "WHERE e.chunk_id IS NULL ORDER BY c.doc_id, c.idx", (model,)
            ).fetchall()
        return [Chunk(chunk_id=r["chunk_id"], doc_id=r["doc_id"], index=r["idx"], text=r["text"],
                      page=r["page"], section=r["section"] or "") for r in rows]

    # ------------------------------------------------------------------ extractions
    def save_extraction(self, ex: PaperExtraction) -> None:
        with self.connect() as con:
            con.execute(
                "INSERT OR REPLACE INTO extractions (doc_id, data, created_at) VALUES (?,?,?)",
                (ex.doc_id, ex.model_dump_json(), ex.created_at),
            )

    def get_extraction(self, doc_id: str) -> Optional[PaperExtraction]:
        with self.connect() as con:
            r = con.execute("SELECT data FROM extractions WHERE doc_id=?", (doc_id,)).fetchone()
        return PaperExtraction.model_validate_json(r["data"]) if r else None

    def list_extractions(self) -> list[PaperExtraction]:
        with self.connect() as con:
            rows = con.execute("SELECT data FROM extractions").fetchall()
        return [PaperExtraction.model_validate_json(r["data"]) for r in rows]

    # ------------------------------------------------------------------ history
    def log_answer(self, ans: GroundedAnswer) -> int:
        slim = ans.model_dump(mode="json", exclude={"contexts"})
        with self.connect() as con:
            cur = con.execute(
                "INSERT INTO qa_history (question, answer, status, faithfulness, created_at) VALUES (?,?,?,?,?)",
                (ans.question, json.dumps(slim), ans.status, ans.faithfulness, utcnow()),
            )
            return int(cur.lastrowid)

    def rate_answer(self, qa_id: int, rating: int) -> None:
        with self.connect() as con:
            con.execute("UPDATE qa_history SET rating=? WHERE id=?", (rating, qa_id))

    def list_history(self, limit: int = 100) -> list[dict]:
        with self.connect() as con:
            rows = con.execute("SELECT * FROM qa_history ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------ stats
    def stats(self) -> dict[str, int]:
        with self.connect() as con:
            return {
                "documents": con.execute("SELECT COUNT(*) FROM documents").fetchone()[0],
                "chunks": con.execute("SELECT COUNT(*) FROM chunks").fetchone()[0],
                "extractions": con.execute("SELECT COUNT(*) FROM extractions").fetchone()[0],
                "questions": con.execute("SELECT COUNT(*) FROM qa_history").fetchone()[0],
            }
