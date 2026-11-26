"""Rank fusion.

Reciprocal Rank Fusion (Cormack et al., 2009):  RRF(d) = sum_r  w_r / (k + rank_r(d))

RRF only uses *ranks*, so it needs no score calibration between BM25 (unbounded) and
cosine similarity (-1..1). k=60 is the value from the original paper and works well.
"""
from __future__ import annotations


def reciprocal_rank_fusion(
    rankings: dict[str, list[int]],
    weights: dict[str, float] | None = None,
    k: int = 60,
) -> list[tuple[int, float]]:
    """``rankings`` maps retriever name -> list of item ids, best first.

    Returns ``[(item, fused_score)]`` sorted best first.
    """
    weights = weights or {}
    scores: dict[int, float] = {}
    for name, items in rankings.items():
        w = weights.get(name, 1.0)
        if w <= 0:
            continue
        for rank, item in enumerate(items, start=1):
            scores[item] = scores.get(item, 0.0) + w / (k + rank)
    return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
