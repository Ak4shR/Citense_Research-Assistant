"""Second-stage rerankers.

A *cross-encoder* reads the query and a passage together through one transformer and
outputs a relevance score. It is far more accurate than comparing two independent
embeddings (bi-encoder) but too slow to run over the whole corpus - so we run it only on
the top ~20 fused candidates ("retrieve-then-rerank").
"""
from __future__ import annotations

import logging
import math
from typing import Protocol

from ..ingest.text_utils import tokenize

log = logging.getLogger(__name__)


class Reranker(Protocol):
    name: str

    def score(self, query: str, passages: list[str]) -> list[float]: ...


class NoReranker:
    name = "none"

    def score(self, query: str, passages: list[str]) -> list[float]:
        return [0.0] * len(passages)


class LexicalReranker:
    """Dependency-free reranker: query-term coverage + proximity bonus, scaled to 0..1."""

    name = "lexical"

    def score(self, query: str, passages: list[str]) -> list[float]:
        q = tokenize(query)
        if not q:
            return [0.0] * len(passages)
        qset = set(q)
        out = []
        for p in passages:
            toks = tokenize(p)
            pset = set(toks)
            coverage = len(qset & pset) / len(qset)
            # proximity: smallest window containing >=2 distinct query terms
            positions = [i for i, t in enumerate(toks) if t in qset]
            prox = 0.0
            gaps = [b - a for a, b in zip(positions, positions[1:]) if toks[a] != toks[b]]
            if gaps:
                prox = 1.0 / (1.0 + math.log1p(min(gaps)))
            out.append(0.8 * coverage + 0.2 * prox)
        return out


class CrossEncoderReranker:
    def __init__(self, model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2", max_length: int = 512):
        from sentence_transformers import CrossEncoder

        self.model = CrossEncoder(model_name, max_length=max_length)
        self.name = model_name

    def score(self, query: str, passages: list[str]) -> list[float]:
        if not passages:
            return []
        logits = self.model.predict([(query, p) for p in passages], show_progress_bar=False)
        # squash logits to 0..1 so thresholds are interpretable
        return [1.0 / (1.0 + math.exp(-float(x))) for x in logits]


def build_reranker(model_name: str) -> Reranker:
    if model_name in ("none", ""):
        return NoReranker()
    if model_name == "lexical":
        return LexicalReranker()
    try:
        return CrossEncoderReranker(model_name)
    except Exception as e:
        log.warning("Falling back to LexicalReranker (could not load %s: %s)", model_name, e)
        return LexicalReranker()
