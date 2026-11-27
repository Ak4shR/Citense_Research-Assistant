"""Hybrid retriever: BM25 + dense vectors -> Reciprocal Rank Fusion -> cross-encoder rerank.

Pipeline for one query::

    query --BM25-------> top-N  \
                                 >-- RRF fusion --> top-M --> cross-encoder --> top-k
    query --embedding--> top-N  /

Every :class:`RetrievedChunk` keeps all intermediate scores and ranks so the UI can
explain *why* a passage was retrieved.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Iterable, Optional

import numpy as np

from ..schemas import Chunk, Document, RetrievedChunk
from ..store.database import Database
from .bm25 import BM25Index
from .embeddings import Embedder
from .fusion import reciprocal_rank_fusion
from .reranker import NoReranker, Reranker
from .vector_index import VectorIndex

log = logging.getLogger(__name__)


@dataclass
class RetrievalConfig:
    mode: str = "hybrid"  # hybrid | dense | bm25
    candidates: int = 30
    rerank_top_n: int = 20
    top_k: int = 6
    rrf_k: int = 60
    dense_weight: float = 1.0
    bm25_weight: float = 1.0
    use_reranker: bool = True


@dataclass
class RetrievalResult:
    chunks: list[RetrievedChunk]
    timings_ms: dict[str, float] = field(default_factory=dict)


class HybridRetriever:
    def __init__(self, db: Database, embedder: Embedder, reranker: Optional[Reranker] = None):
        self.db = db
        self.embedder = embedder
        self.reranker = reranker or NoReranker()
        self.chunks: list[Chunk] = []
        self.docs: dict[str, Document] = {}
        self.vindex = VectorIndex(embedder.dim)
        self.bm25 = BM25Index()
        self._doc_rows: dict[str, np.ndarray] = {}
        self._lock = threading.RLock()  # one shared index serves every visitor's session thread

    # ------------------------------------------------------------------ indexing
    def _index_text(self, c: Chunk) -> str:
        doc = self.docs.get(c.doc_id)
        return f"{c.header(doc.title if doc else '')}\n{c.text}"

    def embed_missing(self, batch_size: int = 64, progress=None) -> int:
        """Embed chunks that have no vector for the current embedding model yet."""
        missing = self.db.chunks_missing_embeddings(self.embedder.name)
        if not missing:
            return 0
        self.docs = {d.doc_id: d for d in self.db.list_documents()}
        for start in range(0, len(missing), batch_size):
            batch = missing[start:start + batch_size]
            vecs = self.embedder.embed_documents([self._index_text(c) for c in batch])
            self.db.save_embeddings([c.chunk_id for c in batch], vecs, self.embedder.name)
            if progress:
                progress(min(start + batch_size, len(missing)) / len(missing))
        return len(missing)

    def refresh(self, progress=None) -> None:
        """(Re)load everything from the database and rebuild both indexes."""
        with self._lock:
            self._refresh(progress)

    def _refresh(self, progress=None) -> None:
        t0 = time.perf_counter()
        self.docs = {d.doc_id: d for d in self.db.list_documents()}
        self.embed_missing(progress=progress)
        self.chunks = self.db.list_chunks()
        by_id = {c.chunk_id: i for i, c in enumerate(self.chunks)}
        ids, mat = self.db.load_embeddings(self.embedder.name)
        # align embedding rows with self.chunks order
        vecs = np.zeros((len(self.chunks), self.embedder.dim), dtype=np.float32)
        for cid, row in zip(ids, mat):
            if cid in by_id:
                vecs[by_id[cid]] = row
        self.vindex = VectorIndex(self.embedder.dim)
        self.vindex.build([c.chunk_id for c in self.chunks], vecs)
        self.bm25.build([self._index_text(c) for c in self.chunks])
        rows: dict[str, list[int]] = {}
        for i, c in enumerate(self.chunks):
            rows.setdefault(c.doc_id, []).append(i)
        self._doc_rows = {d: np.asarray(r) for d, r in rows.items()}
        log.info("Indexed %d chunks from %d docs in %.0f ms", len(self.chunks), len(self.docs),
                 (time.perf_counter() - t0) * 1000)

    def _mask(self, doc_ids: Optional[Iterable[str]], year_range: Optional[tuple[int, int]]) -> Optional[np.ndarray]:
        if not doc_ids and not year_range:
            return None
        allowed_docs = set(doc_ids) if doc_ids else set(self.docs)
        if year_range:
            lo, hi = year_range
            allowed_docs = {d for d in allowed_docs if self.docs.get(d) and self.docs[d].year is not None
                            and lo <= self.docs[d].year <= hi}
        mask = np.zeros(len(self.chunks), dtype=bool)
        for d in allowed_docs:
            if d in self._doc_rows:
                mask[self._doc_rows[d]] = True
        return mask

    # ------------------------------------------------------------------ search
    def retrieve(self, query: str, config: Optional["RetrievalConfig"] = None, doc_ids: Optional[Iterable[str]] = None,
                 year_range: Optional[tuple[int, int]] = None, extra_queries: Optional[list[str]] = None,
                 hyde_passages: Optional[list[str]] = None) -> "RetrievalResult":
        with self._lock:
            return self._retrieve(query, config, doc_ids, year_range, extra_queries, hyde_passages)

    def _retrieve(
        self,
        query: str,
        config: Optional[RetrievalConfig] = None,
        doc_ids: Optional[Iterable[str]] = None,
        year_range: Optional[tuple[int, int]] = None,
        extra_queries: Optional[list[str]] = None,
        hyde_passages: Optional[list[str]] = None,
    ) -> RetrievalResult:
        """Hybrid search for ``query``.

        ``extra_queries`` (from LLM query rewriting) are searched with both BM25 and dense
        retrieval; ``hyde_passages`` (hypothetical answers, HyDE) are searched with dense
        retrieval only. Every ranked list is fused with Reciprocal Rank Fusion, and the
        fused candidates are reranked against the *original* question.
        """
        cfg = config or RetrievalConfig()
        timings: dict[str, float] = {}
        if not self.chunks or not query.strip():
            return RetrievalResult([], timings)
        mask = self._mask(doc_ids, year_range)
        if mask is not None and not mask.any():
            return RetrievalResult([], timings)

        queries = [query] + [q for q in (extra_queries or []) if q and q.strip() and q.strip() != query.strip()]
        rankings: dict[str, list[int]] = {}
        weights: dict[str, float] = {}
        dense_score: dict[int, float] = {}
        bm25_score: dict[int, float] = {}
        dense_rank: dict[int, int] = {}
        bm25_rank: dict[int, int] = {}

        if cfg.mode in ("hybrid", "dense"):
            t = time.perf_counter()
            for qi, q in enumerate(queries):
                hits = self.vindex.search(self.embedder.embed_query(q), cfg.candidates, allowed=mask)
                rankings[f"dense{qi}"] = [i for i, _ in hits]
                weights[f"dense{qi}"] = cfg.dense_weight * (1.0 if qi == 0 else 0.7)
                for r, (i, sc) in enumerate(hits, start=1):
                    dense_score[i] = max(dense_score.get(i, -1.0), sc)
                    dense_rank[i] = min(dense_rank.get(i, 10**9), r)
            for hi, passage in enumerate(p for p in (hyde_passages or []) if p and p.strip()):
                vec = self.embedder.embed_documents([passage])[0]  # a passage lives in document space
                hits = self.vindex.search(vec, cfg.candidates, allowed=mask)
                rankings[f"hyde{hi}"] = [i for i, _ in hits]
                weights[f"hyde{hi}"] = cfg.dense_weight * 0.8
            timings["dense"] = (time.perf_counter() - t) * 1000
        if cfg.mode in ("hybrid", "bm25"):
            t = time.perf_counter()
            for qi, q in enumerate(queries):
                hits = self.bm25.search(q, cfg.candidates, allowed=mask)
                rankings[f"bm25{qi}"] = [i for i, _ in hits]
                weights[f"bm25{qi}"] = cfg.bm25_weight * (1.0 if qi == 0 else 0.7)
                for r, (i, sc) in enumerate(hits, start=1):
                    bm25_score[i] = max(bm25_score.get(i, 0.0), sc)
                    bm25_rank[i] = min(bm25_rank.get(i, 10**9), r)
            timings["bm25"] = (time.perf_counter() - t) * 1000

        t = time.perf_counter()
        fused = reciprocal_rank_fusion(rankings, weights=weights, k=cfg.rrf_k)
        timings["fusion"] = (time.perf_counter() - t) * 1000

        candidates = fused[: max(cfg.rerank_top_n, cfg.top_k)]
        results: list[RetrievedChunk] = []
        for i, fscore in candidates:
            c = self.chunks[i]
            doc = self.docs.get(c.doc_id)
            results.append(
                RetrievedChunk(
                    chunk=c, title=doc.title if doc else c.doc_id, year=doc.year if doc else None,
                    score=fscore, fused_score=fscore,
                    dense_score=dense_score.get(i), bm25_score=bm25_score.get(i),
                    dense_rank=dense_rank.get(i), bm25_rank=bm25_rank.get(i),
                )
            )

        if cfg.use_reranker and not isinstance(self.reranker, NoReranker) and results:
            t = time.perf_counter()
            scores = self.reranker.score(query, [f"{r.title}. {r.chunk.text}" for r in results])
            for r, s in zip(results, scores):
                r.rerank_score = float(s)
                r.score = float(s)
            results.sort(key=lambda r: -r.score)
            timings["rerank"] = (time.perf_counter() - t) * 1000

        return RetrievalResult(results[: cfg.top_k], timings)
