"""A small Supabase client over plain HTTP: PostgREST tables and RPC, Storage and Auth.

Requests carry the signed-in person's access token, so Postgres row-level security decides what they can read or
write - the API never sees anyone else's data even if a bug passed the wrong id. An optional service-role client is
used only for the public demo library.
"""
from __future__ import annotations

import json
import time
from typing import Any, Iterable, Optional, Sequence, Union
from urllib.parse import quote

import requests

from ..observability import calls

Filter = tuple[str, str, Any]  # (column, operator, value), e.g. ("paper_id", "eq", "...") or ("id", "in", [...])


class SupabaseError(RuntimeError):
    def __init__(self, status: int, message: str, code: str = ""):
        super().__init__(f"Supabase error {status}: {message}")
        self.status, self.message, self.code = status, message, code

    @property
    def not_found(self) -> bool:
        return self.status == 404 or self.code == "PGRST116"


def _fmt(op: str, value: Any) -> str:
    if op == "in":
        items = ",".join('"' + str(v).replace('"', '\\"') + '"' for v in value)
        return f"in.({items})"
    if op in ("is", "not.is"):
        return f"{op}.{'null' if value is None else str(value).lower()}"
    return f"{op}.{value}"


class Supabase:
    def __init__(self, url: str, key: str, token: Optional[str] = None, timeout: float = 30.0,
                 session: Optional[requests.Session] = None):
        if not url or not key:
            raise ValueError("Supabase URL and key are required")
        self.url = url.rstrip("/")
        self.key = key
        self.token = token
        self.timeout = timeout
        self.deadline = None
        self.http = session or requests.Session()

    def with_token(self, token: Optional[str]) -> "Supabase":
        return Supabase(self.url, self.key, token, self.timeout, self.http)

    # ------------------------------------------------------------------ plumbing
    def _headers(self, extra: Optional[dict] = None) -> dict:
        h = {"apikey": self.key}
        if self.token:  # a signed-in person's session (a JWT)
            h["Authorization"] = f"Bearer {self.token}"
        elif not self.key.startswith(("sb_publishable_", "sb_secret_")):
            h["Authorization"] = f"Bearer {self.key}"  # legacy JWT anon / service_role keys
        # new publishable and secret keys aren't JWTs: Supabase wants them in `apikey` only
        if extra:
            h.update(extra)
        return h

    def _request(self, method: str, path: str, *, params=None, json_body=None, data=None, headers=None,
                 retries: int = 2) -> requests.Response:
        url = f"{self.url}{path}"
        # A timeout after a successful insert or quota debit must not replay the write.
        if method not in ("GET", "HEAD") and "resolution=merge-duplicates" not in (headers or {}).get("Prefer", ""):
            retries = 0
        for attempt in range(retries + 1):
            timeout = self.timeout
            if self.deadline is not None:
                remaining = self.deadline - time.monotonic()
                if remaining < 0.1:
                    raise SupabaseError(503, "worker deadline reached")
                timeout = min(timeout, remaining, 5)
            try:
                with calls.database():
                    r = self.http.request(method, url, params=params, json=json_body, data=data,
                                          headers=self._headers(headers), timeout=timeout)
            except requests.RequestException as e:
                if attempt < retries:
                    calls.backoff(time.sleep, 0.5 * (attempt + 1), database=True)
                    continue
                raise SupabaseError(503, f"database unreachable ({type(e).__name__})") from e
            if r.status_code in (429, 502, 503, 504) and attempt < retries:
                calls.backoff(time.sleep, 0.5 * (attempt + 1), database=True)
                continue
            if r.status_code >= 400:
                try:
                    body = r.json()
                    msg = body.get("message") or body.get("msg") or body.get("error_description") or body.get("error")
                    code = str(body.get("code") or "")
                except ValueError:
                    msg, code = r.text[:300], ""
                raise SupabaseError(r.status_code, str(msg or r.reason), code)
            return r
        raise SupabaseError(503, "database unreachable")  # pragma: no cover

    @staticmethod
    def _params(columns: str = "*", filters: Optional[Iterable[Filter]] = None, order: Optional[str] = None,
                limit: Optional[int] = None) -> list[tuple[str, str]]:
        p: list[tuple[str, str]] = [("select", columns)]
        for col, op, val in filters or []:
            p.append((col, _fmt(op, val)))
        if order:
            p.append(("order", order))
        if limit is not None:
            p.append(("limit", str(int(limit))))
        return p

    # ------------------------------------------------------------------ tables
    def select(self, table: str, columns: str = "*", filters: Optional[Iterable[Filter]] = None,
               order: Optional[str] = None, limit: Optional[int] = None) -> list[dict]:
        r = self._request("GET", f"/rest/v1/{table}", params=self._params(columns, filters, order, limit))
        return r.json()

    def select_one(self, table: str, columns: str = "*", filters: Optional[Iterable[Filter]] = None) -> Optional[dict]:
        rows = self.select(table, columns, filters, limit=1)
        return rows[0] if rows else None

    def insert(self, table: str, rows: Union[dict, Sequence[dict]], upsert: bool = False,
               on_conflict: Optional[str] = None, returning: bool = True) -> list[dict]:
        prefer = ["return=representation" if returning else "return=minimal"]
        if upsert:
            prefer.append("resolution=merge-duplicates")
        params = [("on_conflict", on_conflict)] if on_conflict else None
        r = self._request("POST", f"/rest/v1/{table}", params=params, json_body=rows,
                          headers={"Prefer": ",".join(prefer)})
        return r.json() if returning and r.content else []

    def update(self, table: str, values: dict, filters: Iterable[Filter], returning: bool = True) -> list[dict]:
        r = self._request("PATCH", f"/rest/v1/{table}", params=self._params("*", filters)[1:], json_body=values,
                          headers={"Prefer": "return=representation" if returning else "return=minimal"})
        return r.json() if returning and r.content else []

    def delete(self, table: str, filters: Iterable[Filter]) -> int:
        filters = list(filters)
        if not filters:
            raise ValueError("refusing to delete without a filter")
        r = self._request("DELETE", f"/rest/v1/{table}", params=self._params("id", filters)[1:],
                          headers={"Prefer": "return=representation"})
        return len(r.json()) if r.content else 0

    def rpc(self, fn: str, args: dict) -> Any:
        r = self._request("POST", f"/rest/v1/rpc/{fn}", json_body=args)
        return r.json() if r.content else None

    # ------------------------------------------------------------------ storage
    def download(self, bucket: str, path: str) -> bytes:
        return self._request("GET", f"/storage/v1/object/authenticated/{bucket}/{quote(path)}").content

    def upload(self, bucket: str, path: str, data: bytes, content_type: str = "application/pdf",
               upsert: bool = True) -> None:
        self._request("POST", f"/storage/v1/object/{bucket}/{quote(path)}", data=data,
                      headers={"Content-Type": content_type, "x-upsert": "true" if upsert else "false"})

    def remove(self, bucket: str, paths: list[str]) -> None:
        if paths:
            self._request("DELETE", f"/storage/v1/object/{bucket}", json_body={"prefixes": paths})

    def list_objects(self, bucket: str, prefix: str, limit: int = 1000) -> list[str]:
        """Names of the files directly inside ``prefix`` (a folder), as full paths."""
        r = self._request("POST", f"/storage/v1/object/list/{bucket}",
                          json_body={"prefix": prefix, "limit": limit, "offset": 0})
        folder = prefix.rstrip("/")
        return [f"{folder}/{o['name']}" for o in (r.json() or []) if o.get("name") and o.get("id")]

    def signed_url(self, bucket: str, path: str, expires_in: int = 3600) -> str:
        r = self._request("POST", f"/storage/v1/object/sign/{bucket}/{quote(path)}",
                          json_body={"expiresIn": int(expires_in)})
        signed = r.json().get("signedURL") or r.json().get("signedUrl") or ""
        return signed if signed.startswith("http") else f"{self.url}/storage/v1{signed}"

    # ------------------------------------------------------------------ auth
    def get_user(self) -> dict:
        """The person behind this client's access token (validated by Supabase Auth)."""
        if not self.token:
            raise SupabaseError(401, "not signed in")
        return self._request("GET", "/auth/v1/user", retries=1).json()

    def admin_delete_user(self, user_id: str) -> None:
        """Delete an account (service key only). Every row the person owns goes with it through the foreign keys."""
        if self.token:
            raise SupabaseError(403, "account deletion needs the service key")
        self._request("DELETE", f"/auth/v1/admin/users/{quote(str(user_id))}", retries=1)


def vector_literal(vec: Sequence[float]) -> str:
    """pgvector text form, sent through PostgREST: '[0.1,0.2,...]'."""
    return "[" + ",".join(f"{float(x):.6f}" for x in vec) + "]"


def parse_vector(value: Any) -> list[float]:
    if value is None:
        return []
    if isinstance(value, str):
        return [float(x) for x in json.loads(value)]
    return [float(x) for x in value]
