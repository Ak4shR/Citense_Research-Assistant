"""Fact-checking without a local NLI model: one batched LLM call judges which retrieved passages support each claim
of an answer, and the result is served to the existing fact-checker through the NLI interface
(``score(premise, hypothesis) -> (P(entailment), P(contradiction))``).

So the guardrails stay exactly the same (numbers must appear in the cited passage, quotes must match, citations
are repaired or claims removed); only the "does this passage support this claim?" signal comes from the hosted
model instead of a local DeBERTa. If the judge call fails, scoring falls back to lexical overlap.
"""
from __future__ import annotations

from ..observability.calls import role

import logging
import re
import threading
import time
from contextlib import contextmanager
from typing import Optional

from ..llm.clients import LLMClient, LLMError, Message, parse_json_response
from ..rag.guardrails import _MARKER_RE, _units
from ..rag.prompts import INSUFFICIENT
from ..rag.pipeline import PreparedQuery, RAGPipeline
from ..rag.verification import LexicalNLI
from ..schemas import GroundedAnswer, RetrievedChunk

log = logging.getLogger(__name__)

JUDGE_SYSTEM = """You are a meticulous fact-checker for a research assistant.
You get numbered PASSAGES from papers and numbered CLAIMS. For every claim decide, using ONLY the passages:
- "supported": at least one passage states it (paraphrase is fine; every number must match the passage)
- "contradicted": a passage states the opposite or a different number for the same thing
- "unsupported": the passages do not establish it
List the passage numbers that support it (empty unless supported).
Return JSON: {"claims": [{"claim": <number>, "verdict": "supported|contradicted|unsupported", "passages": [<numbers>]}]}"""

SUPPORTED, CONTRADICTED, UNSUPPORTED = (0.95, 0.02), (0.03, 0.92), (0.05, 0.05)


def _norm(text: str) -> str:
    return " ".join(re.findall(r"\w+", _MARKER_RE.sub("", text).lower()))


def answer_claims(text: str) -> list[str]:
    """Claims as the fact-checker will see them (one per sentence, citation markers removed)."""
    out = []
    for unit in _units(text):
        for s in unit:
            c = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", _MARKER_RE.sub("", s)).strip()
            c = re.sub(r"\s+([.,;:!?])", r"\1", c)
            if c and not c.endswith(":"):
                out.append(c)
    return out


class JudgedNLI:
    """NLI scores looked up from the judge's verdicts for the answer currently being checked (per thread)."""

    name = "llm-judge"

    def __init__(self, llm: LLMClient, max_claims: int = 24):
        self.llm = llm
        self.max_claims = max_claims
        self._local = threading.local()
        self.lexical = LexicalNLI()

    # verdicts for this thread's answer: [(normalised claim, verdict, {supporting passage texts}, {all passages})]
    @property
    def _verdicts(self) -> Optional[list]:
        return getattr(self._local, "verdicts", None)

    def judge(self, answer: str, contexts: list[RetrievedChunk]) -> bool:
        """Judge every claim of ``answer`` against ``contexts`` in one call. Returns False if the judge failed."""
        self._local.verdicts = None
        if answer.strip() == INSUFFICIENT:
            return False
        return self._judge(answer_claims(answer)[: self.max_claims], contexts)

    @contextmanager
    def batch(self, drafts, contexts):
        """Share passage numbering only within a paper. Never truncate later cells."""
        claims = list(dict.fromkeys(c for d in drafts if d.strip() != INSUFFICIENT for c in answer_claims(d)))
        verdicts = []
        try:
            for start in range(0, len(claims), self.max_claims):
                if self._judge(claims[start:start + self.max_claims], contexts):
                    verdicts.extend(self._verdicts or [])
            self._local.verdicts = verdicts
            self._local.contexts = contexts
            yield
        finally:
            self._local.contexts = None
            self.clear()

    @role("judge")
    def _judge(self, claims, contexts):
        if not claims or not contexts or getattr(self.llm, "is_extractive", False):
            return False
        passages = "\n\n".join(f"[{i}] {rc.chunk.text[:1800]}" for i, rc in enumerate(contexts, 1))
        numbered = "\n".join(f"{i}. {c}" for i, c in enumerate(claims, 1))
        try:
            raw = self.llm.generate([Message("system", JUDGE_SYSTEM),
                                     Message("user", f"PASSAGES:\n{passages}\n\nCLAIMS:\n{numbered}")],
                                    temperature=0.0, max_tokens=min(1500, 60 * len(claims) + 200),
                                    json_schema={"type": "object"})
            data = parse_json_response(raw)
        except (LLMError, ValueError) as e:
            log.warning("Fact-check judge failed, using lexical checks")
            return False
        verdicts = []
        items = data.get("claims") if isinstance(data, dict) else None
        if not isinstance(items, list):
            return False
        seen = set()
        for item in items:
            if not isinstance(item, dict):
                return False
            n = item.get("claim")
            verdict = item.get("verdict")
            nums = item.get("passages")
            if (type(n) is not int or not 1 <= n <= len(claims) or n in seen
                    or verdict not in ("supported", "unsupported", "contradicted")
                    or not isinstance(nums, list)
                    or any(type(p) is not int or not 1 <= p <= len(contexts) for p in nums)
                    or bool(nums) != (verdict == "supported")):
                return False
            seen.add(n)
            supporting = {contexts[p - 1].chunk.text for p in nums}
            verdicts.append((_norm(claims[n - 1]), verdict, supporting))
        self._local.verdicts = verdicts
        return bool(verdicts)

    def clear(self) -> None:
        self._local.verdicts = None

    def _find(self, hypothesis: str):
        h = _norm(hypothesis)
        if not h or not self._verdicts:
            return None
        return next((v for v in self._verdicts if v[0] == h), None)

    def verdict(self, hypothesis: str, passage: str) -> Optional[str]:
        hit = self._find(hypothesis)
        if hit is None:
            return None
        _, verdict, supporting = hit
        if verdict == "supported" and passage not in supporting:
            return "unsupported"
        return verdict

    def score(self, premise: str, hypothesis: str) -> tuple[float, float]:
        hit = self._find(hypothesis)
        if hit is None:  # not judged (judge failed or claim not seen): lexical fallback, never a free pass
            ent, con = self.lexical.score(premise, hypothesis)
            return min(ent, 0.45), con
        _, verdict, supporting = hit
        in_support = any(premise.strip() and (premise.strip() in p or p in premise) for p in supporting)
        if verdict == "supported":
            return SUPPORTED if in_support else UNSUPPORTED
        if verdict == "contradicted":
            return CONTRADICTED
        return UNSUPPORTED


class JudgedPipeline(RAGPipeline):
    """RAG pipeline whose fact-check step first asks the hosted model to judge the draft's claims."""

    def finalize(self, prepared: PreparedQuery, raw_answer: str, gen_ms: float = 0.0,
                 strict: Optional[bool] = None) -> GroundedAnswer:
        if isinstance(self.nli, JudgedNLI) and getattr(self.nli._local, "contexts", None) is prepared.contexts:
            return super().finalize(prepared, raw_answer, gen_ms, strict=strict)
        if isinstance(self.nli, JudgedNLI):
            t = time.perf_counter()
            self.nli.judge(raw_answer, prepared.contexts)
            prepared.timings["judge"] = (time.perf_counter() - t) * 1000
        try:
            return super().finalize(prepared, raw_answer, gen_ms, strict=strict)
        finally:
            if isinstance(self.nli, JudgedNLI):
                self.nli.clear()
