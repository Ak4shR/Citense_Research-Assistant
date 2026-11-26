"""Okapi BM25 implemented from scratch with an inverted index (NumPy-vectorised scoring).

score(q, d) = sum_t IDF(t) * tf(t,d) * (k1 + 1) / (tf(t,d) + k1 * (1 - b + b * |d| / avgdl))
IDF(t)      = ln( (N - df(t) + 0.5) / (df(t) + 0.5) + 1 )

BM25 excels at exact terms - dataset names, acronyms, gene names, metric names - which
dense embeddings tend to blur. That is why Citense combines both (hybrid retrieval).
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Optional

import numpy as np

from ..ingest.text_utils import tokenize


class BM25Index:
    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.n_docs = 0
        self.doc_len = np.zeros(0, dtype=np.float32)
        self.avgdl = 0.0
        self.postings: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        self.idf: dict[str, float] = {}

    def __len__(self) -> int:
        return self.n_docs

    def build(self, texts: list[str]) -> None:
        tmp: dict[str, list[tuple[int, int]]] = defaultdict(list)
        lens = []
        for i, text in enumerate(texts):
            toks = tokenize(text)
            lens.append(len(toks))
            for term, tf in Counter(toks).items():
                tmp[term].append((i, tf))
        self.n_docs = len(texts)
        self.doc_len = np.asarray(lens, dtype=np.float32)
        self.avgdl = float(self.doc_len.mean()) if self.n_docs else 0.0
        self.postings = {
            t: (np.fromiter((d for d, _ in p), dtype=np.int64, count=len(p)),
                np.fromiter((f for _, f in p), dtype=np.float32, count=len(p)))
            for t, p in tmp.items()
        }
        n = self.n_docs
        self.idf = {t: math.log((n - len(p[0]) + 0.5) / (len(p[0]) + 0.5) + 1.0) for t, p in self.postings.items()}

    def scores(self, query: str) -> np.ndarray:
        out = np.zeros(self.n_docs, dtype=np.float32)
        if not self.n_docs:
            return out
        norm = self.k1 * (1 - self.b + self.b * self.doc_len / max(self.avgdl, 1e-9))
        for term in set(tokenize(query)):
            post = self.postings.get(term)
            if post is None:
                continue
            docs, tf = post
            out[docs] += self.idf[term] * tf * (self.k1 + 1) / (tf + norm[docs])
        return out

    def search(self, query: str, k: int = 10, allowed: Optional[np.ndarray] = None) -> list[tuple[int, float]]:
        s = self.scores(query)
        if allowed is not None:
            s = np.where(allowed, s, 0.0)
        nz = np.flatnonzero(s > 0)
        if nz.size == 0:
            return []
        k = min(k, nz.size)
        top = nz[np.argpartition(-s[nz], k - 1)[:k]]
        top = top[np.argsort(-s[top])]
        return [(int(i), float(s[i])) for i in top]
