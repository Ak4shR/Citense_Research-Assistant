from __future__ import annotations

import math

import numpy as np
import pytest

from citense.retrieval.bm25 import BM25Index
from citense.retrieval.embeddings import HashingEmbedder, build_embedder
from citense.retrieval.fusion import reciprocal_rank_fusion
from citense.retrieval.reranker import LexicalReranker, NoReranker, build_reranker
from citense.retrieval.retriever import RetrievalConfig
from citense.retrieval.vector_index import HAS_FAISS, VectorIndex

CORPUS = [
    "BM25 is a sparse lexical ranking function based on term frequency.",
    "Dense passage retrieval encodes questions and passages into vectors.",
    "Reciprocal rank fusion combines ranked lists from several retrievers.",
    "Cross-encoders rerank candidate passages by reading query and passage together.",
    "PubMedQA is a biomedical question answering dataset.",
]


# ------------------------------------------------------------------ BM25
def test_bm25_ranks_exact_term_match_first():
    idx = BM25Index()
    idx.build(CORPUS)
    hits = idx.search("biomedical PubMedQA", k=3)
    assert hits[0][0] == 4
    assert all(s > 0 for _, s in hits)


def test_bm25_idf_and_score_formula():
    idx = BM25Index(k1=1.5, b=0.75)
    idx.build(["apple banana", "apple cherry", "durian"])
    # 'cherry' appears in 1 of 3 docs
    assert idx.idf["cherry"] == pytest.approx(math.log((3 - 1 + 0.5) / (1 + 0.5) + 1))
    scores = idx.scores("cherry")
    dl, avg = 2, (2 + 2 + 1) / 3
    expected = idx.idf["cherry"] * 1 * 2.5 / (1 + 1.5 * (1 - 0.75 + 0.75 * dl / avg))
    assert scores[1] == pytest.approx(expected, rel=1e-5)
    assert scores[0] == 0 and scores[2] == 0


def test_bm25_respects_mask_and_unknown_terms():
    idx = BM25Index()
    idx.build(CORPUS)
    mask = np.array([True, True, True, True, False])
    assert all(i != 4 for i, _ in idx.search("PubMedQA", 5, allowed=mask))
    assert idx.search("zzzunknownzzz") == []


# ------------------------------------------------------------------ embeddings + vector index
def test_hashing_embedder_normalised_and_semantic_ish():
    emb = HashingEmbedder(512)
    m = emb.embed_documents(CORPUS)
    assert m.shape == (5, 512)
    assert np.allclose(np.linalg.norm(m, axis=1), 1.0, atol=1e-5)
    q = emb.embed_query("reranking candidate passages with cross encoders")
    assert int(np.argmax(m @ q)) == 3
    assert np.allclose(emb.embed_query("x y z"), emb.embed_query("x y z"))


def test_build_embedder_falls_back_without_model():
    assert build_embedder("hashing").name == "hashing-1024"
    assert build_embedder("hashing-256").dim == 256
    # a model that cannot load (no network / not installed) must not crash the app
    assert build_embedder("this-model/does-not-exist").name.startswith(("hashing", "this-model"))


def test_vector_index_matches_brute_force_and_mask():
    rng = np.random.default_rng(0)
    vecs = rng.normal(size=(50, 16)).astype(np.float32)
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
    idx = VectorIndex(16, use_faiss=False)
    idx.build([f"c{i}" for i in range(50)], vecs)
    q = vecs[7]
    hits = idx.search(q, 5)
    assert hits[0][0] == 7 and hits[0][1] == pytest.approx(1.0, abs=1e-5)
    brute = np.argsort(-(vecs @ q))[:5]
    assert [h[0] for h in hits] == list(brute)
    mask = np.zeros(50, dtype=bool)
    mask[[3, 9]] = True
    assert {h[0] for h in idx.search(q, 5, allowed=mask)} == {3, 9}
    with pytest.raises(ValueError):
        idx.build(["a"], vecs)


