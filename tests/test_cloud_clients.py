"""HTTP-level tests of the cloud clients (Supabase, Cloudflare models, Semantic Scholar, open-access PDFs) and the
fact-check judge, with recorded fake responses - no network."""
from __future__ import annotations

import json

import numpy as np
import pytest
import requests

from citense.cloud import discovery
from citense.cloud.discovery import DiscoveryError, SemanticScholar, download_open_pdf, paper_ref
from citense.cloud.judge import JudgedNLI, answer_claims
from citense.cloud.models import CloudflareModels, ModelError
from citense.cloud.supabase import Supabase, SupabaseError, parse_vector, vector_literal
from citense.schemas import Chunk, RetrievedChunk

from .conftest import FakeLLM


class Resp:
    def __init__(self, status=200, body=None, text="", headers=None, content=None):
        self.status_code = status
        self._body = body
        self.text = text or (json.dumps(body) if body is not None else "")
        self.content = content if content is not None else self.text.encode()
        self.headers = headers or {}
        self.reason = "reason"

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body

    def iter_content(self, n):
        for i in range(0, len(self.content), n):
            yield self.content[i:i + n]


class Session:
    """Replays queued responses and records every request."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def _next(self, method, url, **kw):
        self.requests.append((method, url, kw))
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    def request(self, method, url, **kw):
        return self._next(method, url, **kw)

    def get(self, url, **kw):
        return self._next("GET", url, **kw)

    def post(self, url, **kw):
        return self._next("POST", url, **kw)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    import time

    monkeypatch.setattr(time, "sleep", lambda s: None)


# ------------------------------------------------------------------ Supabase
def test_supabase_select_builds_postgrest_filters_and_sends_the_users_token():
    s = Session(Resp(200, [{"id": "1"}]))
    db = Supabase("https://x.supabase.co/", "anon", token="jwt", session=s)
    rows = db.select("papers", "id,title", [("id", "in", ["a", 'b"c']), ("embedding", "not.is", None),
                                           ("status", "eq", "ready")], order="created_at.desc", limit=5)
    assert rows == [{"id": "1"}]
    method, url, kw = s.requests[0]
    assert url == "https://x.supabase.co/rest/v1/papers"
    assert ("id", 'in.("a","b\\"c")') in kw["params"] and ("embedding", "not.is.null") in kw["params"]
    assert ("order", "created_at.desc") in kw["params"] and ("limit", "5") in kw["params"]
    assert kw["headers"]["Authorization"] == "Bearer jwt" and kw["headers"]["apikey"] == "anon"


def test_supabase_upsert_retries_and_errors():
    s = Session(Resp(503, {"message": "busy"}), Resp(201, [{"id": "p"}]))
    db = Supabase("https://x.supabase.co", "anon", session=s)
    assert db.insert("reports", {"a": 1}, upsert=True, on_conflict="paper_id,owner") == [{"id": "p"}]
    kw = s.requests[1][2]
    assert kw["headers"]["Prefer"] == "return=representation,resolution=merge-duplicates"
    assert kw["params"] == [("on_conflict", "paper_id,owner")]
    s2 = Session(Resp(409, {"message": "duplicate key", "code": "23505"}))
    with pytest.raises(SupabaseError) as e:
        Supabase("https://x.supabase.co", "anon", session=s2).insert("papers", {})
    assert e.value.code == "23505" and e.value.status == 409
    s3 = Session(requests.ConnectionError(), requests.ConnectionError(), requests.ConnectionError())
    with pytest.raises(SupabaseError) as e:
        Supabase("https://x.supabase.co", "anon", session=s3).select("papers")
    assert e.value.status == 503
    with pytest.raises(ValueError):
        Supabase("https://x.supabase.co", "anon", session=Session()).delete("papers", [])


def test_vectors_round_trip():
    lit = vector_literal([0.1, -2, 3.25])
    assert lit == "[0.100000,-2.000000,3.250000]" and parse_vector(lit) == [0.1, -2.0, 3.25]
    assert parse_vector(None) == [] and parse_vector([1, 2]) == [1.0, 2.0]


# ------------------------------------------------------------------ Cloudflare models
def test_embeddings_are_batched_and_normalised():
    s = Session(Resp(200, {"success": True, "result": {"data": [[3, 4], [0, 2]]}}),
                Resp(200, {"success": True, "result": {"data": [[1, 0]]}}))
    m = CloudflareModels("acct", "tok", session=s)
    out = m.embed(["a", "b", "c"], batch_size=2)
    assert out.shape == (3, 2) and np.allclose(np.linalg.norm(out, axis=1), 1.0)
    assert s.requests[0][1].endswith("/accounts/acct/ai/run/@cf/baai/bge-base-en-v1.5")
    assert s.requests[0][2]["json"] == {"text": ["a", "b"]}


def test_rerank_aligns_scores_by_id_and_maps_logits():
    s = Session(Resp(200, {"result": {"response": [{"id": 1, "score": 0.9}, {"id": 0, "score": -2.0}]}}))
    scores = CloudflareModels("a", "t", session=s).rerank("q", ["p0", "p1"])
    assert scores[1] == 0.9 and 0 < scores[0] < 0.2


def test_bad_token_is_explained_and_outages_retry():
    with pytest.raises(ModelError, match="CLOUDFLARE_API_TOKEN"):
        CloudflareModels("a", "t", session=Session(Resp(401, {}))).embed(["x"])
    s = Session(Resp(429, {}), Resp(200, {"result": {"data": [[1.0, 0.0]]}}))
    assert CloudflareModels("a", "t", session=s).embed(["x"]).shape == (1, 2)
    with pytest.raises(ModelError, match="not configured"):
        CloudflareModels("", "").embed(["x"])


# ------------------------------------------------------------------ Semantic Scholar
PAPER = {"paperId": "abc", "title": "Attention  Is All You Need", "authors": [{"name": "Ashish Vaswani"}],
         "year": 2017, "venue": "NeurIPS", "abstract": "Transformers.", "externalIds": {"ArXiv": "1706.03762",
                                                                                         "DOI": "10.1/x"},
         "citationCount": 100000, "openAccessPdf": {"url": "https://arxiv.org/pdf/1706.03762"},
         "tldr": {"text": "A new architecture."}}


def test_search_parses_papers_and_caches():
    s = Session(Resp(200, {"data": [PAPER, {"paperId": None}]}))
    sch = SemanticScholar(session=s)
    hits = sch.search("attention transformers", limit=5)
    assert len(hits) == 1 and hits[0].title == "Attention Is All You Need" and hits[0].arxiv_id == "1706.03762"
    assert hits[0].tldr == "A new architecture." and hits[0].pdf_url.startswith("https://arxiv.org")
    assert sch.search("attention transformers", limit=5)[0].s2_id == "abc" and len(s.requests) == 1  # cached
    assert sch.search("a") == []


def test_citations_carry_their_citing_sentence_and_busy_api_is_reported():
    edge = {"contexts": ["As shown by  Vaswani et al., attention works."], "citingPaper": PAPER}
    s = Session(Resp(200, {"data": [edge]}))
    cites = SemanticScholar(session=s).citations("ARXIV:1706.03762")
    assert cites[0].context == "As shown by Vaswani et al., attention works."
    assert s.requests[0][1].endswith("/paper/ARXIV:1706.03762/citations")
    busy = Session(Resp(429, {}), Resp(429, {}), Resp(429, {}))
    with pytest.raises(DiscoveryError) as e:
        SemanticScholar(session=busy).search("transformers")
    assert e.value.status == 429 and "try again" in str(e.value)
    assert paper_ref(arxiv_id="1706.03762v7") == "ARXIV:1706.03762" and paper_ref(doi="10.1/x") == "DOI:10.1/x"


def test_open_access_download_is_safe(monkeypatch):
    with pytest.raises(DiscoveryError):
        download_open_pdf("http://example.org/paper.pdf")
    with pytest.raises(DiscoveryError):
        download_open_pdf("https://localhost/paper.pdf")
    monkeypatch.setattr(discovery, "_public_host", lambda h: h != "internal.example")
    s = Session(Resp(302, headers={"location": "https://internal.example/x.pdf"}))
    with pytest.raises(DiscoveryError):  # a redirect into a private network is refused
        download_open_pdf("https://journal.example/x.pdf", session=s)
    s = Session(Resp(200, content=b"<html>login</html>"))
    with pytest.raises(DiscoveryError, match="didn't return a PDF"):
        download_open_pdf("https://journal.example/x.pdf", session=s)
    s = Session(Resp(200, content=b"%PDF-1.7 ..."))
    assert download_open_pdf("https://journal.example/x.pdf", session=s).startswith(b"%PDF")


# ------------------------------------------------------------------ the fact-check judge
def _ctx(text, i=0):
    return RetrievedChunk(chunk=Chunk(chunk_id=f"d:{i}", doc_id="d", index=i, text=text), title="T")


def test_claims_match_what_the_fact_checker_sees():
    text = "Overview:\n- Hybrid search helps [1].\n- It needs tuning [2].\n\nShort. Also, BM25 is strong [1]."
    assert answer_claims(text) == ["Hybrid search helps.", "It needs tuning.", "Short.", "Also, BM25 is strong."]


def test_judge_scores_by_verdict_and_falls_back_when_it_fails():
    ctx = [_ctx("Hybrid search improves recall by 8 points."), _ctx("BM25 remains a strong baseline.", 1)]
    llm = FakeLLM(replies=[json.dumps({"claims": [{"claim": 1, "verdict": "supported", "passages": [1]},
                                                  {"claim": 2, "verdict": "contradicted", "passages": []}]})])
    nli = JudgedNLI(llm)
    assert nli.judge("Hybrid search improves recall [1]. BM25 is a weak baseline [2].", ctx)
    assert nli.score(ctx[0].chunk.text, "Hybrid search improves recall") == (0.95, 0.02)
    assert nli.score(ctx[1].chunk.text, "Hybrid search improves recall")[0] < 0.5  # wrong passage
    assert nli.score(ctx[1].chunk.text, "BM25 is a weak baseline")[1] > 0.5
    broken = JudgedNLI(FakeLLM(replies=["not json at all"]))
    assert not broken.judge("Hybrid search improves recall [1].", ctx)
    ent, _ = broken.score(ctx[0].chunk.text, "Hybrid search improves recall")
    assert ent <= 0.45  # never a free pass without a verdict


def test_keywords_without_scikit_learn_match_the_tfidf_ranking():
    from pathlib import Path

    from citense.agents.paper_intel import _tfidf_keywords, distinctive_keywords

    docs = [p.read_text() for p in sorted((Path(__file__).parent.parent / "data/sample/papers").glob("*.md"))]
    pure = [t for t, _ in _tfidf_keywords([docs[1]] + docs[:1] + docs[2:], 8)][:6]
    assert "hyrag" in pure and "rrf" in pure
    try:
        import sklearn  # noqa: F401
    except ImportError:
        return
    assert len(set(pure[:5]) & set(distinctive_keywords(docs[1], docs)[:6])) >= 4


def test_new_style_keys_go_in_the_apikey_header_only():
    s = Session(Resp(200, []), Resp(200, []), Resp(200, []))
    Supabase("https://x.supabase.co", "sb_secret_abc", session=s).select("papers")
    assert s.requests[0][2]["headers"] == {"apikey": "sb_secret_abc"}
    Supabase("https://x.supabase.co", "sb_publishable_abc", token="user.jwt.sig", session=s).select("papers")
    assert s.requests[1][2]["headers"]["Authorization"] == "Bearer user.jwt.sig"
    Supabase("https://x.supabase.co", "eyJlegacy", session=s).select("papers")
    assert s.requests[2][2]["headers"]["Authorization"] == "Bearer eyJlegacy"


def test_quota_timeout_never_replays_a_debit():
    session = Session(Resp(503, {"message": "temporary"}), Resp(200, True))
    client = Supabase("https://x.supabase.co", "anon", session=session)
    with pytest.raises(SupabaseError):
        client.rpc("consume_quota", {})
    assert len(session.requests) == 1


def test_cell_batch_keeps_verdicts_local_and_separate():
    ctx = [_ctx("A first statement. A second statement.")]
    llm = FakeLLM(replies=[json.dumps({"claims": [
        {"claim": 1, "verdict": "supported", "passages": [1]},
        {"claim": 2, "verdict": "contradicted", "passages": []}]})])
    nli = JudgedNLI(llm)
    with nli.batch(["A first statement [1].", "A second statement [1]."], ctx):
        assert nli.verdict("A first statement", ctx[0].chunk.text) == "supported"
        assert nli.verdict("A second statement", ctx[0].chunk.text) == "contradicted"
    assert len(llm.calls) == 1
    assert nli.verdict("A first statement", ctx[0].chunk.text) is None


def test_worker_deadline_stops_database_retries():
    from unittest.mock import Mock
    http = Mock()
    client = Supabase("http://localhost", "offline", session=http)
    client.deadline = 0
    with pytest.raises(SupabaseError, match="deadline"):
        client.select("papers")
    http.request.assert_not_called()
