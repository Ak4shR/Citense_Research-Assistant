"""Persistence for documents, files, chunks, embeddings, extractions, saved results and Q&A history.

Two interchangeable backends behind one small API:

* **Postgres** (``CITENSE_DATABASE_URL=postgresql://...``) - a free managed database such as Supabase or
  Neon. Everything the app keeps lives there - uploaded PDFs included - so the web app has no dependence on
  the host's disk and survives restarts and redeploys.
* **SQLite** (default) - a single file, for local use and tests.

Every document has an ``owner`` ('' = the shared library, otherwise a visitor's session id) and an optional
``expires_at``; :meth:`Database.purge_expired` removes temporary uploads (and everything derived from them).
Embeddings are stored as float32 blobs, so the in-memory vector index is rebuilt from the database at start-up.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator, Optional, Union

import numpy as np

from ..schemas import Chunk, Document, GroundedAnswer, PaperExtraction, utcnow

log = logging.getLogger(__name__)

# Portable DDL: {blob} and {serial} are filled per dialect.
_TABLES = [
    """CREATE TABLE IF NOT EXISTS documents (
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
        full_text  TEXT,
        owner      TEXT DEFAULT '',
        expires_at TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS chunks (
        chunk_id TEXT PRIMARY KEY,
        doc_id   TEXT NOT NULL REFERENCES documents(doc_id) ON DELETE CASCADE,
        idx      INTEGER NOT NULL,
        text     TEXT NOT NULL,
        page     INTEGER DEFAULT 1,
        section  TEXT DEFAULT ''
    )""",
    "CREATE INDEX IF NOT EXISTS ix_chunks_doc ON chunks(doc_id)",
    """CREATE TABLE IF NOT EXISTS embeddings (
        chunk_id TEXT PRIMARY KEY REFERENCES chunks(chunk_id) ON DELETE CASCADE,
        model    TEXT NOT NULL,
        dim      INTEGER NOT NULL,
        vec      {blob} NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS files (
        doc_id   TEXT PRIMARY KEY REFERENCES documents(doc_id) ON DELETE CASCADE,
        filename TEXT NOT NULL,
        mime     TEXT DEFAULT 'application/pdf',
        size     INTEGER DEFAULT 0,
        data     {blob} NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS extractions (
        doc_id     TEXT PRIMARY KEY REFERENCES documents(doc_id) ON DELETE CASCADE,
        data       TEXT NOT NULL,
        created_at TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS artifacts (
        kind       TEXT NOT NULL,
        key        TEXT NOT NULL,
        owner      TEXT DEFAULT '',
        title      TEXT DEFAULT '',
        data       TEXT NOT NULL,
        created_at TEXT,
        expires_at TEXT,
        PRIMARY KEY (kind, key)
    )""",
    """CREATE TABLE IF NOT EXISTS qa_history (
        id           {serial},
        question     TEXT NOT NULL,
        answer       TEXT NOT NULL,
        status       TEXT,
        faithfulness REAL,
        rating       INTEGER,
        created_at   TEXT,
        owner        TEXT DEFAULT ''
    )""",
    "CREATE INDEX IF NOT EXISTS ix_documents_owner ON documents(owner)",
    "CREATE INDEX IF NOT EXISTS ix_artifacts_owner ON artifacts(kind, owner)",
]
# Columns added after the first release: (table, column, type). Applied to older databases on start-up.
_MIGRATIONS = [("documents", "owner", "TEXT DEFAULT ''"), ("documents", "expires_at", "TEXT"),
               ("qa_history", "owner", "TEXT DEFAULT ''")]


def is_database_url(target: Any) -> bool:
    return isinstance(target, str) and target.split("://", 1)[0].lower() in ("postgres", "postgresql")


def redact_url(url: str) -> str:
    """postgresql://user:secret@host/db -> postgresql://user:***@host/db (for logs and the UI)."""
    if "@" in url and "://" in url:
        scheme, rest = url.split("://", 1)
        creds, host = rest.rsplit("@", 1)
        user = creds.split(":", 1)[0]
        return f"{scheme}://{user}:***@{host}"
    return url


def expiry_from_now(hours: float) -> Optional[str]:
    if not hours or hours <= 0:
        return None
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat(timespec="seconds")


class _Conn:
    """Uniform ``execute`` over sqlite3 / psycopg: '?' placeholders, rows readable by column name."""

    def __init__(self, raw, dialect: str):
        self.raw, self.dialect = raw, dialect

    def _sql(self, sql: str) -> str:
        return sql.replace("?", "%s") if self.dialect == "postgres" else sql

    def execute(self, sql: str, params: Iterable[Any] = ()):
        return self.raw.execute(self._sql(sql), tuple(params))

    def executemany(self, sql: str, rows: list[tuple]) -> None:
        if not rows:
            return
        if self.dialect == "postgres":
            with self.raw.cursor() as cur:
                cur.executemany(self._sql(sql), rows)
        else:
            self.raw.executemany(sql, rows)

    def scalar(self, sql: str, params: Iterable[Any] = ()) -> Any:
        row = self.execute(sql, params).fetchone()
        if row is None:
            return None
        return row[0] if self.dialect == "sqlite" else next(iter(row.values()))


class Database:
    """``Database(path)`` for SQLite or ``Database("postgresql://...")`` for Postgres."""

    def __init__(self, target: Union[Path, str]):
        self._lock = threading.RLock()
        self._pg = None
        if is_database_url(target):
            try:
                import psycopg  # noqa: F401
            except ImportError as e:  # pragma: no cover - depends on environment
                raise RuntimeError("CITENSE_DATABASE_URL is set but psycopg is not installed: "
                                   "pip install 'psycopg[binary]'") from e
            self.dialect, self.url, self.path = "postgres", str(target), None
        else:
            if isinstance(target, str) and target.startswith("sqlite:///"):
                target = target[len("sqlite:///"):]
            self.dialect, self.url = "sqlite", ""
            self.path = Path(target)
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @property
    def location(self) -> str:
        """Human-readable backend description that never contains a password or a local path."""
        if self.dialect == "postgres":
            host = self.url.rsplit("@", 1)[-1].split("/", 1)[0].split("?", 1)[0]
            return f"Postgres ({host.split(':')[0]})"
        return "SQLite"

    # ------------------------------------------------------------------ connections
    def _pg_connect(self):
        import psycopg
        from psycopg.rows import dict_row

        return psycopg.connect(self.url, row_factory=dict_row, connect_timeout=15, autocommit=False)

    @contextmanager
    def connect(self) -> Iterator[_Conn]:
        with self._lock:
            if self.dialect == "sqlite":
                raw = sqlite3.connect(self.path, timeout=30)
                raw.row_factory = sqlite3.Row
                raw.execute("PRAGMA foreign_keys = ON")
                try:
                    yield _Conn(raw, "sqlite")
                    raw.commit()
                finally:
                    raw.close()
                return
            # Postgres: one long-lived connection, re-opened if the server dropped it
            if self._pg is None or self._pg.closed or getattr(self._pg, "broken", False):
                self._pg = self._pg_connect()
            try:
                yield _Conn(self._pg, "postgres")
                self._pg.commit()
            except Exception:
                try:
                    self._pg.rollback()
                except Exception:  # pragma: no cover - connection already gone
                    self._pg = None
                raise

    def close(self) -> None:
        with self._lock:
            if self._pg is not None:
                try:
                    self._pg.close()
                finally:
                    self._pg = None

    def _init_schema(self) -> None:
        blob, serial = ("BYTEA", "SERIAL PRIMARY KEY") if self.dialect == "postgres" \
            else ("BLOB", "INTEGER PRIMARY KEY AUTOINCREMENT")
        with self.connect() as con:
            for ddl in _TABLES:
                if "ix_documents_owner" in ddl or "ix_artifacts_owner" in ddl:
                    continue  # after migrations (older databases lack the column)
                con.execute(ddl.format(blob=blob, serial=serial))
            for table, col, typ in _MIGRATIONS:
                if self.dialect == "postgres":
                    con.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {typ}")
                else:
                    cols = {r["name"] for r in con.execute(f"PRAGMA table_info({table})").fetchall()}
                    if col not in cols:
                        con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
            con.execute("CREATE INDEX IF NOT EXISTS ix_documents_owner ON documents(owner)")
            con.execute("CREATE INDEX IF NOT EXISTS ix_artifacts_owner ON artifacts(kind, owner)")

    @staticmethod
    def _owner_clause(owners: Optional[Iterable[str]], column: str = "owner") -> tuple[str, list]:
        """SQL fragment restricting rows to the given owners (None = no restriction)."""
        if owners is None:
            return "", []
        owners = list(dict.fromkeys(owners))
        if not owners:
            return " AND 1=0", []
        return f" AND COALESCE({column}, '') IN ({','.join('?' * len(owners))})", owners

    # ------------------------------------------------------------------ documents
    def upsert_document(self, doc: Document, file_path: Optional[str] = None, full_text: str = "",
                        owner: str = "", expires_at: Optional[str] = None) -> None:
        with self.connect() as con:
            con.execute(
                """INSERT INTO documents (doc_id,title,authors,year,source,url,abstract,n_pages,n_chunks,added_at,tags,
                                          file_path,full_text,owner,expires_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(doc_id) DO UPDATE SET title=excluded.title, authors=excluded.authors, year=excluded.year,
                     source=excluded.source, url=excluded.url, abstract=excluded.abstract, n_pages=excluded.n_pages,
                     n_chunks=excluded.n_chunks, tags=excluded.tags,
                     file_path=COALESCE(excluded.file_path, documents.file_path),
                     full_text=CASE WHEN excluded.full_text != '' THEN excluded.full_text ELSE documents.full_text END,
                     expires_at=excluded.expires_at""",
                (doc.doc_id, doc.title, json.dumps(doc.authors), doc.year, doc.source, doc.url, doc.abstract,
                 doc.n_pages, doc.n_chunks, doc.added_at, json.dumps(doc.tags), file_path, full_text, owner or "",
                 expires_at),
            )

    @staticmethod
    def _row_to_doc(r) -> Document:
        return Document(
            doc_id=r["doc_id"], title=r["title"], authors=json.loads(r["authors"] or "[]"), year=r["year"],
            source=r["source"] or "upload", url=r["url"], abstract=r["abstract"], n_pages=r["n_pages"] or 0,
            n_chunks=r["n_chunks"] or 0, added_at=r["added_at"] or utcnow(), tags=json.loads(r["tags"] or "[]"),
        )

    _DOC_COLS = "doc_id,title,authors,year,source,url,abstract,n_pages,n_chunks,added_at,tags"

    def get_document(self, doc_id: str) -> Optional[Document]:
        with self.connect() as con:
            r = con.execute(f"SELECT {self._DOC_COLS} FROM documents WHERE doc_id=?", (doc_id,)).fetchone()
        return self._row_to_doc(r) if r else None

    def document_owner(self, doc_id: str) -> Optional[str]:
        with self.connect() as con:
            r = con.execute("SELECT owner FROM documents WHERE doc_id=?", (doc_id,)).fetchone()
        return (r["owner"] or "") if r else None

    def list_documents(self, owners: Optional[Iterable[str]] = None) -> list[Document]:
        where, params = self._owner_clause(owners)
        with self.connect() as con:
            rows = con.execute(f"SELECT {self._DOC_COLS} FROM documents WHERE 1=1{where} "
                               "ORDER BY added_at DESC, title", params).fetchall()
        return [self._row_to_doc(r) for r in rows]

    def count_documents(self, owners: Optional[Iterable[str]] = None) -> int:
        where, params = self._owner_clause(owners)
        with self.connect() as con:
            return int(con.scalar(f"SELECT COUNT(*) AS n FROM documents WHERE 1=1{where}", params) or 0)

    def get_full_text(self, doc_id: str) -> str:
        with self.connect() as con:
            r = con.execute("SELECT full_text FROM documents WHERE doc_id=?", (doc_id,)).fetchone()
        return (r["full_text"] or "") if r else ""

    def find_by_url(self, url: str, owners: Optional[Iterable[str]] = None) -> Optional[Document]:
        where, params = self._owner_clause(owners)
        with self.connect() as con:
            r = con.execute(f"SELECT {self._DOC_COLS} FROM documents WHERE url=?{where} ORDER BY owner LIMIT 1",
                            [url, *params]).fetchone()
        return self._row_to_doc(r) if r else None

    def get_file_path(self, doc_id: str) -> Optional[str]:
        """Legacy on-disk location of a PDF (older databases). New uploads are stored with :meth:`save_file`."""
        with self.connect() as con:
            r = con.execute("SELECT file_path FROM documents WHERE doc_id=?", (doc_id,)).fetchone()
        return r["file_path"] if r else None

    def delete_document(self, doc_id: str) -> bool:
        with self.connect() as con:
            con.execute("DELETE FROM artifacts WHERE kind='report' AND key=?", (doc_id,))
            cur = con.execute("DELETE FROM documents WHERE doc_id=?", (doc_id,))
            return (cur.rowcount or 0) > 0

    def update_tags(self, doc_id: str, tags: list[str]) -> None:
        with self.connect() as con:
            con.execute("UPDATE documents SET tags=? WHERE doc_id=?", (json.dumps(tags), doc_id))

    def purge_expired(self, now: Optional[str] = None) -> list[str]:
        """Delete temporary documents (and their files, chunks, reports) and saved results past their expiry."""
        now = now or datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self.connect() as con:
            ids = [r["doc_id"] for r in con.execute(
                "SELECT doc_id FROM documents WHERE expires_at IS NOT NULL AND expires_at < ?", (now,)).fetchall()]
            for d in ids:
                con.execute("DELETE FROM artifacts WHERE kind='report' AND key=?", (d,))
                con.execute("DELETE FROM documents WHERE doc_id=?", (d,))
            con.execute("DELETE FROM artifacts WHERE expires_at IS NOT NULL AND expires_at < ?", (now,))
        return ids

    # ------------------------------------------------------------------ original files (PDF bytes)
    def save_file(self, doc_id: str, filename: str, data: bytes, mime: str = "application/pdf") -> None:
        with self.connect() as con:
            con.execute("""INSERT INTO files (doc_id, filename, mime, size, data) VALUES (?,?,?,?,?)
                           ON CONFLICT(doc_id) DO UPDATE SET filename=excluded.filename, mime=excluded.mime,
                             size=excluded.size, data=excluded.data""",
                        (doc_id, filename, mime, len(data), bytes(data)))

    def get_file(self, doc_id: str) -> Optional[tuple[str, bytes]]:
        """(filename, bytes) of the original upload, from the database or a legacy on-disk copy."""
        with self.connect() as con:
            r = con.execute("SELECT filename, data FROM files WHERE doc_id=?", (doc_id,)).fetchone()
        if r:
            return r["filename"], bytes(r["data"])
        fp = self.get_file_path(doc_id)
        if fp:
            try:
                return Path(fp).name, Path(fp).read_bytes()
            except OSError:
                return None
        return None

    # ------------------------------------------------------------------ chunks
    def replace_chunks(self, doc_id: str, chunks: list[Chunk]) -> None:
        with self.connect() as con:
            con.execute("DELETE FROM chunks WHERE doc_id=?", (doc_id,))
            con.executemany(
                "INSERT INTO chunks (chunk_id,doc_id,idx,text,page,section) VALUES (?,?,?,?,?,?)",
                [(c.chunk_id, c.doc_id, c.index, c.text, c.page, c.section) for c in chunks],
            )
            con.execute("UPDATE documents SET n_chunks=? WHERE doc_id=?", (len(chunks), doc_id))

    @staticmethod
    def _row_to_chunk(r) -> Chunk:
        return Chunk(chunk_id=r["chunk_id"], doc_id=r["doc_id"], index=r["idx"], text=r["text"],
                     page=r["page"], section=r["section"] or "")

    def list_chunks(self, doc_id: Optional[str] = None, doc_ids: Optional[list[str]] = None) -> list[Chunk]:
        ids = [doc_id] if doc_id else list(doc_ids or [])
        if doc_ids is not None and not ids:
            return []
        where = f" WHERE doc_id IN ({','.join('?' * len(ids))})" if ids else ""
        with self.connect() as con:
            rows = con.execute("SELECT chunk_id,doc_id,idx,text,page,section FROM chunks" + where +
                               " ORDER BY doc_id, idx", ids).fetchall()
        return [self._row_to_chunk(r) for r in rows]

    def count_chunks(self, owners: Optional[Iterable[str]] = None) -> int:
        where, params = self._owner_clause(owners, "d.owner")
        with self.connect() as con:
            return int(con.scalar("SELECT COUNT(*) AS n FROM chunks c JOIN documents d ON d.doc_id=c.doc_id "
                                  f"WHERE 1=1{where}", params) or 0)

    # ------------------------------------------------------------------ embeddings
    def save_embeddings(self, chunk_ids: list[str], vectors: np.ndarray, model: str) -> None:
        vectors = np.asarray(vectors, dtype=np.float32)
        with self.connect() as con:
            con.executemany(
                """INSERT INTO embeddings (chunk_id, model, dim, vec) VALUES (?,?,?,?)
                   ON CONFLICT(chunk_id) DO UPDATE SET model=excluded.model, dim=excluded.dim, vec=excluded.vec""",
                [(cid, model, int(vectors.shape[1]), vectors[i].tobytes()) for i, cid in enumerate(chunk_ids)],
            )

    def load_embeddings(self, model: str, doc_ids: Optional[list[str]] = None) -> tuple[list[str], np.ndarray]:
        if doc_ids is not None and not doc_ids:
            return [], np.zeros((0, 0), dtype=np.float32)
        extra = f" AND c.doc_id IN ({','.join('?' * len(doc_ids))})" if doc_ids else ""
        with self.connect() as con:
            rows = con.execute(
                "SELECT e.chunk_id, e.dim, e.vec FROM embeddings e JOIN chunks c ON c.chunk_id=e.chunk_id "
                f"WHERE e.model=?{extra} ORDER BY c.doc_id, c.idx", [model, *(doc_ids or [])]
            ).fetchall()
        if not rows:
            return [], np.zeros((0, 0), dtype=np.float32)
        ids = [r["chunk_id"] for r in rows]
        mat = np.vstack([np.frombuffer(bytes(r["vec"]), dtype=np.float32) for r in rows])
        return ids, mat

    def chunks_missing_embeddings(self, model: str) -> list[Chunk]:
        with self.connect() as con:
            rows = con.execute(
                "SELECT c.chunk_id,c.doc_id,c.idx,c.text,c.page,c.section FROM chunks c "
                "LEFT JOIN embeddings e ON e.chunk_id=c.chunk_id AND e.model=? "
                "WHERE e.chunk_id IS NULL ORDER BY c.doc_id, c.idx", (model,)
            ).fetchall()
        return [self._row_to_chunk(r) for r in rows]

    # ------------------------------------------------------------------ extractions
    def save_extraction(self, ex: PaperExtraction) -> None:
        with self.connect() as con:
            con.execute(
                """INSERT INTO extractions (doc_id, data, created_at) VALUES (?,?,?)
                   ON CONFLICT(doc_id) DO UPDATE SET data=excluded.data, created_at=excluded.created_at""",
                (ex.doc_id, ex.model_dump_json(), ex.created_at),
            )

    def get_extraction(self, doc_id: str) -> Optional[PaperExtraction]:
        with self.connect() as con:
            r = con.execute("SELECT data FROM extractions WHERE doc_id=?", (doc_id,)).fetchone()
        return PaperExtraction.model_validate_json(r["data"]) if r else None

    def list_extractions(self, owners: Optional[Iterable[str]] = None) -> list[PaperExtraction]:
        where, params = self._owner_clause(owners, "d.owner")
        with self.connect() as con:
            rows = con.execute("SELECT x.data FROM extractions x JOIN documents d ON d.doc_id=x.doc_id "
                               f"WHERE 1=1{where}", params).fetchall()
        return [PaperExtraction.model_validate_json(r["data"]) for r in rows]

    # ------------------------------------------------------------------ saved results (reports, reviews, ...)
    def save_artifact(self, kind: str, key: str, data: str, owner: str = "", title: str = "",
                      expires_at: Optional[str] = None) -> None:
        with self.connect() as con:
            con.execute("""INSERT INTO artifacts (kind, key, owner, title, data, created_at, expires_at)
                           VALUES (?,?,?,?,?,?,?)
                           ON CONFLICT(kind, key) DO UPDATE SET owner=excluded.owner, title=excluded.title,
                             data=excluded.data, created_at=excluded.created_at, expires_at=excluded.expires_at""",
                        (kind, key, owner or "", title, data, utcnow(), expires_at))

    def get_artifact(self, kind: str, key: str) -> Optional[str]:
        with self.connect() as con:
            r = con.execute("SELECT data FROM artifacts WHERE kind=? AND key=?", (kind, key)).fetchone()
        return r["data"] if r else None

    def list_artifacts(self, kind: str, owners: Optional[Iterable[str]] = None) -> list[dict]:
        """[{key, title, created_at, owner}] newest first (without the payload)."""
        where, params = self._owner_clause(owners)
        with self.connect() as con:
            rows = con.execute(f"SELECT key, title, created_at, owner FROM artifacts WHERE kind=?{where} "
                               "ORDER BY created_at DESC, key DESC", [kind, *params]).fetchall()
        return [dict(r) for r in rows]

    def delete_artifact(self, kind: str, key: str) -> bool:
        with self.connect() as con:
            cur = con.execute("DELETE FROM artifacts WHERE kind=? AND key=?", (kind, key))
            return (cur.rowcount or 0) > 0

    # ------------------------------------------------------------------ history
    def log_answer(self, ans: GroundedAnswer, owner: str = "") -> int:
        slim = ans.model_dump(mode="json", exclude={"contexts"})
        params = (ans.question, json.dumps(slim), ans.status, ans.faithfulness, utcnow(), owner or "")
        sql = "INSERT INTO qa_history (question, answer, status, faithfulness, created_at, owner) VALUES (?,?,?,?,?,?)"
        with self.connect() as con:
            if self.dialect == "postgres":
                return int(con.scalar(sql + " RETURNING id", params))
            return int(con.execute(sql, params).lastrowid)

    def rate_answer(self, qa_id: int, rating: int) -> None:
        with self.connect() as con:
            con.execute("UPDATE qa_history SET rating=? WHERE id=?", (rating, qa_id))

    def list_history(self, limit: int = 100, owners: Optional[Iterable[str]] = None) -> list[dict]:
        where, params = self._owner_clause(owners)
        with self.connect() as con:
            rows = con.execute(f"SELECT id, question, answer, status, faithfulness, rating, created_at, owner "
                               f"FROM qa_history WHERE 1=1{where} ORDER BY id DESC LIMIT ?",
                               [*params, int(limit)]).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------ stats
    def stats(self, owners: Optional[Iterable[str]] = None) -> dict[str, int]:
        dwhere, dparams = self._owner_clause(owners, "d.owner")
        qwhere, qparams = self._owner_clause(owners)
        with self.connect() as con:
            return {
                "documents": int(con.scalar(f"SELECT COUNT(*) AS n FROM documents d WHERE 1=1{dwhere}", dparams)),
                "chunks": int(con.scalar("SELECT COUNT(*) AS n FROM chunks c JOIN documents d ON d.doc_id=c.doc_id"
                                         f" WHERE 1=1{dwhere}", dparams)),
                "extractions": int(con.scalar("SELECT COUNT(*) AS n FROM extractions x JOIN documents d "
                                              f"ON d.doc_id=x.doc_id WHERE 1=1{dwhere}", dparams)),
                "questions": int(con.scalar(f"SELECT COUNT(*) AS n FROM qa_history WHERE 1=1{qwhere}", qparams)),
            }
