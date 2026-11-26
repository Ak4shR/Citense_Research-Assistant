"""Small, dependency-free text helpers used by chunking, BM25, guardrails and evaluation."""
from __future__ import annotations

import hashlib
import re
import unicodedata

STOPWORDS = frozenset(
    """a about above after again against all also am an and any are as at be because been before being
    below between both but by can could did do does doing down during each few for from further had has
    have having he her here hers herself him himself his how i if in into is it its itself just me more
    most my myself no nor not now of off on once only or other our ours ourselves out over own same she
    should so some such than that the their theirs them themselves then there these they this those
    through to too under until up very was we were what when where which while who whom why will with
    would you your yours yourself yourselves et al via using use used based show shows shown paper
    propose proposed approach method results result study studies however thus therefore within across
    among per vs""".split()
)

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-@.][a-z0-9]+)*")
_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\[(\"'])")
_ABBREV = ("e.g.", "i.e.", "et al.", "Fig.", "fig.", "Eq.", "eq.", "Sec.", "vs.", "approx.", "No.", "Tab.")


def normalize_text(text: str) -> str:
    """Unicode-normalise and clean whitespace / PDF artefacts."""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("­", "")  # soft hyphen
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # de-hyphenate line breaks
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def tokenize(text: str, remove_stopwords: bool = True) -> list[str]:
    """Lower-case word tokenizer that keeps tokens like ``ndcg@10``, ``gpt-4`` and ``3.5``."""
    tokens = _TOKEN_RE.findall(text.lower())
    if remove_stopwords:
        tokens = [t for t in tokens if t not in STOPWORDS and len(t) > 1]
    return tokens


def split_sentences(text: str) -> list[str]:
    """Rule-based sentence splitter that is robust to common academic abbreviations."""
    if not text.strip():
        return []
    protected = text
    for abbr in _ABBREV:  # hide the abbreviation's dots so they don't end a sentence
        protected = protected.replace(abbr, abbr.replace(".", "\x00"))
    parts = []
    for block in re.split(r"\n{2,}", protected):
        block = block.replace("\n", " ").strip()
        if block:
            parts.extend(_SENT_SPLIT_RE.split(block))
    out = []
    for p in parts:
        p = p.replace("\x00", ".").strip()
        if p:
            out.append(p)
    return out


def word_count(text: str) -> int:
    return len(text.split())


def stable_id(*parts: str, length: int = 12) -> str:
    h = hashlib.sha1("||".join(parts).encode("utf-8")).hexdigest()
    return h[:length]


def content_overlap(claim: str, evidence: str) -> float:
    """Share of the claim's content words (and numbers) that also appear in the evidence.

    This is a cheap, transparent proxy for *entailment*: a sentence whose key terms and
    numbers cannot be found in its cited source is likely unsupported.
    Numbers are weighted double because hallucinated figures are the most harmful error.
    """
    claim_toks = tokenize(claim)
    if not claim_toks:
        return 1.0
    ev = set(tokenize(evidence))
    ev_stems = {t[:6] for t in ev}
    score = 0.0
    total = 0.0
    for t in claim_toks:
        w = 2.0 if any(ch.isdigit() for ch in t) else 1.0
        total += w
        if t in ev or (len(t) > 6 and t[:6] in ev_stems):
            score += w
    return score / total if total else 1.0


def truncate(text: str, n_chars: int = 300) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= n_chars else text[: n_chars - 1].rsplit(" ", 1)[0] + "…"
