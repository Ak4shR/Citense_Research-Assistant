"""A self-contained local stack for end-to-end tests and offline development of the web app.

One process serves:
  /sb/...   a small stand-in for Supabase (Auth, PostgREST tables, Storage) over the in-memory FakeDB,
  /...      the real Citense API (api/index.py) wired to the same FakeDB, hashing embeddings and quote-mode answers.

Point the web app at it:  NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:8787/sb  NEXT_PUBLIC_API_URL=http://127.0.0.1:8787
Run:  python scripts/e2e_stack.py [--port 8787]
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import sys
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi import FastAPI, Request, Response  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402

import api.index as api_module  # noqa: E402
from citense.cloud import service as cloud_service  # noqa: E402
from citense.cloud.discovery import ScholarPaper  # noqa: E402
from citense.cloud.service import CloudConfig, CloudCitense, CloudRuntime  # noqa: E402
from citense.cloud.supabase import SupabaseError  # noqa: E402
from citense.config import load_settings  # noqa: E402
from citense.llm.clients import ExtractiveClient  # noqa: E402
from tests.cloud_fakes import FakeDB, FakeModels, FakeScholar, FakeSupabase  # noqa: E402

SAMPLE_PDFS = sorted((ROOT / "data" / "sample" / "pdfs").glob("*.pdf"))


def fake_jwt(uid: str, anonymous: bool) -> str:
    def b64(d: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")

    payload = {"sub": uid, "role": "authenticated", "exp": int(time.time()) + 3600, "iat": int(time.time()),
               "is_anonymous": anonymous, "aud": "authenticated", "session_id": str(uuid.uuid4())}
    return f"{b64({'alg': 'HS256', 'typ': 'JWT'})}.{b64(payload)}.c2ln"


def build(seed: bool = True) -> FastAPI:
    db = FakeDB()
    settings = load_settings(workspace=Path(tempfile.gettempdir()) / "citense-e2e", llm_provider="extractive",
                             enable_tracing=False, use_query_rewriting=False, use_hyde=False, min_rerank_score=0.0)
    scholar = FakeScholar([
        ScholarPaper(s2_id="S2-DPR", title="Dense Passage Retrieval for Open-Domain Question Answering",
                     authors=["Vladimir Karpukhin", "Barlas Oguz"], year=2020, venue="EMNLP",
                     abstract="Dense representations learned by a dual encoder outperform BM25 for open-domain question "
                              "answering retrieval, improving top-20 passage accuracy substantially.",
                     arxiv_id=None, citation_count=4100),
        ScholarPaper(s2_id="S2-COLBERT", title="ColBERT: Efficient and Effective Passage Search",
                     authors=["Omar Khattab", "Matei Zaharia"], year=2020, venue="SIGIR",
                     abstract="Late interaction over BERT lets retrieval keep token-level matching while remaining "
                              "efficient enough for large collections.", citation_count=1500),
    ])
    rt = CloudRuntime(CloudConfig(supabase_url="http://fake", supabase_key="pk", service_key="sk", llm_judge=False,
                                  quotas={"ask": 200, "job": 100, "ingest": 100}),
                      settings=settings, llm=ExtractiveClient(), models=FakeModels(), scholar=scholar,
                      base=FakeSupabase(db), admin=FakeSupabase(db, service=True))
    api_module.set_runtime(rt)

    if seed:  # the demo library: the bundled sample PDFs, already indexed
        admin = FakeSupabase(db, service=True)
        proj = admin.insert("projects", {"owner": None, "name": cloud_service.DEMO_PROJECT,
                                         "description": cloud_service.DEMO_DESCRIPTION, "is_public": True})[0]["id"]
        svc = CloudCitense(rt, admin, None, admin_mode=True)
        for pdf in SAMPLE_PDFS:
            data = pdf.read_bytes()
            parsed = cloud_service.load_pdf(data, name=pdf.name)
            paper = svc._insert_paper(proj, {"title": parsed.title, "authors": parsed.authors, "year": parsed.year,
                                             "abstract": parsed.abstract, "source": "upload"})
            path = f"public/{paper['id']}.pdf"
            db.storage[path] = data
            admin.update("papers", {"pdf_path": path}, [("id", "eq", paper["id"])])
            svc._index({**paper, "pdf_path": path}, parsed)

    app = FastAPI()
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
                       expose_headers=["Content-Range"])

    def client(request: Request) -> FakeSupabase:
        auth = request.headers.get("authorization", "")
        token = auth[7:] if auth.lower().startswith("bearer ") else None
        return FakeSupabase(db, token if token in db.users else None)

    def session_for(uid: str, anonymous: bool, email: str | None = None) -> dict:
        token = fake_jwt(uid, anonymous)
        user = {"id": uid, "aud": "authenticated", "role": "authenticated", "email": email or "",
                "is_anonymous": anonymous, "app_metadata": {"provider": "anonymous" if anonymous else "email"},
                "user_metadata": {}, "created_at": "2026-12-08T00:00:00Z"}
        db.users[token] = user
        refresh = f"r-{token}"
        db.users[refresh] = user
        return {"access_token": token, "token_type": "bearer", "expires_in": 3600,
                "expires_at": int(time.time()) + 3600, "refresh_token": refresh, "user": user}

    # ------------------------------------------------------------------ auth
    @app.post("/sb/auth/v1/signup")
    async def signup(request: Request):
        return session_for(str(uuid.uuid4()), anonymous=True)

    @app.post("/sb/auth/v1/token")
    async def token(request: Request):
        body = await request.json()
        if body.get("auth_code") == "local-confirmation" and body.get("code_verifier"):
            return session_for(str(uuid.uuid4()), anonymous=False, email="reader@example.test")
        user = db.users.get(body.get("refresh_token", ""))
        if not user:
            return JSONResponse({"error": "invalid_grant", "error_description": "Invalid Refresh Token"}, 400)
        return session_for(user["id"], user["is_anonymous"], user.get("email"))

    @app.post("/sb/auth/v1/otp")
    async def otp(request: Request):
        return {}

    @app.get("/sb/auth/v1/user")
    async def user(request: Request):
        c = client(request)
        if c.uid is None:
            return JSONResponse({"msg": "invalid JWT"}, 401)
        return db.users[c.token]

    @app.put("/sb/auth/v1/user")
    async def update_user(request: Request):
        return await user(request)

    @app.post("/sb/auth/v1/logout")
    async def logout(request: Request):
        return Response(status_code=204)

    # ------------------------------------------------------------------ storage
    @app.post("/sb/storage/v1/object/papers/{path:path}")
    async def upload(path: str, request: Request):
        c = client(request)
        data = await request.body()
        m = re.search(rb"\r\n\r\n(%PDF.*?)\r\n--", data, re.S)  # multipart form from supabase-js
        try:
            c.upload("papers", unquote(path), m.group(1) if m else data)
        except SupabaseError as e:
            return JSONResponse({"statusCode": "403", "error": "Unauthorized", "message": e.message}, 400)
        return {"Key": f"papers/{path}", "Id": str(uuid.uuid4())}

    @app.post("/sb/storage/v1/object/sign/papers/{path:path}")
    async def sign(path: str, request: Request):
        c = client(request)
        try:
            c._check_path(unquote(path), False)
        except SupabaseError as e:
            return JSONResponse({"statusCode": "403", "error": "Unauthorized", "message": e.message}, 400)
        return {"signedURL": f"/object/public-signed/papers/{path}?token=t"}

    @app.get("/sb/storage/v1/object/public-signed/papers/{path:path}")
    async def signed(path: str):
        data = db.storage.get(unquote(path))
        if data is None:
            return JSONResponse({"message": "not found"}, 404)
        return Response(data, media_type="application/pdf")

    # ------------------------------------------------------------------ PostgREST
    def filters(request: Request) -> list:
        out = []
        for k, v in request.query_params.multi_items():
            if k in ("select", "order", "limit", "offset", "on_conflict", "columns"):
                continue
            op, _, val = v.partition(".")
            if op == "not":
                op2, _, val = val.partition(".")
                op = f"not.{op2}"
            if op == "in":
                out.append((k, "in", [x.strip('"') for x in val.strip("()").split(",") if x]))
            elif op in ("is", "not.is"):
                out.append((k, op, None if val == "null" else val == "true"))
            elif op in ("eq", "neq"):
                out.append((k, op, val))
            elif op in ("gte", "gt", "lte", "lt"):
                out.append((k, op, val))
        return out

    def apply_ranges(rows: list, flt: list) -> tuple[list, list]:
        simple, ranges = [], []
        for f in flt:
            (ranges if f[1] in ("gte", "gt", "lte", "lt") else simple).append(f)
        for col, op, val in ranges:
            rows = [r for r in rows if r.get(col) is not None and
                    {"gte": str(r[col]) >= val, "gt": str(r[col]) > val, "lte": str(r[col]) <= val,
                     "lt": str(r[col]) < val}[op]]
        return rows, simple

    def respond(request: Request, rows: list):
        if "vnd.pgrst.object" in request.headers.get("accept", ""):
            if len(rows) != 1:
                if not rows:
                    return JSONResponse({"code": "PGRST116", "message": "JSON object requested, 0 rows returned"}, 406)
                return JSONResponse({"code": "PGRST116", "message": "multiple rows"}, 406)
            return JSONResponse(rows[0])
        return JSONResponse(rows, headers={"Content-Range": f"0-{max(0, len(rows) - 1)}/*"})

    def order_rows(rows: list, order: str | None) -> list:
        for part in reversed((order or "").split(",")):
            if not part:
                continue
            col, *mods = part.split(".")
            desc = "desc" in mods
            rows = sorted(rows, key=lambda r: (r.get(col) is None, r.get(col) if r.get(col) is not None else ""),
                          reverse=desc)
        return rows

    @app.get("/sb/rest/v1/{table}")
    async def rest_get(table: str, request: Request):
        c = client(request)
        flt = filters(request)
        rows = c.select(table, "*", [f for f in flt if f[1] not in ("gte", "gt", "lte", "lt")])
        rows, _ = apply_ranges(rows, flt)
        rows = order_rows(rows, request.query_params.get("order"))
        if request.query_params.get("limit"):
            rows = rows[: int(request.query_params["limit"])]
        sel = request.query_params.get("select", "*")
        if sel != "*":
            cols = [x.strip() for x in sel.split(",")]
            rows = [{k: r.get(k) for k in cols} for r in rows]
        return respond(request, rows)

    @app.post("/sb/rest/v1/{table}")
    async def rest_post(table: str, request: Request):
        c = client(request)
        body = await request.json()
        try:
            rows = c.insert(table, body, upsert="merge-duplicates" in request.headers.get("prefer", ""))
        except SupabaseError as e:
            return JSONResponse({"code": e.code, "message": e.message}, e.status)
        return respond(request, rows) if "return=representation" in request.headers.get("prefer", "") or \
            "vnd.pgrst.object" in request.headers.get("accept", "") else Response(status_code=201)

    @app.patch("/sb/rest/v1/{table}")
    async def rest_patch(table: str, request: Request):
        c = client(request)
        rows = c.update(table, await request.json(), filters(request))
        return respond(request, rows)

    @app.delete("/sb/rest/v1/{table}")
    async def rest_delete(table: str, request: Request):
        c = client(request)
        flt = filters(request)
        rows = c.select(table, "*", flt)
        c.delete(table, flt)
        return respond(request, rows)

    @app.post("/sb/rest/v1/rpc/{fn}")
    async def rpc(fn: str, request: Request):
        return client(request).rpc(fn, await request.json())

    app.mount("/", api_module.app)
    return app


if __name__ == "__main__":
    import uvicorn

    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--no-seed", action="store_true")
    a = ap.parse_args()
    uvicorn.run(build(seed=not a.no_seed), host="127.0.0.1", port=a.port, log_level="warning")
