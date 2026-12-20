"""Query transformation: LLM query rewriting and HyDE.

* **Query rewriting** - a user question is often vague ("does reranking help?"). The LLM
  writes several precise search queries that use the vocabulary papers actually use
  ("cross-encoder reranking answer faithfulness"), which raises recall.
* **HyDE** (Hypothetical Document Embeddings, Gao et al. 2022) - the LLM writes a short
  *hypothetical* passage that would answer the question. That passage is embedded and
  searched in "document space", which often matches real passages better than a short
  question does. The hypothetical text is only used for searching, never shown as an answer.

Both steps degrade gracefully: if the LLM is unavailable or returns junk, retrieval simply
falls back to the original question.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore

from ..ingest.text_utils import tokenize
from ..llm.clients import LLMClient, LLMError, Message, parse_json_response

log = logging.getLogger(__name__)

REWRITE_SYSTEM = """You turn a research question into search queries for a scientific paper search engine.
Write {n} different queries that use the technical vocabulary a paper would use (method names, metric names,
dataset names, synonyms). Each query is a short keyword-rich phrase, not a sentence. Do not answer the question.
Return JSON: {{"queries": ["...", "..."]}}"""

HYDE_SYSTEM = """Write one short paragraph (60-90 words) in the style of a scientific paper's results section that
would plausibly answer the question. It is only used to search for real papers, so do not hedge and do not cite.
Output only the paragraph."""


@dataclass
class TransformedQuery:
    original: str
    rewrites: list[str] = field(default_factory=list)
    hyde_passage: str = ""
    warnings: list[str] = field(default_factory=list)


def _clean_queries(raw: list, original: str, n: int) -> list[str]:
    seen = {original.strip().lower()}
    out: list[str] = []
    for q in raw:
        if not isinstance(q, str):
            continue
        q = re.sub(r"\s+", " ", q).strip().strip('"').strip()
        if not 3 <= len(q) <= 200 or q.lower() in seen or len(tokenize(q)) < 2:
            continue
        seen.add(q.lower())
        out.append(q)
        if len(out) >= n:
            break
    return out


def keyword_query(question: str) -> str:
    """Deterministic fallback rewrite: the question's content words (helps BM25)."""
    toks = tokenize(question)
    return " ".join(dict.fromkeys(toks))


def rewrite_queries(llm: LLMClient, question: str, n: int = 3) -> list[str]:
    if llm.is_extractive:
        kw = keyword_query(question)
        return [kw] if kw and kw != question.lower() else []
    raw = llm.generate([Message("system", REWRITE_SYSTEM.format(n=n)), Message("user", question)],
                       temperature=0.2, max_tokens=200, json_schema={})
    data = parse_json_response(raw)
    items = data.get("queries", []) if isinstance(data, dict) else data if isinstance(data, list) else []
    return _clean_queries(items, question, n)


def hyde_passage(llm: LLMClient, question: str) -> str:
    if llm.is_extractive:
        return ""
    text = llm.generate([Message("system", HYDE_SYSTEM), Message("user", question)],
                        temperature=0.3, max_tokens=180).strip()
    words = text.split()
    return " ".join(words[:140]) if len(words) >= 15 else ""


# One overlapping pair per process. Saturation keeps the serial path.
_overlap = BoundedSemaphore(1)


def transform_query(llm: LLMClient, question: str, use_rewriting: bool = True, use_hyde: bool = True,
                    n_rewrites: int = 3) -> TransformedQuery:
    if (use_rewriting and use_hyde and getattr(llm, "parallel_queries", False)
            and _overlap.acquire(blocking=False)):
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = pool.submit(_transform, llm, question, False, True, n_rewrites)
                primary = _transform(llm, question, True, False, n_rewrites)
                additional = pending.result()
            primary.hyde_passage = additional.hyde_passage
            primary.warnings.extend(additional.warnings)
            if hasattr(primary, "timings"):
                primary.timings.update(additional.timings)
            return primary
        finally:
            _overlap.release()
    return _transform(llm, question, use_rewriting, use_hyde, n_rewrites)


def _transform(llm: LLMClient, question: str, use_rewriting: bool, use_hyde: bool,
               n_rewrites: int) -> TransformedQuery:
    tq = TransformedQuery(original=question)
    if use_rewriting:
        try:
            tq.rewrites = rewrite_queries(llm, question, n_rewrites)
        except (LLMError, ValueError) as e:
            tq.warnings.append("Broader search was skipped for this question.")
            log.info("query rewriting failed")
    if use_hyde:
        try:
            tq.hyde_passage = hyde_passage(llm, question)
        except LLMError as e:
            tq.warnings.append("Broader search was partly skipped for this question.")
            log.info("HyDE failed")
    return tq
