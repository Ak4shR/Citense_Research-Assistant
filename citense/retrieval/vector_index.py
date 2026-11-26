"""Dense vector index: FAISS when installed, NumPy brute force otherwise.

All vectors are L2-normalised, so inner product == cosine similarity. ``IndexFlatIP`` is
exact search; it comfortably handles ~100k chunks on a laptop. For millions of vectors
you would switch to an approximate index such as ``IndexHNSWFlat`` or ``IndexIVFFlat``.
"""
from __future__ import annotations

from typing import Optional

import numpy as np

try:  # optional dependency
    import faiss  # type: ignore

    HAS_FAISS = True
except Exception:  # pragma: no cover - depends on environment
    faiss = None
    HAS_FAISS = False


class VectorIndex:
    def __init__(self, dim: int, use_faiss: bool = True):
        self.dim = dim
        self.ids: list[str] = []
        self.matrix = np.zeros((0, dim), dtype=np.float32)
        self.use_faiss = use_faiss and HAS_FAISS
        self._faiss = None

    @property
    def backend(self) -> str:
        return "faiss" if self.use_faiss else "numpy"

    def __len__(self) -> int:
        return len(self.ids)

    def build(self, ids: list[str], vectors: np.ndarray) -> None:
        vectors = np.ascontiguousarray(vectors, dtype=np.float32)
        if len(ids) and vectors.shape != (len(ids), self.dim):
            raise ValueError(f"expected shape {(len(ids), self.dim)}, got {vectors.shape}")
        self.ids = list(ids)
        self.matrix = vectors if len(ids) else np.zeros((0, self.dim), dtype=np.float32)
        if self.use_faiss:
            self._faiss = faiss.IndexFlatIP(self.dim)
            if len(ids):
                self._faiss.add(self.matrix)

    def search(self, query: np.ndarray, k: int = 10, allowed: Optional[np.ndarray] = None) -> list[tuple[int, float]]:
        """Return ``[(row, cosine)]`` best-first. ``allowed`` is an optional boolean mask over rows."""
        n = len(self.ids)
        if n == 0 or k <= 0:
            return []
        q = np.asarray(query, dtype=np.float32).reshape(1, -1)
        if allowed is None and self._faiss is not None:
            scores, idx = self._faiss.search(q, min(k, n))
            return [(int(i), float(s)) for i, s in zip(idx[0], scores[0]) if i >= 0]
        sims = self.matrix @ q[0]
        if allowed is not None:
            sims = np.where(allowed, sims, -np.inf)
        k = min(k, int(np.isfinite(sims).sum()))
        if k == 0:
            return []
        top = np.argpartition(-sims, k - 1)[:k]
        top = top[np.argsort(-sims[top])]
        return [(int(i), float(sims[i])) for i in top]
