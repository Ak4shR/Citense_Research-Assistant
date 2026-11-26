"""Claim verification: NLI entailment, evidence-quote alignment, quote and number checks.

Hallucination prevention in Citense is layered. Each layer catches a different failure:

1. **Evidence-only answering** (prompt + refusal when retrieval finds nothing relevant).
2. **Citation validation** - markers must point to a real, provided source.
3. **Lexical support** - the claim's content words and numbers must appear in its cited source.
4. **Number verification** - every number in a sentence must occur in *that sentence's* cited
   source, not just somewhere in the context (catches mis-attributed or invented figures).
5. **Quote verification** - text the model puts in "quotation marks" must exist verbatim.
6. **NLI entailment** - a Natural Language Inference cross-encoder reads (evidence, claim) and
   predicts *entailment / neutral / contradiction*. This catches paraphrased claims that
   lexical overlap misses and, crucially, claims that *contradict* their source.

The NLI model (``cross-encoder/nli-deberta-v3-xsmall``, ~70M parameters) runs on CPU. If it
can't be loaded, a transparent lexical fallback keeps the pipeline working.
"""
from __future__ import annotations

import logging
import math
import re
from typing import Optional, Protocol

from ..ingest.text_utils import content_overlap, split_sentences, tokenize

log = logging.getLogger(__name__)

_NUM_RE = re.compile(r"(?<![\w.@])(\d+(?:\.\d+)?)(?![\w@])")
_QUOTE_RE = re.compile(r"[\"“”]([^\"“”]{12,300})[\"“”]")
_NEGATION = {"not", "no", "never", "without", "fails", "failed", "cannot", "neither", "nor", "worse", "decrease",
             "decreases", "reduced", "lower", "hurts"}


class NLIScorer(Protocol):
    name: str

    def score(self, premise: str, hypothesis: str) -> tuple[float, float]:
        """Return (P(entailment), P(contradiction))."""
        ...


class LexicalNLI:
    """Fallback: entailment ~ content overlap; contradiction ~ negation mismatch on shared content."""

    name = "lexical"

    def score(self, premise: str, hypothesis: str) -> tuple[float, float]:
        ent = content_overlap(hypothesis, premise)
        # compare negation only against the single premise sentence that matches the claim best
        sents = split_sentences(premise) or [premise]
        best = max(sents, key=lambda x: content_overlap(hypothesis, x))
        h = set(re.findall(r"[a-z]+", hypothesis.lower()))
        p = set(re.findall(r"[a-z]+", best.lower()))
        neg_h, neg_p = bool(h & _NEGATION), bool(p & _NEGATION)
        contra = 0.6 if content_overlap(hypothesis, best) > 0.6 and neg_h != neg_p else 0.0
        return ent, contra


class CrossEncoderNLI:
    def __init__(self, model_name: str = "cross-encoder/nli-deberta-v3-xsmall"):
        from sentence_transformers import CrossEncoder

        self.model = CrossEncoder(model_name, max_length=512)
        self.name = model_name
        id2label = {}
        try:
            id2label = {int(k): v.lower() for k, v in self.model.model.config.id2label.items()}
        except Exception:  # pragma: no cover - model specific
            pass
        labels = [id2label.get(i, "") for i in range(3)]
        # the cross-encoder/nli-* models use contradiction, entailment, neutral
        self.ent_idx = labels.index("entailment") if "entailment" in labels else 1
        self.con_idx = labels.index("contradiction") if "contradiction" in labels else 0

    def score(self, premise: str, hypothesis: str) -> tuple[float, float]:
        out = self.model.predict([(premise, hypothesis)], show_progress_bar=False)[0]
        try:
            logits = [float(x) for x in out]
        except TypeError:  # single-score model (not an NLI head): treat as entailment logit
            return 1.0 / (1.0 + math.exp(-float(out))), 0.0
        if len(logits) < 3:
            return 1.0 / (1.0 + math.exp(-logits[0])), 0.0
        exps = [math.exp(x - max(logits)) for x in logits]
        total = sum(exps)
        probs = [e / total for e in exps]
        return probs[self.ent_idx], probs[self.con_idx]


def build_nli(name: str) -> Optional[NLIScorer]:
    if name in ("none", ""):
        return None
    if name == "lexical":
        return LexicalNLI()
    try:
        return CrossEncoderNLI(name)
    except Exception as e:  # ImportError, offline, etc.
        log.warning("NLI model %s unavailable (%s); using lexical NLI", name, e)
        return LexicalNLI()


# --------------------------------------------------------------------------- helpers
def best_evidence(claim: str, source_text: str, window: int = 2) -> tuple[str, float]:
    """Find the sentence window in the source that best supports the claim (the 'evidence quote')."""
    sents = [s for s in split_sentences(source_text) if s.count("|") < 2] or [source_text]
    best, best_score = sents[0], -1.0
    for i in range(len(sents)):
        for w in range(1, window + 1):
            span = " ".join(sents[i:i + w])
            sc = content_overlap(claim, span) - 0.02 * (w - 1)  # prefer the shortest exact evidence
            if sc > best_score + 1e-9:
                best, best_score = span, sc
    # tables: allow a row that contains the claim's numbers
    for line in source_text.splitlines():
        if line.count("|") >= 2:
            sc = content_overlap(claim, line)
            if sc > best_score:
                best, best_score = line.strip(), sc
    return best[:600], max(best_score, 0.0)


def _norm_num(n: str) -> str:
    return n.rstrip("0").rstrip(".") if "." in n else n


def numbers_in(text: str) -> set[str]:
    out = set()
    for m in _NUM_RE.finditer(re.sub(r"\[\d+(?:\s*[,;\-–]\s*\d+)*\]", " ", text)):
        n = m.group(1)
        if "." not in n and (len(n) == 4 and n.startswith(("19", "20")) or float(n) < 10):
            continue  # years and small counts are noise
        out.add(_norm_num(n))
    return out


def unsupported_numbers(claim: str, cited_sources: list[str]) -> list[str]:
    src: set[str] = set()
    for s in cited_sources:
        src |= {_norm_num(m.group(1)) for m in _NUM_RE.finditer(s)}
    return sorted(numbers_in(claim) - src)


def verify_quotes(answer: str, sources: list[str]) -> list[str]:
    """Return quoted passages in the answer that do not appear (near-)verbatim in any source."""
    hay = [re.sub(r"\s+", " ", s).lower() for s in sources]
    bad = []
    for m in _QUOTE_RE.finditer(answer):
        q = re.sub(r"\s+", " ", m.group(1)).strip().lower().rstrip(".,;")
        if len(tokenize(q)) < 3:
            continue
        if not any(q in h for h in hay) and max((content_overlap(q, h) for h in hay), default=0) < 0.95:
            bad.append(m.group(1).strip())
    return bad
