"""Evaluation metrics, implemented transparently so you can see exactly what is measured.

Retrieval (document level, binary relevance):
    hit@k        1 if any relevant doc appears in the top-k
    recall@k     share of relevant docs found in the top-k
    precision@k  share of the top-k that is relevant
    MRR          1 / rank of the first relevant doc
    nDCG@k       rank-discounted gain, normalised by the ideal ranking

Generation:
    faithfulness        share of answer sentences supported by their cited source (from guardrails)
    context_precision   rank-weighted precision of retrieved contexts (RAGAS-style)
    citation_precision  share of cited sources that belong to a relevant document
    answer_relevancy    cosine similarity between question and answer embeddings
    keyword_recall      share of expected key terms present in the answer
    answer_f1           token-level F1 against a reference answer (SQuAD-style)
"""
from __future__ import annotations

import math
from collections import Counter
from typing import Optional, Sequence

import numpy as np

from ..ingest.text_utils import tokenize


def dedupe(seq: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(seq))


def hit_at_k(ranked: Sequence[str], relevant: set[str], k: int) -> float:
    return 1.0 if any(d in relevant for d in ranked[:k]) else 0.0


def recall_at_k(ranked: Sequence[str], relevant: set[str], k: int) -> float:
    if not relevant:
        return 0.0
    return len(set(ranked[:k]) & relevant) / len(relevant)


def precision_at_k(ranked: Sequence[str], relevant: set[str], k: int) -> float:
    top = ranked[:k]
    return sum(d in relevant for d in top) / len(top) if top else 0.0


def mrr(ranked: Sequence[str], relevant: set[str]) -> float:
    for i, d in enumerate(ranked, start=1):
        if d in relevant:
            return 1.0 / i
    return 0.0


def ndcg_at_k(ranked: Sequence[str], relevant: set[str], k: int) -> float:
    dcg = sum(1.0 / math.log2(i + 1) for i, d in enumerate(ranked[:k], start=1) if d in relevant)
    ideal = sum(1.0 / math.log2(i + 1) for i in range(1, min(len(relevant), k) + 1))
    return dcg / ideal if ideal else 0.0


def retrieval_scores(ranked_docs: Sequence[str], relevant: set[str], k: int) -> dict[str, float]:
    ranked = dedupe(ranked_docs)
    return {
        f"hit@{k}": hit_at_k(ranked, relevant, k),
        f"recall@{k}": recall_at_k(ranked, relevant, k),
        f"precision@{k}": precision_at_k(ranked, relevant, k),
        "mrr": mrr(ranked, relevant),
        f"ndcg@{k}": ndcg_at_k(ranked, relevant, k),
    }


def context_precision(context_doc_ids: Sequence[str], relevant: set[str]) -> float:
    """Average precision over the retrieved list (RAGAS 'context precision' with known labels)."""
    hits, total = 0, 0.0
    for i, d in enumerate(context_doc_ids, start=1):
        if d in relevant:
            hits += 1
            total += hits / i
    return total / hits if hits else 0.0


def citation_precision(cited_doc_ids: Sequence[str], relevant: set[str]) -> Optional[float]:
    if not cited_doc_ids:
        return None
    return sum(d in relevant for d in cited_doc_ids) / len(cited_doc_ids)


def keyword_recall(answer: str, keywords: Sequence[str]) -> Optional[float]:
    if not keywords:
        return None
    low = answer.lower()
    return sum(k.lower() in low for k in keywords) / len(keywords)


def token_f1(prediction: str, reference: str) -> Optional[float]:
    if not reference.strip():
        return None
    p, r = tokenize(prediction), tokenize(reference)
    if not p or not r:
        return 0.0
    common = Counter(p) & Counter(r)
    same = sum(common.values())
    if same == 0:
        return 0.0
    prec, rec = same / len(p), same / len(r)
    return 2 * prec * rec / (prec + rec)


def answer_relevancy(question: str, answer: str, embedder=None) -> float:
    if embedder is None:
        q, a = set(tokenize(question)), set(tokenize(answer))
        return len(q & a) / len(q) if q else 0.0
    qv = embedder.embed_query(question)
    av = embedder.embed_documents([answer])[0]
    return float(np.clip(np.dot(qv, av), 0.0, 1.0))
