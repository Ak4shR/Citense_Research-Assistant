"""In-memory stand-ins for Supabase (PostgREST + Storage + Auth), Cloudflare models and Semantic Scholar.

FakeSupabase mimics row-level security closely enough for API tests: a client bound to a user sees their own rows
plus public ones and can only write rows they own; the service-role client sees and writes everything. The real
policies are tested against Postgres in supabase/tests/test_schema.py.
"""
from __future__ import annotations

import copy
import hashlib
import math
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

import numpy as np

from citense.cloud.discovery import DiscoveryError, ScholarPaper
from citense.cloud.supabase import SupabaseError, parse_vector

ADMIN = "service-role"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", (text or "").lower())


class FakeDB:
    """Shared state behind every FakeSupabase client."""

    DEFAULTS = {
        "projects": {"description": "", "is_public": False},
        "papers": {"authors": [], "keywords": [], "pages": [], "n_pages": 0, "n_chunks": 0, "status": "processing",
                   "is_public": False, "source": "upload", "error": None, "pdf_path": None, "arxiv_id": None,
                   "doi": None, "s2_id": None, "venue": None, "url": None, "abstract": None, "year": None,
                   "title": "Untitled paper"},
        "chunks": {"section": "", "page": 1, "embedding": None},
        "reports": {"generator": ""},
        "conversations": {"title": "New conversation", "paper_id": None},
        "messages": {"answer": None},
        "comparisons": {"project_id": None},
        "reviews": {"project_id": None},
        "extractions": {},
        "usage_events": {},
        "work_items": {},
    }
    UNIQUE = {"work_items": ("id",), "papers": ("id",), "reports": ("paper_id", "owner"), "comparisons": ("cache_key", "owner"), "extractions": ("paper_id",),
              "chunks": ("id",)}

    def __init__(self):
        self.tables: dict[str, list[dict]] = {t: [] for t in self.DEFAULTS}
        self.storage: dict[str, bytes] = {}
        self.users: dict[str, dict] = {}
        self.calls: list[tuple] = []
        self.ip_events: list[tuple[str, str]] = []
        self.deleted_users: list[str] = []

    def add_user(self, uid: Optional[str] = None) -> tuple[str, str]:
        uid = uid or str(uuid.uuid4())
        self.users[f"tok-{uid}"] = {"id": uid, "email": f"{uid[:6]}@example.com"}
        return uid, f"tok-{uid}"

    # ---- visibility (a simplified copy of the RLS policies) ----
    def _paper(self, pid) -> Optional[dict]:
        return next((p for p in self.tables["papers"] if str(p["id"]) == str(pid)), None)

    def visible(self, table: str, row: dict, uid: Optional[str]) -> bool:
        if uid == ADMIN:
            return True
        if row.get("owner") is not None and str(row.get("owner")) == str(uid):
            return True
        if table in ("projects", "papers"):
            return bool(row.get("is_public"))
        if table in ("chunks", "extractions"):
            p = self._paper(row["paper_id"])
            return bool(p and p.get("is_public"))
        if table == "reports":
            p = self._paper(row["paper_id"])
            return row.get("owner") is None and bool(p and p.get("is_public"))
        if table == "comparisons":
            return row.get("owner") is None
        return False

    def can_write(self, table: str, row: dict, uid: Optional[str]) -> bool:
        if uid == ADMIN:
            return True
        if uid is None or str(row.get("owner")) != str(uid) or row.get("is_public"):
            return False
        if table == "papers":
            proj = next((p for p in self.tables["projects"] if str(p["id"]) == str(row["project_id"])), None)
            return bool(proj and str(proj.get("owner")) == str(uid))
        if table in ("chunks", "extractions"):
            p = self._paper(row["paper_id"])
            return bool(p and str(p.get("owner")) == str(uid))
        if table == "reports":
            p = self._paper(row["paper_id"])
            return bool(p and (str(p.get("owner")) == str(uid) or p.get("is_public")))
        return True


