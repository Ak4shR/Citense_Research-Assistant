"""LLM-based structured data extraction with Pydantic validation, self-repair and source
verification, falling back to rule-based extraction when no LLM is available.

Flow::

    paper text --select relevant sections--> prompt + JSON schema --> LLM (JSON mode)
        --> parse JSON --> Pydantic validate (per record) --(errors?)--> one repair retry
        --> verify each number's evidence sentence exists in the paper --> PaperExtraction
"""
from __future__ import annotations

import logging
import re
from typing import Any, Optional

from pydantic import BaseModel, Field, ValidationError

from decimal import Decimal
from ..llm.clients import LLMClient, LLMError, Message, parse_json_response
from ..rag.prompts import EXTRACT_SYSTEM, EXTRACT_USER
from ..schemas import Chunk, PaperExtraction, ResultRecord
from .heuristics import heuristic_extract, normalize_dataset

log = logging.getLogger(__name__)

PRIORITY_SECTIONS = ("abstract", "result", "experiment", "evaluation", "conclusion", "limitation", "discussion",
                     "method", "approach", "introduction", "setup")


class _LLMResult(BaseModel):
    method: str
    dataset: str
    metric: str
    value: float
    evidence: str = ""


class _LLMExtraction(BaseModel):
    """The schema the LLM is asked to fill (subset of PaperExtraction)."""

    objective: str = ""
    methods: list[str] = Field(default_factory=list)
    datasets: list[str] = Field(default_factory=list)
    sample_size: Optional[int] = None
    key_findings: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    results: list[_LLMResult] = Field(default_factory=list)


def llm_schema() -> dict[str, Any]:
    return _LLMExtraction.model_json_schema()


def select_text(chunks: list[Chunk], full_text: str, max_chars: int = 12000) -> str:
    """Pick the most informative sections first so long papers fit the context window."""
    if not chunks:
        return full_text[:max_chars]

    def prio(c: Chunk) -> int:
        sec = c.section.lower()
        for i, key in enumerate(PRIORITY_SECTIONS):
            if key in sec:
                return i
        return len(PRIORITY_SECTIONS) + (0 if c.index < 3 else 1)

    picked, total = [], 0
    for c in sorted(chunks, key=lambda c: (prio(c), c.index)):
        if total + len(c.text) > max_chars:
            continue
        picked.append(c)
        total += len(c.text)
    picked.sort(key=lambda c: c.index)
    return "\n\n".join(f"[{c.section or 'Text'} | p.{c.page}]\n{c.text}" for c in picked)


def verify_evidence(record: ResultRecord, full_text: str, raw_value: float) -> bool:
    """A result is *verified* when its evidence sentence occurs in the paper and contains the number."""
    ev = re.sub(r"\s+", " ", record.evidence).strip().lower()
    if len(ev) < 10:
        return False
    hay = re.sub(r"\s+", " ", full_text).lower()
    numbers = re.findall(r"(?<![\w.,+−-])[+−-]?\d+(?:\.\d+)?(?!\w|[.,]\d)", ev)
    return ev in hay and any(Decimal(n.replace("−", "-")) == Decimal(str(raw_value)) for n in numbers)


def located_results(extraction: PaperExtraction, chunks: list[Chunk]) -> PaperExtraction:
    """Revalidate cached and heuristic records before reporting or comparing them."""
    pages = [(c.page, " ".join(c.text.lower().split())) for c in chunks]
    output = extraction.model_copy(deep=True)
    for r in output.results:
        quote = " ".join(r.evidence.lower().split())
        page = next((n for n, text in pages if n > 0 and quote in text), None)
        # Ambiguous multi-value passages cannot reliably bind a method to its score.
        values = re.findall(r"(?<![\w.,+−-])[+−-]?\d+(?:\.\d+)?(?!\w|[.,]\d)", quote)
        labels = (r.method, r.dataset, r.metric)
        r.verified = bool(r.verified and page and len(values) == 1 and verify_evidence(r, quote, r.value)
                          and all(re.search(r"(?<!\w)" + re.escape(label.lower()) + r"(?!\w)", quote)
                                  for label in labels))
        r.page = page
    return output


def _records(raw_results: list[Any], full_text: str, warnings: list[str]) -> list[ResultRecord]:
    out: list[ResultRecord] = []
    for i, r in enumerate(raw_results or []):
        try:
            item = _LLMResult.model_validate(r)
            rec = ResultRecord(method=item.method, dataset=normalize_dataset(item.dataset), metric=item.metric,
                               value=item.value, evidence=item.evidence[:600])
        except (ValidationError, ValueError) as e:
            msg = e.errors()[0]["msg"] if isinstance(e, ValidationError) else str(e)
            warnings.append(f"Dropped result #{i + 1}: {msg}")
            continue
        rec.verified = verify_evidence(rec, full_text, item.value)
        out.append(rec)
    unverified = sum(not r.verified for r in out)
    if unverified:
        warnings.append(f"{unverified} result(s) could not be verified against the paper text.")
    return out


def llm_extract(llm: LLMClient, doc_id: str, title: str, chunks: list[Chunk], full_text: str,
                year: Optional[int] = None, max_retries: int = 1) -> PaperExtraction:
    text = select_text(chunks, full_text)
    messages = [Message("system", EXTRACT_SYSTEM), Message("user", EXTRACT_USER.format(title=title, text=text))]
    schema = llm_schema()
    last_err = ""
    for attempt in range(max_retries + 1):
        raw = llm.generate(messages, temperature=0.0, max_tokens=1800, json_schema=schema)
        try:
            data = parse_json_response(raw)
            if not isinstance(data, dict):
                raise ValueError("Top-level JSON must be an object")
            warnings: list[str] = []
            results = _records(data.pop("results", []) or [], full_text, warnings)
            base = _LLMExtraction.model_validate({**data, "results": []})
            return PaperExtraction(
                doc_id=doc_id, title=title, year=year, objective=base.objective[:1000], methods=base.methods,
                datasets=[normalize_dataset(d) for d in base.datasets], sample_size=base.sample_size,
                key_findings=base.key_findings, limitations=base.limitations, results=results,
                extractor=f"llm:{llm.name}", warnings=warnings,
            )
        except (ValueError, ValidationError) as e:
            last_err = str(e)[:800]
            log.info("Extraction attempt %d failed validation", attempt + 1)
            messages = messages + [
                Message("assistant", raw[:4000]),
                Message("user", f"Your output failed validation: {last_err}\nReturn ONLY a corrected JSON object."),
            ]
    raise LLMError("Extraction response failed validation.")


def extract_paper(llm: Optional[LLMClient], doc_id: str, title: str, chunks: list[Chunk], full_text: str,
                  year: Optional[int] = None) -> PaperExtraction:
    """Best available extraction: LLM when possible, heuristics otherwise (or to fill gaps)."""
    heur = heuristic_extract(doc_id, title, full_text, year)
    if llm is None or llm.is_extractive:
        return heur
    try:
        ex = llm_extract(llm, doc_id, title, chunks, full_text, year)
    except LLMError:
        heur.warnings.append("LLM extraction unavailable. Used rule-based extraction.")
        return heur
    if not ex.results and heur.results:
        ex.results = heur.results
        ex.warnings.append("LLM found no quantitative results; filled with rule-based results.")
        ex.extractor += "+heuristic"
    if ex.sample_size is None and heur.sample_size is not None:
        ex.sample_size = heur.sample_size
    if not ex.datasets:
        ex.datasets = heur.datasets
    return ex
