"""Text embedders.

* :class:`SentenceTransformerEmbedder` - neural bi-encoder (default ``BAAI/bge-small-en-v1.5``,
  384-dim, fast on CPU, strong on retrieval benchmarks).
* :class:`HashingEmbedder` - zero-dependency fallback using the *hashing trick* over words,
  bigrams and character n-grams. It needs no download, so Citense works fully offline and
  the test-suite runs anywhere. Quality is closer to lexical search than to semantic search.
"""
from __future__ import annotations

import logging
import math
import zlib
from typing import Protocol

import numpy as np

from ..ingest.text_utils import tokenize

log = logging.getLogger(__name__)


class Embedder(Protocol):
    name: str
    dim: int

    def embed_documents(self, texts: list[str]) -> np.ndarray: ...

    def embed_query(self, text: str) -> np.ndarray: ...


def _l2norm(mat: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (mat / norms).astype(np.float32)


class HashingEmbedder:
    def __init__(self, dim: int = 1024):
        self.dim = dim
        self.name = f"hashing-{dim}"

    def _features(self, text: str) -> dict[int, float]:
        toks = tokenize(text)
        feats: dict[int, float] = {}

        def add(f: str, w: float) -> None:
            h = zlib.crc32(f.encode("utf-8"))
            idx = h % self.dim
            sign = 1.0 if (h >> 31) & 1 == 0 else -1.0
            feats[idx] = feats.get(idx, 0.0) + sign * w

        for t in toks:
            add("w:" + t, 1.0)
            if len(t) > 4:  # char 4-grams give robustness to morphology ("retrieve"/"retrieval")
                for i in range(len(t) - 3):
                    add("c:" + t[i:i + 4], 0.25)
        for a, b in zip(toks, toks[1:]):
            add(f"b:{a}_{b}", 0.7)
        # sublinear tf
        return {k: math.copysign(1 + math.log(abs(v)), v) if abs(v) >= 1 else v for k, v in feats.items()}

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        mat = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, t in enumerate(texts):
            for k, v in self._features(t).items():
                mat[i, k] = v
        return _l2norm(mat)

    def embed_query(self, text: str) -> np.ndarray:
        return self.embed_documents([text])[0]


class SentenceTransformerEmbedder:
    # BGE / E5 style models expect an instruction prefix on the *query* side only.
    QUERY_PREFIXES = {
        "bge": "Represent this sentence for searching relevant passages: ",
        "e5": "query: ",
    }

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5", device: str | None = None, batch_size: int = 32):
        from sentence_transformers import SentenceTransformer  # heavy import, done lazily

        self.model = SentenceTransformer(model_name, device=device)
        self.name = model_name
        dim_fn = getattr(self.model, "get_sentence_embedding_dimension", None)
        self.dim = int(dim_fn() if dim_fn else self.model.encode(["x"]).shape[1])
        self.batch_size = batch_size
        low = model_name.lower()
        self.query_prefix = next((p for key, p in self.QUERY_PREFIXES.items() if key in low), "")
        self.doc_prefix = "passage: " if "e5" in low else ""

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        vecs = self.model.encode(
            [self.doc_prefix + t for t in texts], batch_size=self.batch_size,
            normalize_embeddings=True, show_progress_bar=False, convert_to_numpy=True,
        )
        return np.asarray(vecs, dtype=np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        vec = self.model.encode([self.query_prefix + text], normalize_embeddings=True,
                                show_progress_bar=False, convert_to_numpy=True)
        return np.asarray(vec[0], dtype=np.float32)


def build_embedder(model_name: str) -> Embedder:
    """Return the requested embedder, falling back to hashing if the model can't be loaded."""
    if model_name.startswith("hashing"):
        dim = int(model_name.split("-")[1]) if "-" in model_name else 1024
        return HashingEmbedder(dim)
    try:
        return SentenceTransformerEmbedder(model_name)
    except Exception as e:  # ImportError, no internet for first download, etc.
        log.warning("Falling back to HashingEmbedder (could not load %s: %s)", model_name, e)
        return HashingEmbedder()