def _match(row: dict, filters) -> bool:
    for col, op, val in filters or []:
        v = row.get(col)
        if op == "gt" and str(v) <= str(val):
            return False
        if op == "eq" and str(v).lower() != str(val).lower():
            return False
        if op == "neq" and str(v) == str(val):
            return False
        if op == "in" and str(v) not in {str(x) for x in val}:
            return False
        if op == "is" and not ((val is None and v is None) or (val is not None and v == val)):
            return False
        if op == "not.is" and ((val is None and v is None) or (val is not None and v == val)):
            return False
    return True


class FakeSupabase:
    def __init__(self, db: FakeDB, token: Optional[str] = None, service: bool = False):
        self.fdb = db
        self.token = token
        self.service = service
        self.url = "https://fake.supabase.co"
        self.key = "fake-key"

    @property
    def uid(self) -> Optional[str]:
        if self.service:
            return ADMIN
        user = self.fdb.users.get(self.token or "")
        return user["id"] if user else None

    def with_token(self, token):
        return FakeSupabase(self.fdb, token, False)

    # ---- tables ----
    def select(self, table, columns="*", filters=None, order=None, limit=None):
        self.fdb.calls.append(("select", table))
        rows = [r for r in self.fdb.tables[table] if self.fdb.visible(table, r, self.uid) and _match(r, filters)]
        if order:
            col, _, direction = order.partition(".")
            rows.sort(key=lambda r: (r.get(col) is None, r.get(col)), reverse=direction.startswith("desc"))
        if limit is not None:
            rows = rows[:limit]
        if table == "projects" and ",papers(" in columns:
            columns, child = columns.split(",papers(")
            fields = child.rstrip(")").split(",")
            rows = [dict(r, papers=[{k: paper.get(k) for k in fields}
                                   for paper in self.fdb.tables["papers"]
                                   if paper["project_id"] == r["id"] and self.fdb.visible("papers", paper, self.uid)])
                    for r in rows]
            columns += ",papers"
        if columns != "*":
            cols = [c.strip() for c in columns.split(",")]
            def project(row, col):
                value = row
                for key in col.split(":")[-1].replace("->>", "->").split("->"):
                    if isinstance(value, dict):
                        value = value.get(key)
                    elif isinstance(value, list) and key.isdigit() and int(key) < len(value):
                        value = value[int(key)]
                    else:
                        return None
                return value
            rows = [{c.split(":")[0]: project(r, c) for c in cols} for r in rows]
        return copy.deepcopy(rows)

    def select_one(self, table, columns="*", filters=None):
        rows = self.select(table, columns, filters, limit=1)
        return rows[0] if rows else None

    def insert(self, table, rows, upsert=False, on_conflict=None, returning=True):
        self.fdb.calls.append(("insert", table))
        rows = [rows] if isinstance(rows, dict) else list(rows)
        out = []
        for r in rows:
            row = {**FakeDB.DEFAULTS[table], **copy.deepcopy(r)}
            row.setdefault("id", str(uuid.uuid4()) if table != "usage_events" else len(self.fdb.tables[table]) + 1)
            if "owner" not in r and self.uid not in (None, ADMIN):
                row["owner"] = self.uid
            row.setdefault("owner", None)
            row.setdefault("created_at", _now())
            if table in ("projects", "conversations"):
                row.setdefault("updated_at", _now())
            if not self.fdb.can_write(table, row, self.uid):
                raise SupabaseError(403, f"new row violates row-level security policy for table \"{table}\"",
                                    "42501")
            key = FakeDB.UNIQUE.get(table)
            if table == "papers" and row.get("arxiv_id"):
                key = ("project_id", "arxiv_id")
            if key:
                existing = next((e for e in self.fdb.tables[table]
                                 if all(str(e.get(k)) == str(row.get(k)) for k in key)), None)
                if existing is not None:
                    if not upsert:
                        raise SupabaseError(409, "duplicate key value violates unique constraint", "23505")
                    existing.update({k: v for k, v in row.items() if k not in ("id", "created_at")})
                    out.append(copy.deepcopy(existing))
                    continue
            self.fdb.tables[table].append(row)
            out.append(copy.deepcopy(row))
        return out if returning else []

    def update(self, table, values, filters, returning=True):
        out = []
        for r in self.fdb.tables[table]:
            if _match(r, filters) and self.fdb.visible(table, r, self.uid):
                if not self.fdb.can_write(table, {**r, **values}, self.uid):
                    continue  # RLS: silently updates nothing
                r.update(copy.deepcopy(values))
                if table in ("projects", "conversations"):
                    r["updated_at"] = _now()
                out.append(copy.deepcopy(r))
        return out if returning else []

    def delete(self, table, filters):
        filters = list(filters)
        if not filters:
            raise ValueError("refusing to delete without a filter")
        keep, gone = [], []
        for r in self.fdb.tables[table]:
            (gone if _match(r, filters) and self.fdb.visible(table, r, self.uid)
             and self.fdb.can_write(table, r, self.uid) else keep).append(r)
        self.fdb.tables[table] = keep
        if table == "papers":  # cascade
            ids = {str(r["id"]) for r in gone}
            for t in ("chunks", "extractions", "reports"):
                self.fdb.tables[t] = [x for x in self.fdb.tables[t] if str(x["paper_id"]) not in ids]
        return len(gone)

    # ---- rpc ----
    def rpc(self, fn, args):
        self.fdb.calls.append(("rpc", fn))
        if fn == "consume_quota":
            uid = self.uid
            if uid in (None, ADMIN):
                return False
            used = [e for e in self.fdb.tables["usage_events"] if e["owner"] == uid and e["kind"] == args["p_kind"]]
            if len(used) >= args["p_limit"]:
                return False
            self.fdb.tables["usage_events"].append({"id": len(self.fdb.tables["usage_events"]) + 1, "owner": uid,
                                                    "kind": args["p_kind"], "created_at": _now()})
            return True
        if fn == "consume_ip_quota":
            if not self.service:
                raise SupabaseError(403, "permission denied for function consume_ip_quota")
            key = (args["p_ip_hash"], args["p_kind"])
            if len(args["p_ip_hash"] or "") != 64:
                return False
            if sum(1 for e in self.fdb.ip_events if e == key) >= args["p_limit"]:
                return False
            self.fdb.ip_events.append(key)
            return True
        if fn == "stale_guest_accounts":
            if not self.service:
                raise SupabaseError(403, "permission denied for function stale_guest_accounts")
            return [u["id"] for u in self.fdb.users.values() if u.get("is_anonymous") and u.get("stale")]
        if fn == "match_chunks":
            ids = {str(x) for x in args["paper_ids"]}
            rows = [c for c in self.select("chunks") if str(c["paper_id"]) in ids]
            q = parse_vector(args.get("query_embedding"))
            terms = set(_words(args.get("query_text") or ""))
            dense = sorted(rows, key=lambda c: -float(np.dot(q, parse_vector(c["embedding"])))
                           if q and c.get("embedding") else 0.0)[:args.get("match_count", 20) * 2] if q else []
            kw = sorted([c for c in rows if terms & set(_words(c["text"]))],
                        key=lambda c: -len(terms & set(_words(c["text"]))))[:args.get("match_count", 20) * 2]
            dr = {c["id"]: i + 1 for i, c in enumerate(dense)}
            kr = {c["id"]: i + 1 for i, c in enumerate(kw)}
            k = args.get("rrf_k", 60)
            out = []
            for c in rows:
                if c["id"] not in dr and c["id"] not in kr:
                    continue
                score = (1 / (k + dr[c["id"]]) if c["id"] in dr else 0) + (1 / (k + kr[c["id"]]) if c["id"] in kr else 0)
                out.append({**{x: c[x] for x in ("id", "paper_id", "idx", "page", "section", "text")},
                            "dense_rank": dr.get(c["id"]), "keyword_rank": kr.get(c["id"]),
                            "dense_score": float(np.dot(q, parse_vector(c["embedding"]))) if q and c.get("embedding")
                            else None, "score": score})
            out.sort(key=lambda r: -r["score"])
            return out[:args.get("match_count", 20)]
        if fn == "paper_similarity":
            cents = {}
            for pid in args["paper_ids"]:
                vs = [parse_vector(c["embedding"]) for c in self.select("chunks", filters=[("paper_id", "eq", pid)])
                      if c.get("embedding")]
                if vs:
                    v = np.mean(np.asarray(vs), axis=0)
                    cents[str(pid)] = v / (np.linalg.norm(v) or 1.0)
            return [{"a": a, "b": b, "similarity": float(cents[a] @ cents[b])} for a in cents for b in cents]
        raise SupabaseError(404, f"unknown function {fn}")

    # ---- storage ----
    def _check_path(self, path: str, write: bool) -> None:
        if self.service:
            return
        top = path.split("/", 1)[0]
        if top == self.uid or (not write and top == "public"):
            return
        raise SupabaseError(403, "storage policy violation")

    def download(self, bucket, path):
        self._check_path(path, False)
        if path not in self.fdb.storage:
            raise SupabaseError(404, "Object not found")
        return self.fdb.storage[path]

    def upload(self, bucket, path, data, content_type="application/pdf", upsert=True):
        self._check_path(path, True)
        self.fdb.storage[path] = bytes(data)

    def remove(self, bucket, paths):
        for p in paths:
            self._check_path(p, True)
            self.fdb.storage.pop(p, None)

    def list_objects(self, bucket, prefix, limit=1000):
        self._check_path(prefix.rstrip("/") + "/x", False)
        folder = prefix.rstrip("/") + "/"
        return [p for p in self.fdb.storage if p.startswith(folder)]

    def admin_delete_user(self, user_id):
        if not self.service:
            raise SupabaseError(403, "not allowed")
        uid = str(user_id)
        for token, u in list(self.fdb.users.items()):
            if u["id"] == uid:
                del self.fdb.users[token]
        for table, rows in self.fdb.tables.items():
            self.fdb.tables[table] = [r for r in rows if str(r.get("owner")) != uid]
        self.fdb.deleted_users.append(uid)

    def signed_url(self, bucket, path, expires_in=3600):
        self._check_path(path, False)
        return f"{self.url}/storage/v1/object/sign/{bucket}/{path}?token=x"

    def get_user(self):
        user = self.fdb.users.get(self.token or "")
        if not user:
            raise SupabaseError(401, "invalid JWT")
        return user


