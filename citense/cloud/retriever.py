"""Hybrid retrieval inside Postgres: one `match_chunks` call per query fuses pgvector similarity and full-text
ranking (RRF); results from query rewrites / HyDE are fused again here, then reranked by a hosted cross-encoder.

Drop-in for :class:`citense.retrieval.retriever.HybridRetriever` (same ``retrieve`` signature), so the RAG pipeline
and every agent run unchanged on top of it.
"""
from __future__ import annotations

import logging
import time
from typing import Callable, Iterable, Optional

from ..retrieval.fusion import reciprocal_rank_fusion
from ..retrieval.retriever import RetrievalConfig, RetrievalResult
from ..schemas import Chunk, Document, RetrievedChunk
from .references import preferred
from .models import CloudflareModels, ModelError
from .supabase import Supabase, vector_literal

log = logging.getLogger(__name__)


def blend_weak_ranking(candidates, k):
    """Reserve two slots for consensus across rewrites while preserving the strongest direct hits."""
    if k < 5:
        return candidates
    leaders = candidates[:3]
    consensus = sorted(candidates, key=lambda item: -item[1])[:2]
    return list(dict.fromkeys(leaders + consensus + candidates))


class SupabaseRetriever:
    def __init__(self, db: Supabase, models: Optional[CloudflareModels],
                 documents: Callable[[list[str]], dict[str, Document]]):
        self.db = db
        self.models = models if models is not None and models.available else None
        self.documents = documents  # paper ids -> Document (title/year for citations and year filters)

    def _search(self, vec, text: str, ids: list[str], n: int) -> list[dict]:
        return self.db.rpc("match_chunks", {"query_embedding": vector_literal(vec) if vec is not None else None,
                                            "query_text": text, "paper_ids": ids, "match_count": n}) or []

    def retrieve(self, query: str, config: Optional[RetrievalConfig] = None, doc_ids: Optional[Iterable[str]] = None,
                 year_range: Optional[tuple[int, int]] = None, extra_queries: Optional[list[str]] = None,
                 hyde_passages: Optional[list[str]] = None) -> RetrievalResult:
        cfg = config or RetrievalConfig()
        timings: dict[str, float] = {}
        ids = [str(d) for d in (doc_ids or []) if d and str(d) != "__none__"]
        if not ids:  # the cloud API always searches an explicit set of papers (a project or a selection)
            return RetrievalResult([], timings)
        t = time.perf_counter()
        docs = self.documents(ids)
        timings["metadata"] = (time.perf_counter() - t) * 1000
        if year_range:
            lo, hi = year_range
            ids = [d for d in ids if d in docs and (docs[d].year is None or lo <= docs[d].year <= hi)]
            if not ids:
                return RetrievalResult([], timings)

        queries = [query] + [q for q in (extra_queries or []) if q and q != query][:3]
        hyde = [h for h in (hyde_passages or []) if h][:1]
        vecs = [None] * (len(queries) + len(hyde))
        if self.models is not None and cfg.mode != "bm25":
            t = time.perf_counter()
            try:
                vecs = list(self.models.embed(queries + hyde))
            except ModelError as e:  # keyword search still works without embeddings
                log.warning("Embedding failed, using keyword search only")
            timings["embed"] = (time.perf_counter() - t) * 1000
        n = max(cfg.candidates, cfg.top_k)
        t = time.perf_counter()
        ranked_lists: list[list[str]] = []
        rows: dict[str, dict] = {}
        def measured_search(vec, text):
            started = time.perf_counter()
            result = self._search(vec, text, ids, n)
            timings[f"search_{len(ranked_lists) + 1}"] = (time.perf_counter() - started) * 1000
            return result

        for i, q in enumerate(queries):
            vec = vecs[i] if cfg.mode != "bm25" else None
            text = q if cfg.mode != "dense" else ""
            res = measured_search(vec, text)
            ranked_lists.append([r["id"] for r in res])
            for r in res:
                rows.setdefault(r["id"], r)
        for j, _ in enumerate(hyde):  # hypothetical answer: semantic side only
            vec = vecs[len(queries) + j]
            if vec is not None:
                res = measured_search(vec, "")
                ranked_lists.append([r["id"] for r in res])
                for r in res:
                    rows.setdefault(r["id"], r)
        timings["search"] = (time.perf_counter() - t) * 1000
        if not rows:
            return RetrievalResult([], timings)
        if len(ranked_lists) > 1:
            fused = reciprocal_rank_fusion({f"q{i}": lst for i, lst in enumerate(ranked_lists)}, k=cfg.rrf_k)
        else:
            fused = [(cid, float(rows[cid]["score"])) for cid in ranked_lists[0]]
        candidates = [(cid, s) for cid, s in fused if cid in rows][: max(cfg.rerank_top_n, cfg.top_k)]

        rerank: dict[str, float] = {}
        if cfg.use_reranker and self.models is not None and len(candidates) > 1:
            t = time.perf_counter()
            try:
                scores = self.models.rerank(query, [rows[cid]["text"] for cid, _ in candidates])
                rerank = {cid: s for (cid, _), s in zip(candidates, scores)}
                candidates.sort(key=lambda x: -rerank.get(x[0], 0.0))
            except ModelError as e:
                log.warning("Reranking failed, keeping fused order")
            timings["rerank"] = (time.perf_counter() - t) * 1000

        if len(queries) > 1 and rerank and 0.02 <= max(rerank.values()) < 0.2:
            candidates = blend_weak_ranking(candidates, cfg.top_k)
        if cfg.conversation and len(ids) > 1:
            prior = preferred(cfg.original_question, cfg.conversation, {d: doc.title for d, doc in docs.items()})
            if prior:
                candidates.sort(key=lambda item: str(rows[item[0]]["paper_id"]) not in prior)

        out: list[RetrievedChunk] = []
        for cid, fused_score in candidates[: cfg.top_k]:
            r = rows[cid]
            doc = docs.get(str(r["paper_id"]))
            chunk = Chunk(chunk_id=cid, doc_id=str(r["paper_id"]), index=int(r.get("idx") or 0), text=r["text"],
                          page=int(r.get("page") or 1), section=r.get("section") or "")
            out.append(RetrievedChunk(
                chunk=chunk, title=doc.title if doc else "", year=doc.year if doc else None,
                score=rerank.get(cid, float(fused_score)), dense_score=r.get("dense_score"),
                dense_rank=r.get("dense_rank"), bm25_rank=r.get("keyword_rank"), fused_score=float(fused_score),
                rerank_score=rerank.get(cid)))
        return RetrievalResult(out, timings)
