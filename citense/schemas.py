"""Pydantic data models shared across Citense.

These models double as *guardrails*: anything produced by an LLM (answers, citations,
extracted study data) is parsed into one of these classes, so malformed or out-of-range
output is rejected or repaired before it reaches the user or the database.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --------------------------------------------------------------------------- corpus
class Document(BaseModel):
    doc_id: str
    title: str
    authors: list[str] = Field(default_factory=list)
    year: Optional[int] = None
    source: str = "upload"  # upload | arxiv | text | sample
    url: Optional[str] = None
    abstract: Optional[str] = None
    n_pages: int = 0
    n_chunks: int = 0
    added_at: str = Field(default_factory=utcnow)
    tags: list[str] = Field(default_factory=list)

    @field_validator("year")
    @classmethod
    def _year_range(cls, v: Optional[int]) -> Optional[int]:
        if v is None:
            return v
        if not 1900 <= v <= datetime.now().year + 1:
            return None
        return v


class Chunk(BaseModel):
    chunk_id: str
    doc_id: str
    index: int
    text: str
    page: int = 1
    section: str = ""

    def header(self, title: str = "") -> str:
        """Contextual header prepended to the chunk before embedding / BM25 indexing."""
        parts = [p for p in (title, self.section) if p]
        return " | ".join(parts)


class RetrievedChunk(BaseModel):
    chunk: Chunk
    title: str = ""
    year: Optional[int] = None
    score: float = 0.0
    dense_score: Optional[float] = None
    bm25_score: Optional[float] = None
    dense_rank: Optional[int] = None
    bm25_rank: Optional[int] = None
    fused_score: Optional[float] = None
    rerank_score: Optional[float] = None


# --------------------------------------------------------------------------- answers
class Citation(BaseModel):
    marker: int = Field(..., ge=1, description="Number used inline, e.g. [2].")
    chunk_id: str
    doc_id: str
    title: str
    page: int = 1
    section: str = ""
    snippet: str = ""
    year: Optional[int] = None


class SentenceSupport(BaseModel):
    sentence: str
    markers: list[int] = Field(default_factory=list)
    support: float = Field(0.0, ge=0.0, le=1.0, description="Lexical support score against the cited source.")
    supported: bool = False
    best_chunk_id: Optional[str] = None
    evidence: str = Field("", description="The source sentence(s) that best support this claim.")
    entailment: Optional[float] = Field(None, ge=0.0, le=1.0, description="NLI P(entailment).")
    contradiction: Optional[float] = Field(None, ge=0.0, le=1.0, description="NLI P(contradiction).")
    numbers_ok: bool = True
    reason: str = ""
    removed: bool = False


AnswerStatus = Literal["ok", "low_confidence", "insufficient_evidence", "error"]


class GroundedAnswer(BaseModel):
    question: str
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    sentences: list[SentenceSupport] = Field(default_factory=list)
    faithfulness: float = Field(0.0, ge=0.0, le=1.0)
    citation_coverage: float = Field(0.0, ge=0.0, le=1.0)
    status: AnswerStatus = "ok"
    warnings: list[str] = Field(default_factory=list)
    raw_answer: str = Field("", description="Model output before strict-mode removal of unsupported sentences.")
    removed_sentences: int = 0
    search_queries: list[str] = Field(default_factory=list)
    contexts: list[RetrievedChunk] = Field(default_factory=list)
    model: str = ""
    latency_ms: dict[str, float] = Field(default_factory=dict)
    trace_id: Optional[str] = None

    @model_validator(mode="after")
    def _citations_unique(self) -> "GroundedAnswer":
        seen: set[int] = set()
        uniq = []
        for c in self.citations:
            if c.marker not in seen:
                seen.add(c.marker)
                uniq.append(c)
        self.citations = sorted(uniq, key=lambda c: c.marker)
        return self


# --------------------------------------------------------------------------- extraction
METRIC_ALIASES: dict[str, str] = {
    "acc": "accuracy",
    "accuracy": "accuracy",
    "f1": "f1",
    "f1 score": "f1",
    "f1-score": "f1",
    "macro f1": "f1",
    "em": "exact match",
    "exact match": "exact match",
    "exact-match": "exact match",
    "mrr": "mrr",
    "mrr@10": "mrr@10",
    "ndcg": "ndcg@10",
    "ndcg@10": "ndcg@10",
    "recall": "recall",
    "precision": "precision",
    "bleu": "bleu",
    "rouge-l": "rouge-l",
    "rougel": "rouge-l",
    "faithfulness": "faithfulness",
    "auc": "auc",
    "auroc": "auc",
}

#: metrics that are naturally percentages - values in [0, 1] are rescaled to [0, 100]
PERCENT_METRICS = {
    "accuracy", "f1", "exact match", "recall", "precision", "faithfulness", "auc",
    "mrr", "mrr@10", "ndcg@10", "bleu", "rouge-l",
}


def normalize_metric(name: str) -> str:
    key = re.sub(r"\s+", " ", name.strip().lower())
    if key in METRIC_ALIASES:
        return METRIC_ALIASES[key]
    m = re.fullmatch(r"(recall|precision|ndcg|hit|mrr)\s*@\s*(\d+)", key)
    if m:
        return f"{m.group(1)}@{m.group(2)}"
    return key


class ResultRecord(BaseModel):
    """One quantitative result reported in a paper (method x dataset x metric = value)."""

    method: str = Field(..., min_length=1, max_length=120)
    dataset: str = Field(..., min_length=1, max_length=120)
    metric: str = Field(..., min_length=1, max_length=60)
    value: float
    higher_is_better: bool = True
    evidence: str = Field("", max_length=600, description="Verbatim sentence supporting the number.")
    page: Optional[int] = None
    verified: bool = False

    @field_validator("method", "dataset", mode="before")
    @classmethod
    def _strip(cls, v: Any) -> Any:
        return v.strip() if isinstance(v, str) else v

    @field_validator("metric", mode="before")
    @classmethod
    def _norm_metric(cls, v: Any) -> Any:
        return normalize_metric(v) if isinstance(v, str) else v

    @model_validator(mode="after")
    def _scale(self) -> "ResultRecord":
        base = self.metric.split("@")[0]
        if (self.metric in PERCENT_METRICS or base in {"recall", "precision", "hit", "ndcg", "mrr"}):
            if 0.0 <= self.value <= 1.0:
                self.value = round(self.value * 100.0, 4)
            if not 0.0 <= self.value <= 100.0:
                raise ValueError(f"{self.metric}={self.value} is outside the valid 0-100 range")
        if self.metric in {"perplexity", "latency", "error rate", "wer"}:
            self.higher_is_better = False
        return self


class PaperExtraction(BaseModel):
    """Structured summary of a single study, produced by the extraction workflow."""

    doc_id: str
    title: str = ""
    year: Optional[int] = None
    objective: str = Field("", max_length=1000)
    methods: list[str] = Field(default_factory=list)
    datasets: list[str] = Field(default_factory=list)
    sample_size: Optional[int] = Field(None, ge=0)
    key_findings: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    results: list[ResultRecord] = Field(default_factory=list)
    extractor: str = "heuristic"
    warnings: list[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=utcnow)

    @field_validator("methods", "datasets", "key_findings", "limitations", mode="before")
    @classmethod
    def _listify(cls, v: Any) -> Any:
        if v is None:
            return []
        if isinstance(v, str):
            return [s.strip() for s in re.split(r"[;\n]", v) if s.strip()]
        return [str(x).strip() for x in v if str(x).strip()]

    @field_validator("sample_size", mode="before")
    @classmethod
    def _int_or_none(cls, v: Any) -> Any:
        if v in (None, "", "null", "N/A", "n/a", "unknown"):
            return None
        if isinstance(v, str):
            digits = re.sub(r"[^\d]", "", v)
            return int(digits) if digits else None
        return v


# --------------------------------------------------------------------------- evaluation
class EvalExample(BaseModel):
    qid: str
    question: str
    relevant_doc_ids: list[str] = Field(default_factory=list)
    reference_answer: str = ""
    keywords: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- literature review (agents)
class AgentStep(BaseModel):
    agent: str
    action: str
    detail: str = ""
    ms: float = 0.0


class ReviewSection(BaseModel):
    title: str
    question: str
    text: str = ""
    citations: list[Citation] = Field(default_factory=list)
    faithfulness: float = Field(0.0, ge=0.0, le=1.0)
    status: Literal["pending", "verified", "retry", "insufficient"] = "pending"
    attempts: int = 0
    removed_sentences: int = 0
    warnings: list[str] = Field(default_factory=list)


class LiteratureReview(BaseModel):
    topic: str
    sections: list[ReviewSection] = Field(default_factory=list)
    report_markdown: str = ""
    references: list[Citation] = Field(default_factory=list)
    overall_faithfulness: float = Field(0.0, ge=0.0, le=1.0)
    papers_cited: int = 0
    rounds: int = 0
    steps: list[AgentStep] = Field(default_factory=list)
    backend: str = ""
    latency_ms: float = 0.0
    warnings: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- paper intelligence (agents)
class PaperReport(BaseModel):
    """Structured, citation-checked report on one paper (dashboard view)."""

    doc_id: str
    title: str
    authors: list[str] = Field(default_factory=list)
    year: Optional[int] = None
    n_pages: int = 0
    source: str = ""
    sections: list[ReviewSection] = Field(default_factory=list)
    references: list[Citation] = Field(default_factory=list)
    extraction: Optional[PaperExtraction] = None
    keywords: list[str] = Field(default_factory=list)
    overall_faithfulness: float = Field(0.0, ge=0.0, le=1.0)
    steps: list[AgentStep] = Field(default_factory=list)
    backend: str = ""
    latency_ms: float = 0.0
    warnings: list[str] = Field(default_factory=list)
    report_markdown: str = ""
    created_at: str = Field(default_factory=utcnow)
    generator: str = ""  # results version + model set that produced it; saved copies from another one are redone

    def section(self, title: str) -> Optional[ReviewSection]:
        return next((s for s in self.sections if s.title == title), None)


class ComparisonCell(BaseModel):
    doc_id: str
    aspect: str
    text: str = ""
    citations: list[Citation] = Field(default_factory=list)
    faithfulness: float = Field(0.0, ge=0.0, le=1.0)
    status: Literal["verified", "not_reported"] = "not_reported"


class PaperComparison(BaseModel):
    """Side-by-side comparison of several papers produced by the comparison agents."""

    doc_ids: list[str]
    titles: dict[str, str] = Field(default_factory=dict)
    years: dict[str, Optional[int]] = Field(default_factory=dict)
    aspects: list[str] = Field(default_factory=list)
    cells: list[ComparisonCell] = Field(default_factory=list)
    summary: str = ""
    similarities: list[str] = Field(default_factory=list)
    differences: list[str] = Field(default_factory=list)
    best_for: list[dict[str, str]] = Field(default_factory=list)
    synthesis_source: str = "rules"
    results: list[dict[str, Any]] = Field(default_factory=list)
    datasets: dict[str, list[str]] = Field(default_factory=dict)
    methods: dict[str, list[str]] = Field(default_factory=dict)
    similarity: list[list[float]] = Field(default_factory=list)
    overall_faithfulness: float = Field(0.0, ge=0.0, le=1.0)
    steps: list[AgentStep] = Field(default_factory=list)
    backend: str = ""
    latency_ms: float = 0.0
    warnings: list[str] = Field(default_factory=list)
    report_markdown: str = ""
    created_at: str = Field(default_factory=utcnow)

    def cell(self, doc_id: str, aspect: str) -> Optional[ComparisonCell]:
        return next((c for c in self.cells if c.doc_id == doc_id and c.aspect == aspect), None)