class FakeModels:
    """Deterministic hashing embeddings (768-d) and a lexical reranker."""

    name = "fake/hash-768"
    dim = 768
    available = True

    def __init__(self):
        self.embed_calls = 0

    def embed(self, texts, batch_size=48):
        self.embed_calls += 1
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, t in enumerate(texts):
            for w in _words(t):
                out[i, int(hashlib.md5(w.encode()).hexdigest(), 16) % self.dim] += 1.0
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.maximum(norms, 1e-9)

    def embed_one(self, text):
        return self.embed([text])[0]

    def rerank(self, query, passages):
        q = set(_words(query))
        return [1 / (1 + math.exp(-(len(q & set(_words(p))) - 1.5))) for p in passages]


class FakeScholar:
    def __init__(self, papers: Optional[list[ScholarPaper]] = None):
        self.papers = {p.s2_id: p for p in papers or []}

    def _get(self, ref):
        for p in self.papers.values():
            if ref in (p.s2_id, f"ARXIV:{p.arxiv_id}", f"DOI:{p.doi}"):
                return p
        raise DiscoveryError("Semantic Scholar doesn't know this paper.", 404)

    def search(self, query, limit=10, year=None, open_access=False):
        q = set(_words(query))
        hits = [p for p in self.papers.values() if q & set(_words(p.title + " " + p.abstract))]
        hits.sort(key=lambda p: -len(q & set(_words(p.title))))
        return hits[:limit]

    def paper(self, ref):
        return self._get(ref)

    def recommendations(self, ref, limit=10):
        me = self._get(ref)
        return [p for p in self.papers.values() if p.s2_id != me.s2_id][:limit]

    def citations(self, ref, limit=20):
        self._get(ref)
        return list(self.papers.values())[:limit]

    def references(self, ref, limit=50):
        self._get(ref)
        return list(self.papers.values())[:limit]