@pytest.mark.skipif(not HAS_FAISS, reason="faiss not installed")
def test_faiss_and_numpy_agree():
    rng = np.random.default_rng(1)
    vecs = rng.normal(size=(40, 8)).astype(np.float32)
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
    a, b = VectorIndex(8, use_faiss=True), VectorIndex(8, use_faiss=False)
    a.build([str(i) for i in range(40)], vecs)
    b.build([str(i) for i in range(40)], vecs)
    assert [h[0] for h in a.search(vecs[0], 5)] == [h[0] for h in b.search(vecs[0], 5)]


def test_empty_index_returns_nothing():
    assert VectorIndex(4).search(np.ones(4), 3) == []


# ------------------------------------------------------------------ fusion + rerank
def test_rrf_math_and_weights():
    fused = dict(reciprocal_rank_fusion({"a": [1, 2, 3], "b": [3, 1]}, k=60))
    assert fused[1] == pytest.approx(1 / 61 + 1 / 62)
    assert fused[3] == pytest.approx(1 / 63 + 1 / 61)
    assert fused[2] == pytest.approx(1 / 62)
    order = [i for i, _ in reciprocal_rank_fusion({"a": [1, 2, 3], "b": [3, 1]}, k=60)]
    assert order[0] == 1
    only_b = reciprocal_rank_fusion({"a": [1, 2], "b": [3]}, weights={"a": 0.0})
    assert [i for i, _ in only_b] == [3]


def test_lexical_reranker_prefers_covering_passage():
    rr = LexicalReranker()
    s = rr.score("cross encoder rerank passages", CORPUS)
    assert int(np.argmax(s)) == 3
    assert all(0 <= x <= 1 for x in s)
    assert NoReranker().score("q", ["a", "b"]) == [0.0, 0.0]
    assert build_reranker("none").name == "none"
    assert build_reranker("lexical").name == "lexical"
    assert build_reranker("not/a-real-model").name in ("lexical", "not/a-real-model")


# ------------------------------------------------------------------ hybrid retriever on the sample corpus
def test_hybrid_retriever_finds_right_paper(sample_app):
    res = sample_app.retriever.retrieve("PubMedQA accuracy biomedical reranker", RetrievalConfig(top_k=3))
    assert res.chunks, "no results"
    assert "Biomedical" in res.chunks[0].title
    top = res.chunks[0]
    assert top.fused_score is not None and (top.bm25_rank or top.dense_rank)
    assert {"dense", "bm25", "fusion", "rerank"} <= set(res.timings_ms)


@pytest.mark.parametrize("mode", ["bm25", "dense", "hybrid"])
def test_retrieval_modes(sample_app, mode):
    res = sample_app.retriever.retrieve("lost in the middle long context", RetrievalConfig(mode=mode, top_k=4,
                                                                                         use_reranker=False))
    assert res.chunks
    assert any("Long Context" in r.title for r in res.chunks[:2])
    if mode == "bm25":
        assert all(r.dense_rank is None for r in res.chunks)


def test_retriever_doc_and_year_filters(sample_app):
    docs = {d.title: d for d in sample_app.documents()}
    target = next(d for t, d in docs.items() if t.startswith("CiteCheck"))
    res = sample_app.retriever.retrieve("retrieval", RetrievalConfig(top_k=10), doc_ids=[target.doc_id])
    assert res.chunks and all(r.chunk.doc_id == target.doc_id for r in res.chunks)
    res = sample_app.retriever.retrieve("retrieval", RetrievalConfig(top_k=10), year_range=(2025, 2025))
    assert res.chunks and all(r.year == 2025 for r in res.chunks)
    assert sample_app.retriever.retrieve("retrieval", RetrievalConfig(), doc_ids=["nope"]).chunks == []
    assert sample_app.retriever.retrieve("   ", RetrievalConfig()).chunks == []
