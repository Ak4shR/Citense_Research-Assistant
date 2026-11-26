"""Exercise the code paths for heavy optional libraries with lightweight fakes, so their
integration is tested even where sentence-transformers / FAISS / LangSmith aren't installed."""
from __future__ import annotations

import sys
import types
from contextlib import contextmanager

import numpy as np
import pytest

from citense.retrieval import embeddings, reranker, vector_index


@pytest.fixture
def fake_sentence_transformers(monkeypatch):
    calls = {"encode": [], "predict": []}

    class SentenceTransformer:
        def __init__(self, name, device=None):
            self.name = name

        def get_sentence_embedding_dimension(self):
            return 8

        def encode(self, texts, batch_size=32, normalize_embeddings=False, show_progress_bar=False,
                   convert_to_numpy=True):
            calls["encode"].append(list(texts))
            out = np.array([[len(t) % 7 + 1, t.count("a") + 1, 1, 0, 0, 0, 0, 1] for t in texts], dtype=np.float32)
            return out / np.linalg.norm(out, axis=1, keepdims=True) if normalize_embeddings else out

    class CrossEncoder:
        def __init__(self, name, max_length=512):
            self.name = name

        def predict(self, pairs, show_progress_bar=False):
            calls["predict"].append(pairs)
            return np.array([float(len(set(q.split()) & set(p.split()))) - 1.0 for q, p in pairs])

    mod = types.ModuleType("sentence_transformers")
    mod.SentenceTransformer, mod.CrossEncoder = SentenceTransformer, CrossEncoder
    monkeypatch.setitem(sys.modules, "sentence_transformers", mod)
    return calls


def test_sentence_transformer_embedder_uses_bge_query_prefix(fake_sentence_transformers):
    emb = embeddings.build_embedder("BAAI/bge-small-en-v1.5")
    assert isinstance(emb, embeddings.SentenceTransformerEmbedder)
    assert emb.dim == 8 and emb.name == "BAAI/bge-small-en-v1.5"
    docs = emb.embed_documents(["passage one", "passage two"])
    assert docs.shape == (2, 8) and docs.dtype == np.float32
    q = emb.embed_query("what is bm25")
    assert q.shape == (8,)
    assert fake_sentence_transformers["encode"][-1][0].startswith("Represent this sentence for searching")
    assert fake_sentence_transformers["encode"][0] == ["passage one", "passage two"]  # no prefix on documents
    assert emb.embed_documents([]).shape == (0, 8)


def test_e5_prefixes(fake_sentence_transformers):
    emb = embeddings.SentenceTransformerEmbedder("intfloat/e5-small-v2")
    emb.embed_documents(["x"])
    emb.embed_query("y")
    assert fake_sentence_transformers["encode"][0] == ["passage: x"]
    assert fake_sentence_transformers["encode"][1] == ["query: y"]


def test_cross_encoder_reranker_sigmoid_scores(fake_sentence_transformers):
    rr = reranker.build_reranker("cross-encoder/ms-marco-MiniLM-L-6-v2")
    assert isinstance(rr, reranker.CrossEncoderReranker)
    s = rr.score("hybrid retrieval", ["hybrid retrieval wins", "nothing related"])
    assert 0 < s[1] < s[0] < 1
    assert rr.score("q", []) == []


def test_service_with_neural_models(fake_sentence_transformers, tmp_path):
    from citense.config import load_settings
    from citense.service import Citense

    s = load_settings(tmp_path / "w", llm_provider="extractive", embedding_model="BAAI/bge-small-en-v1.5",
                      reranker_model="cross-encoder/ms-marco-MiniLM-L-6-v2")
    app = Citense(s)
    app.ingest_samples()
    assert app.embedder.name == "BAAI/bge-small-en-v1.5"
    ans = app.ask("PubMedQA accuracy with reranking")
    assert ans.contexts and all(c.rerank_score is not None for c in ans.contexts)
    assert app.health()["Embeddings"][0] is True
    # switching embedding model re-embeds everything under the new model name
    app.apply_settings(s.model_copy(update={"embedding_model": "hashing"}), persist=False)
    ids, mat = app.db.load_embeddings("hashing-1024")
    assert len(ids) == app.db.count_chunks()


def test_faiss_code_path_with_fake(monkeypatch):
    class IndexFlatIP:
        def __init__(self, d):
            self.d, self.x = d, np.zeros((0, d), dtype=np.float32)

        def add(self, m):
            assert m.dtype == np.float32 and m.flags["C_CONTIGUOUS"]
            self.x = np.vstack([self.x, m])

        def search(self, q, k):
            s = q @ self.x.T
            idx = np.argsort(-s, axis=1)[:, :k]
            return np.take_along_axis(s, idx, axis=1), idx

    fake = types.SimpleNamespace(IndexFlatIP=IndexFlatIP)
    monkeypatch.setattr(vector_index, "faiss", fake)
    monkeypatch.setattr(vector_index, "HAS_FAISS", True)
    rng = np.random.default_rng(3)
    v = rng.normal(size=(30, 6)).astype(np.float32)
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    idx = vector_index.VectorIndex(6)
    assert idx.backend == "faiss"
    idx.build([str(i) for i in range(30)], v)
    hits = idx.search(v[5], 4)
    assert hits[0][0] == 5
    ref = vector_index.VectorIndex(6, use_faiss=False)
    ref.build([str(i) for i in range(30)], v)
    assert [h[0] for h in hits] == [h[0] for h in ref.search(v[5], 4)]
    mask = np.zeros(30, dtype=bool)
    mask[:3] = True
    assert {h[0] for h in idx.search(v[5], 4, allowed=mask)} <= {0, 1, 2}  # filtered path uses numpy


def test_langsmith_mirroring_with_fake(monkeypatch, tmp_path):
    from citense.observability import tracing

    runs = []

    class RunTree:
        def __init__(self, name):
            self.name = name

        def end(self, outputs=None, error=None):
            runs.append((self.name, outputs, error))

    @contextmanager
    def trace(name, run_type="chain", inputs=None, project_name=None, metadata=None):
        yield RunTree(name)

    monkeypatch.setitem(sys.modules, "langsmith", types.SimpleNamespace(trace=trace))
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_API_KEY", "lsv2_fake")
    assert tracing.langsmith_enabled()
    tr = tracing.Tracer(tmp_path, enabled=True)
    assert tr.use_langsmith
    with tr.span("outer", inputs={"q": 1}) as sp:
        with tr.span("inner") as inner:
            inner.outputs = "x"
        sp.outputs = {"ok": True}
    assert [r[0] for r in runs] == ["inner", "outer"]
    assert runs[0][1] == {"output": "x"} and runs[1][1] == {"ok": True}
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    assert not tracing.langsmith_enabled()
