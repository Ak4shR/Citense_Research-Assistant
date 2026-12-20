"""Paper intelligence agents: structured paper reports and multi-paper comparisons.

**Paper report** (one paper -> dashboard), a LangGraph ``StateGraph``::

    START -> planner -> extractor -> retriever -> writer -> fact_checker --(weak sections)--> retriever
                                                                       \\--> composer -> END

* **Planner** lays out the report: summary, research problem, contributions, method and
  architecture, data and setup, key results, limitations.
* **Extractor** pulls structured facts (methods, datasets, every reported number with its evidence
  sentence) and the paper's distinctive keywords.
* **Retriever / Writer / Fact-checker** research, draft and verify each section from that paper
  only; weak sections are researched again with a wider search.
* **Composer** renumbers citations and assembles the report.

**Comparison** (2-6 papers -> side-by-side matrix)::

    START -> planner -> extractor -> retriever -> analyst -> fact_checker --(gaps)--> retriever
                                                                         \\--> synthesizer -> composer -> END

* **Analyst** reads each paper's evidence and fills every aspect (problem, approach, data,
  results, strengths, limitations) with cited statements - one model call per paper.
* **Fact-checker** verifies every cell; unsupported cells become "Not reported".
* **Synthesizer** writes the similarities, differences and "best for" guidance from the verified
  table only; **Composer** adds shared-metric results and content similarity.

Both pipelines work without a generative model (extractive fallback), so they are fully testable.
"""
from __future__ import annotations

import logging
from contextlib import nullcontext
import re

from ..extraction.extractor import located_results
import time
from typing import Any, Callable, Optional, TypedDict

import numpy as np

from ..ingest.text_utils import tokenize
from ..llm.clients import LLMError, Message, parse_json_response
from ..rag.guardrails import extractive_answer
from ..rag.pipeline import PreparedQuery, RAGPipeline
from ..rag.prompts import INSUFFICIENT, format_context
from ..schemas import (AgentStep, Citation, ComparisonCell, PaperComparison, PaperExtraction, PaperReport,
                       ReviewSection, RetrievedChunk)
from .events import observed
from .graph import END, START, new_graph
from .review import LiteratureReviewAgents, ReviewState, _parallel

log = logging.getLogger(__name__)

# Each question ends with topic keywords: they steer the hybrid search (and the extractive fallback) towards the
# right passages, and read naturally to the LLM writer.
REPORT_OUTLINE: list[tuple[str, str]] = [
    ("Summary", "What does the paper propose and what does it find? (we propose, we present, results show)"),
    ("Research problem", "What problem or research question does the paper address, and why does it matter? "
                         "(problem, challenge, question, motivation, introduction)"),
    ("Key contributions", "What are the main contributions or novel ideas of the paper? "
                          "(we propose, we introduce, we present, we show, we compare, we test, contribution, novel)"),
    ("Method & architecture", "What method, model or system architecture does the paper propose, and how does it "
                              "work? (method, model, architecture, pipeline, approach, framework)"),
    ("Data & experimental setup", "Which datasets, baselines, metrics and experimental setup does the paper use? "
                                  "(dataset, benchmark, baseline, evaluation, metric, experiments, setup, data)"),
    ("Key results", "What are the main quantitative results and findings? "
                    "(results, improves, outperforms, accuracy, achieves)"),
    ("Limitations & future work", "What limitations, open problems or future work does the paper report? "
                                  "(limitation, future work, drawback, however)"),
]

COMPARE_ASPECTS: list[tuple[str, str]] = [
    ("Research problem", "What problem or research question does the paper address? "
                         "(problem, challenge, question, introduction)"),
    ("Approach & architecture", "What method, model or architecture does the paper propose? "
                                "(we propose, method, model, architecture, approach)"),
    ("Data & setup", "Which datasets, baselines and evaluation metrics are used? "
                     "(dataset, benchmark, baseline, metric, experiments, setup, data)"),
    ("Key results", "What are the main quantitative results reported? (results, improves, outperforms, achieves)"),
    ("Strengths", "What advantages or strengths does the approach show? (advantage, robust, efficient, better)"),
    ("Limitations", "What limitations or weaknesses are reported? (limitation, however, fails, future work)"),
]
NOT_REPORTED = "Not reported in this paper."

ANALYST_SYSTEM = """You analyse ONE research paper using ONLY the numbered passages from it.
For each aspect write one or two short sentences (at most 45 words) that answer the guiding question, and end every
sentence with citations to the passages, e.g. [2] or [1][3]. Copy numbers exactly as written in the passages.
If the passages do not cover an aspect, write exactly "Not reported." for it. Never use outside knowledge.
Return JSON: {"aspects": {"<aspect name>": "<text>"}}"""

SYNTH_SYSTEM = """You compare research papers using ONLY the verified comparison table you are given.
Write: a 2-3 sentence overall summary; 2-4 key similarities; 2-4 key differences; and for each paper one short
"best for" recommendation (when a reader should prefer it). Refer to papers by their short names exactly as given.
Do not add facts that are not in the table. Return JSON:
{"summary": "...", "similarities": ["..."], "differences": ["..."], "best_for": [{"paper": "...", "use_when": "..."}]}"""

Progress = Optional[Callable[[str, float], None]]


# ----------------------------------------------------------------------------- helpers
def _clean_section_text(text: str) -> str:
    lines = [ln for ln in text.splitlines()
             if not ln.strip().lower().startswith("most relevant evidence from your library")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _strip_markers(text: str) -> str:
    return re.sub(r"\s*\[\d+\]", "", text)


def renumber_citations(sections: list[ReviewSection]) -> tuple[dict[int, str], list[Citation]]:
    """Give citations one global numbering across sections. Returns {section index: text} and the references."""
    global_ids: dict[str, int] = {}
    references: list[Citation] = []
    texts: dict[int, str] = {}
    for idx, s in enumerate(sections):
        local = {c.marker: c for c in s.citations}

        def repl(m: re.Match) -> str:
            c = local.get(int(m.group(1)))
            if c is None:
                return ""
            if c.chunk_id not in global_ids:
                global_ids[c.chunk_id] = len(global_ids) + 1
                references.append(c.model_copy(update={"marker": global_ids[c.chunk_id]}))
            return f"[{global_ids[c.chunk_id]}]"

        texts[idx] = re.sub(r"\[(\d+)\]", repl, _clean_section_text(s.text))
    return texts, references


def _keyword_terms(text: str) -> list[str]:
    """Unigrams and bigrams of content words (the same token rule as the TF-IDF vectorizer)."""
    from ..ingest.text_utils import STOPWORDS

    words = [w for w in re.findall(r"\b[a-zA-Z][a-zA-Z0-9\-]{2,}\b", text.lower()) if w not in STOPWORDS]
    return words + [f"{a} {b}" for a, b in zip(words, words[1:])]


def _tfidf_keywords(docs: list[str], k: int) -> list[tuple[str, float]]:
    """Pure-Python sublinear TF-IDF of docs[0] against the others (used when scikit-learn isn't installed)."""
    import math
    from collections import Counter

    counts = [Counter(_keyword_terms(d)) for d in docs]
    n = len(docs)
    df: Counter = Counter()
    for c in counts:
        df.update(c.keys())
    scores = {t: (1 + math.log(tf)) * (math.log((1 + n) / (1 + df[t])) + 1) for t, tf in counts[0].items()}
    norm = math.sqrt(sum(v * v for v in scores.values())) or 1.0
    return sorted(((t, v / norm) for t, v in scores.items()), key=lambda x: (-x[1], x[0]))[: k * 6]


# words from reference lists, links and page furniture: never a paper's topic
CITATION_NOISE = frozenset("""www http https url doi org com edu html pdf arxiv preprint abs aclweb anthology
proceedings proc conference conf journal volume vol pages pp et al ieee acm springer elsevier neurips nips icml
iclr acl emnlp naacl coling aaai ijcai cvpr iccv eccv sigir kdd www2 corr abs arxiv.org github
eos bos sos unk pad mask cls sep""".split())


def _is_noise(term: str) -> bool:
    return any(w in CITATION_NOISE or w.isdigit() for w in term.split())


def distinctive_keywords(doc_text: str, corpus_texts: list[str], k: int = 8) -> list[str]:
    """Top TF-IDF terms of one paper relative to the library (plain term frequency if the library is tiny)."""
    docs = [doc_text] + [t for t in corpus_texts if t and t is not doc_text]
    if not doc_text.strip():
        return []
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
    except ImportError:  # the lean cloud API: same ranking in pure Python
        ranked = _tfidf_keywords(docs, k)
    else:
        try:
            vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), max_features=20000, sublinear_tf=True,
                                  token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z0-9\-]{2,}\b")
            mat = vec.fit_transform(docs)
        except ValueError:
            return []
        row = mat[0].toarray().ravel()
        terms = np.array(vec.get_feature_names_out())
        ranked = [(str(terms[i]), float(row[i])) for i in row.argsort()[::-1][: k * 6]]
    out: list[str] = []
    for t, score in ranked:
        if score <= 0 or len(out) >= k:
            break
        if _is_noise(t) or any(t in o or o in t for o in out):  # skip citation noise and overlapping n-grams
            continue
        out.append(t)
    return out


def short_name(title: str, n: int = 4) -> str:
    """Short, readable label for a paper ("MECA-LiteDPPNet" or the first few title words)."""
    head = re.split(r"[:—–\-]\s", title, maxsplit=1)[0].strip()
    words = head.split()
    return head if len(words) <= n else " ".join(words[:n]) + "…"


def _merge_contexts(groups: list[list[RetrievedChunk]], limit: int = 10) -> list[RetrievedChunk]:
    """Round-robin merge of several ranked lists, de-duplicated by chunk id."""
    seen: set[str] = set()
    out: list[RetrievedChunk] = []
    for rank in range(max((len(g) for g in groups), default=0)):
        for g in groups:
            if rank < len(g) and g[rank].chunk.chunk_id not in seen:
                seen.add(g[rank].chunk.chunk_id)
                out.append(g[rank])
                if len(out) >= limit:
                    return out
    return out


# Where in a paper each report section is answered. Related work and reference lists describe *other* papers, so
# they are only used when nothing else was found; appendices come after the main text.
SECTION_HOMES: dict[str, tuple[str, ...]] = {
    "Summary": ("abstract", "introduction", "conclusion"),
    "Research problem": ("abstract", "introduction", "motivation", "problem"),
    "Key contributions": ("abstract", "introduction", "conclusion", "contribution"),
    "Method & architecture": ("method", "approach", "model", "architecture", "framework", "overview",
                              "formali", "training", "inference", "design", "system"),
    "Data & experimental setup": ("experiment", "setup", "setting", "dataset", "data", "task", "evaluation",
                                  "implementation", "benchmark", "baseline"),
    "Key results": ("result", "evaluation", "experiment", "analysis", "comparison", "performance"),
    "Limitations & future work": ("limitation", "conclusion", "discussion", "future", "broader"),
}
OTHER_PEOPLES_WORK = ("related work", "background", "prior work", "previous work", "literature", "reference",
                      "bibliography", "acknowledg")


def focus_passages(title: str, contexts: list[RetrievedChunk], k: int) -> list[RetrievedChunk]:
    """Keep the passages from the part of the paper that answers this report section, best first."""
    homes = SECTION_HOMES.get(title, ())

    def kind(rc: RetrievedChunk) -> int:
        sec = (rc.chunk.section or "").lower()
        if any(w in sec for w in OTHER_PEOPLES_WORK):
            return 3
        if any(w in sec for w in homes):
            return 0
        return 2 if "appendi" in sec or "supplement" in sec else 1  # main text before appendices

    own = [rc for rc in contexts if kind(rc) < 3]
    pool = own if len(own) >= min(2, len(contexts)) else contexts
    # Prefer evidence in the matching section, preserving rerank order within ties.
    # Retain an appendix leader: some papers move all limitations to the supplement.
    # Keep direct matches for technical sections where results often span several headings.
    if title not in {"Summary", "Research problem", "Key contributions"} or (pool and kind(pool[0]) == 2):
        return (pool[:2] + sorted(pool[2:], key=kind))[:k]
    return sorted(pool, key=kind)[:k]


def _step(steps: list[AgentStep], agent: str, action: str, detail: str, t0: float) -> list[AgentStep]:
    return list(steps) + [AgentStep(agent=agent, action=action, detail=detail[:400],
                                    ms=round((time.perf_counter() - t0) * 1000, 1))]


# ----------------------------------------------------------------------------- paper report
class ReportState(ReviewState, total=False):
    doc_id: str
    extraction: Optional[PaperExtraction]
    keywords: list[str]
    report: PaperReport


class PaperReportAgents(LiteratureReviewAgents):
    """Planner -> extractor -> retriever -> writer -> fact-checker (-> retry) -> composer, for one paper."""

    transform_queries = False  # the search is already scoped to one paper; saves model calls
    strict = True  # a report labels every statement as checked, so unverified ones are always removed

    def __init__(self, app, pipeline: RAGPipeline, max_rounds: int = 2, use_llm_extraction: bool = True,
                 prefer_langgraph: bool = True, progress: Progress = None):
        self.citense = app
        self.use_llm_extraction = use_llm_extraction
        super().__init__(pipeline, max_sections=len(REPORT_OUTLINE), max_rounds=max_rounds,
                         prefer_langgraph=prefer_langgraph, progress=progress)

    def _build_graph(self, prefer_langgraph: bool):
        graph, self.backend = new_graph(ReportState, prefer_langgraph)
        for name in ("planner", "extractor", "retriever", "writer", "fact_checker", "composer"):
            graph.add_node(name, observed(self, name, getattr(self, name)))
        graph.add_edge(START, "planner")
        graph.add_edge("planner", "extractor")
        graph.add_edge("extractor", "retriever")
        graph.add_edge("retriever", "writer")
        graph.add_edge("writer", "fact_checker")
        graph.add_conditional_edges("fact_checker", self.route, {"retry": "retriever", "compose": "composer"})
        graph.add_edge("composer", END)
        return graph.compile()

    VOICE = " Write in the third person ('The paper proposes', 'The authors show'), never as the authors ('we')."

    def retriever(self, state: ReportState) -> dict:
        """Search wider than needed, then keep the passages from the right part of the paper."""
        out = super().retriever(state)
        k = self.pipeline.settings.top_k
        for i, prep in list(out["prepared"].items()):
            title = out["sections"][i].title
            picked = focus_passages(title, prep.contexts, k)
            if picked != prep.contexts:
                prep.contexts = picked
                prep.context_text = format_context(picked)
        return out

    def section_overrides(self, section: ReviewSection) -> dict:
        return {"top_k": min(3 * self.pipeline.settings.top_k, 24)}

    def writer_instruction(self, section: ReviewSection) -> str:
        if section.title == "Summary":
            return (f"Write a 2-3 sentence summary of this paper (problem, approach, main result) answering: "
                    f"{section.question}" + self.VOICE)
        return (f"Write the '{section.title}' part of a structured report on one research paper as 2-4 concise "
                f"bullet points (each line starting with '- '), answering: {section.question}" + self.VOICE)

    def planner(self, state: ReportState) -> dict:
        t0 = time.perf_counter()
        self._report("Planning the report", 0.05)
        sections = [ReviewSection(title=t, question=q) for t, q in REPORT_OUTLINE]
        return {"sections": sections, "round": 0, "prepared": {}, "drafts": {},
                "steps": self._step(state, "Planner", "outline",
                                    f"{len(sections)} sections: " + "; ".join(s.title for s in sections), t0)}

    def extractor(self, state: ReportState) -> dict:
        t0 = time.perf_counter()
        self._report("Extracting methods, datasets and results", 0.12)
        doc_id = state["doc_id"]
        ex = self.citense.db.get_extraction(doc_id)
        if ex is None:
            try:
                ex = self.citense.extract(doc_id, use_llm=self.use_llm_extraction)
            except Exception as e:  # extraction is best-effort; the report still works without it
                log.warning("Extraction failed")
                ex = None
        corpus = [self.citense.db.get_full_text(d.doc_id) for d in self.citense.documents()[:60]]
        own = self.citense.db.get_full_text(doc_id)
        keywords = distinctive_keywords(own, [t for t in corpus if t != own])
        detail = (f"{len(ex.results)} results, {len(ex.datasets)} datasets, {len(ex.methods)} methods"
                  if ex else "no structured data") + f"; keywords: {', '.join(keywords[:5])}"
        return {"extraction": ex, "keywords": keywords, "steps": self._step(state, "Extractor", "extract", detail, t0)}

    def composer(self, state: ReportState) -> dict:
        t0 = time.perf_counter()
        self._report("Assembling the report", 0.95)
        doc = self.citense.db.get_document(state["doc_id"])
        sections = [s.model_copy() for s in state["sections"]]
        texts, references = renumber_citations(sections)
        for i, s in enumerate(sections):
            s.text = texts[i] if s.status == "verified" and len(tokenize(re.sub(r"\[\d+\]", "", texts[i]))) >= 3 else ""
            if not s.text:
                s.status = "insufficient"
        verified = [s for s in sections if s.status == "verified"]
        overall = sum(s.faithfulness for s in verified) / len(verified) if verified else 0.0
        ex: Optional[PaperExtraction] = state.get("extraction")
        if ex and ex.results:
            ex = located_results(ex, self.citense.db.list_chunks(doc.doc_id))
        md = [f"# {doc.title}", "", f"_{', '.join(doc.authors[:6]) or 'Unknown authors'} · {doc.year or 'n.d.'}_", ""]
        if state.get("keywords"):
            md += ["**Keywords:** " + ", ".join(state["keywords"]), ""]
        for s in sections:
            md += [f"## {s.title}", "", s.text or "_Not enough evidence in the paper for this section._", ""]
        if ex and any(r.verified for r in ex.results):
            md += ["## Reported results", "", "| Method | Dataset | Metric | Value |", "|---|---|---|---|"]
            md += [f"| {r.method} | {r.dataset} | {r.metric} | {r.value:g} (p. {r.page}) |" for r in ex.results if r.verified]
            md.append("")
        if references:
            md += ["## References", ""] + [f"[{r.marker}] p.{r.page}" + (f", {r.section}" if r.section else "")
                                           for r in references]
        missing = [s.title for s in sections if s.status != "verified"]
        steps = self._step(state, "Composer", "assemble",
                           f"{len(verified)}/{len(sections)} sections verified, {len(references)} citations", t0)
        report = PaperReport(
            doc_id=doc.doc_id, title=doc.title, authors=doc.authors, year=doc.year, n_pages=doc.n_pages or 0,
            source=doc.source, sections=sections, references=references, extraction=ex,
            keywords=state.get("keywords", []), overall_faithfulness=round(overall, 3), steps=steps,
            backend=self.backend, report_markdown="\n".join(md).strip() + "\n",
            warnings=[f"Not enough evidence for: {', '.join(missing)}"] if missing else [])
        return {"report": report, "steps": steps}

    def run(self, doc_id: str) -> PaperReport:  # type: ignore[override]
        if self.citense.db.get_document(doc_id) is None:
            raise KeyError(f"Unknown paper: {doc_id}")
        t0 = time.perf_counter()
        with self.tracer.span("paper_report", "chain", inputs={"doc_id": doc_id}) as root:
            state = self.app.invoke({"topic": doc_id, "doc_id": doc_id, "doc_ids": [doc_id], "steps": []},
                                    {"recursion_limit": 6 + 4 * self.max_rounds + 2})
            report: PaperReport = state["report"]
            report.latency_ms = round((time.perf_counter() - t0) * 1000, 1)
            root.outputs = {"faithfulness": report.overall_faithfulness}
        self._report("Done", 1.0)
        return report


# ----------------------------------------------------------------------------- comparison
class CompareState(TypedDict, total=False):
    doc_ids: list[str]
    extractions: dict[str, Optional[PaperExtraction]]
    contexts: dict[str, list[RetrievedChunk]]
    drafts: dict[str, dict[str, str]]
    cells: list[ComparisonCell]
    attempts: dict[str, int]
    round: int
    synthesis: dict[str, Any]
    steps: list[AgentStep]
    comparison: PaperComparison


class PaperComparisonAgents:
    on_event = None  # optional callback for live agent-activity events (see agents/events.py)

    def __init__(self, app, pipeline: RAGPipeline, max_rounds: int = 2, use_llm_extraction: bool = True,
                 prefer_langgraph: bool = True, progress: Progress = None):
        self.citense = app
        self.pipeline = pipeline
        self.llm = pipeline.llm
        self.tracer = pipeline.tracer
        self.max_rounds = max(1, max_rounds)
        self.use_llm_extraction = use_llm_extraction
        self.progress = progress
        graph, self.backend = new_graph(CompareState, prefer_langgraph)
        for name in ("planner", "extractor", "retriever", "analyst", "fact_checker", "synthesizer", "composer"):
            graph.add_node(name, observed(self, name, getattr(self, name)))
        graph.add_edge(START, "planner")
        graph.add_edge("planner", "extractor")
        graph.add_edge("extractor", "retriever")
        graph.add_edge("retriever", "analyst")
        graph.add_edge("analyst", "fact_checker")
        graph.add_conditional_edges("fact_checker", self.route, {"retry": "retriever", "synthesize": "synthesizer"})
        graph.add_edge("synthesizer", "composer")
        graph.add_edge("composer", END)
        self.app = graph.compile()

    def _report(self, label: str, frac: float) -> None:
        if self.progress:
            try:
                self.progress(label, frac)
            except Exception:
                pass

    @property
    def aspects(self) -> list[str]:
        return [a for a, _ in COMPARE_ASPECTS]

    # -- agents
    def planner(self, state: CompareState) -> dict:
        t0 = time.perf_counter()
        self._report("Planning the comparison", 0.05)
        detail = f"{len(state['doc_ids'])} papers x {len(COMPARE_ASPECTS)} aspects"
        return {"round": 0, "attempts": {d: 0 for d in state["doc_ids"]}, "contexts": {}, "drafts": {}, "cells": [],
                "steps": _step(state.get("steps", []), "Planner", "plan", detail, t0)}

    def extractor(self, state: CompareState) -> dict:
        t0 = time.perf_counter()
        self._report("Extracting methods, datasets and results", 0.12)
        out: dict[str, Optional[PaperExtraction]] = {}
        for d in state["doc_ids"]:
            ex = self.citense.db.get_extraction(d)
            if ex is None:
                try:
                    ex = self.citense.extract(d, use_llm=self.use_llm_extraction)
                except Exception as e:
                    log.warning("Extraction failed")
            out[d] = ex
        n = sum(len(e.results) for e in out.values() if e)
        return {"extractions": out, "steps": _step(state["steps"], "Extractor", "extract",
                                                   f"{n} reported results across {len(out)} papers", t0)}

    def _todo(self, state: CompareState) -> list[str]:
        if not state.get("cells"):
            return list(state["doc_ids"])
        weak = []
        for d in state["doc_ids"]:
            missing = sum(1 for c in state["cells"] if c.doc_id == d and c.status == "not_reported")
            if missing > len(COMPARE_ASPECTS) // 2:
                weak.append(d)
        return weak

    def retriever(self, state: CompareState) -> dict:
        t0 = time.perf_counter()
        rnd = state.get("round", 0) + 1
        self._report(f"Researching each paper (round {rnd})", 0.25 if rnd == 1 else 0.6)
        todo = self._todo(state)
        attempts = dict(state.get("attempts", {}))
        contexts = dict(state.get("contexts", {}))
        base_k = max(3, self.pipeline.settings.top_k // 2)

        def run(job: tuple[str, str]):
            doc_id, question = job
            k = min(base_k + 2 * attempts.get(doc_id, 0), 10)
            prep = self.pipeline.prepare(question, doc_ids=[doc_id], top_k=k, use_query_rewriting=False,
                                         use_hyde=False, min_rerank_score=0.0)
            return doc_id, prep.contexts

        jobs = [(d, q) for d in todo for _, q in COMPARE_ASPECTS]
        grouped: dict[str, list[list[RetrievedChunk]]] = {d: [] for d in todo}
        with self.tracer.span("compare_retriever", "retriever", inputs={"papers": len(todo), "round": rnd}):
            for d, ctx in _parallel(run, jobs, workers=6):
                grouped[d].append(ctx)
        for d in todo:
            contexts[d] = _merge_contexts(grouped[d], limit=10 + 2 * attempts.get(d, 0))
        detail = f"round {rnd}: " + ", ".join(f"{len(contexts[d])} passages" for d in todo)
        return {"contexts": contexts, "round": rnd, "steps": _step(state["steps"], "Retriever", "search", detail, t0)}

    def _analyse_paper(self, doc_id: str, ctx: list[RetrievedChunk]) -> dict[str, str]:
        if not ctx:
            return {a: INSUFFICIENT for a in self.aspects}
        if self.llm.is_extractive:
            return {a: extractive_answer(q, ctx, max_sentences=2, check_question=False) for a, q in COMPARE_ASPECTS}
        guide = "\n".join(f"- {a}: {q}" for a, q in COMPARE_ASPECTS)
        user = f"PASSAGES:\n{format_context(ctx, 1400)}\n\nASPECTS:\n{guide}"
        try:
            raw = self.llm.generate([Message("system", ANALYST_SYSTEM), Message("user", user)],
                                    temperature=0.1, max_tokens=900, json_schema={})
            data = parse_json_response(raw)
            aspects = data.get("aspects", data) if isinstance(data, dict) else {}
            out = {}
            for a, q in COMPARE_ASPECTS:
                v = str(aspects.get(a, "") or "").strip()
                out[a] = v if v and not v.lower().startswith("not reported") else INSUFFICIENT
            return out
        except (LLMError, ValueError, AttributeError, TypeError) as e:
            log.warning("Analyst failed, using extractive cells")
            return {a: extractive_answer(q, ctx, max_sentences=2, check_question=False) for a, q in COMPARE_ASPECTS}

    def analyst(self, state: CompareState) -> dict:
        t0 = time.perf_counter()
        self._report("Analysing each paper", 0.4 if state.get("round", 1) == 1 else 0.7)
        todo = self._todo(state)
        drafts = dict(state.get("drafts", {}))
        with self.tracer.span("analyst", "llm", inputs={"papers": len(todo)}):
            for d, cells in _parallel(lambda d: (d, self._analyse_paper(d, state["contexts"].get(d, []))), todo):
                drafts[d] = cells
        return {"drafts": drafts, "steps": _step(state["steps"], "Analyst", "analyse",
                                                 f"filled {len(todo) * len(COMPARE_ASPECTS)} cells", t0)}

    def fact_checker(self, state: CompareState) -> dict:
        t0 = time.perf_counter()
        self._report("Fact-checking every cell", 0.55 if state.get("round", 1) == 1 else 0.85)
        todo = set(self._todo(state))
        keep = [c for c in state.get("cells", []) if c.doc_id not in todo]
        attempts = dict(state.get("attempts", {}))
        new: list[ComparisonCell] = []
        for d in state["doc_ids"]:
            if d not in todo:
                continue
            attempts[d] = attempts.get(d, 0) + 1
            ctx = state["contexts"].get(d, [])
            prep = PreparedQuery(question="", search_query="", contexts=ctx, messages=[],
                                 context_text=format_context(ctx))
            batch = getattr(getattr(self.pipeline, "nli", None), "batch", None)
            drafts = state["drafts"].get(d, {})
            with batch(drafts.values(), prep.contexts) if batch else nullcontext():
                for aspect, question in COMPARE_ASPECTS:
                    prep.question = question
                    raw = state["drafts"].get(d, {}).get(aspect, INSUFFICIENT)
                    ans = self.pipeline.finalize(prep, raw, strict=True)
                    text = _clean_section_text(ans.answer)
                    ok = (ans.status == "ok" and ans.citations and
                          len(tokenize(re.sub(r"\[\d+\]", "", text))) >= 3)
                    new.append(ComparisonCell(doc_id=d, aspect=aspect, text=text if ok else NOT_REPORTED,
                                              citations=ans.citations if ok else [],
                                              faithfulness=ans.faithfulness if ok else 0.0,
                                              status="verified" if ok else "not_reported"))
        cells = keep + new
        verified = sum(c.status == "verified" for c in cells)
        return {"cells": cells, "attempts": attempts,
                "steps": _step(state["steps"], "Fact-checker", "verify", f"{verified}/{len(cells)} cells verified", t0)}

    def route(self, state: CompareState) -> str:
        weak = self._todo(state)
        if weak and state.get("round", 1) < self.max_rounds:
            return "retry"
        return "synthesize"

    def _names(self, state: CompareState) -> dict[str, str]:
        names: dict[str, str] = {}
        for d in state["doc_ids"]:
            doc = self.citense.db.get_document(d)
            base = short_name(doc.title if doc else d)
            name, i = base, 2
            while name in names.values():
                name, i = f"{base} ({i})", i + 1
            names[d] = name
        return names

    def _rule_synthesis(self, state: CompareState, names: dict[str, str]) -> dict[str, Any]:
        exs = {d: e for d, e in (state.get("extractions") or {}).items() if e}
        ds = {d: {x.lower() for x in e.datasets} for d, e in exs.items()}
        ms = {d: {x.lower() for x in e.methods} for d, e in exs.items()}
        sims, diffs = [], []
        if len(ds) >= 2:
            shared = set.intersection(*ds.values()) if ds else set()
            if shared:
                sims.append("All papers evaluate on " + ", ".join(sorted(shared)) + ".")
        if len(ms) >= 2:
            shared_m = set.intersection(*ms.values())
            if shared_m:
                sims.append("All papers use " + ", ".join(sorted(shared_m)) + ".")
            for d, m in ms.items():
                own = m - set().union(*(v for k, v in ms.items() if k != d))
                if own:
                    diffs.append(f"{names[d]} uniquely uses " + ", ".join(sorted(own)[:4]) + ".")
        verified = {d: sum(c.status == "verified" for c in state["cells"] if c.doc_id == d) for d in state["doc_ids"]}
        summary = (f"Side-by-side comparison of {len(state['doc_ids'])} papers across {len(COMPARE_ASPECTS)} aspects. "
                   f"{sum(verified.values())} of {len(state['cells'])} cells are backed by cited evidence.")
        best = []
        for d in state["doc_ids"]:
            c = next((c for c in state["cells"] if c.doc_id == d and c.aspect == "Approach & architecture"
                      and c.status == "verified"), None)
            if c:
                best.append({"paper": names[d], "use_when": re.sub(r"\s*\[\d+\]", "", c.text)[:160]})
        return {"summary": summary, "similarities": sims, "differences": diffs, "best_for": best, "source": "rules"}

    def synthesizer(self, state: CompareState) -> dict:
        t0 = time.perf_counter()
        self._report("Writing the comparison summary", 0.9)
        names = self._names(state)
        synthesis = self._rule_synthesis(state, names)
        if not self.llm.is_extractive and any(c.status == "verified" for c in state["cells"]):
            table = []
            for aspect in self.aspects:
                for d in state["doc_ids"]:
                    c = next(c for c in state["cells"] if c.doc_id == d and c.aspect == aspect)
                    table.append(f"[{names[d]}] {aspect}: {_strip_markers(c.text)}")
            try:
                raw = self.llm.generate([Message("system", SYNTH_SYSTEM), Message("user", "\n".join(table))],
                                        temperature=0.2, max_tokens=700, json_schema={})
                data = parse_json_response(raw)
                if isinstance(data, dict) and data.get("summary"):
                    synthesis = {
                        "summary": str(data.get("summary", ""))[:900],
                        "similarities": [str(x)[:300] for x in data.get("similarities", [])][:5],
                        "differences": [str(x)[:300] for x in data.get("differences", [])][:5],
                        "best_for": [{"paper": str(b.get("paper", ""))[:80], "use_when": str(b.get("use_when", ""))[:240]}
                                     for b in data.get("best_for", []) if isinstance(b, dict)][:6],
                        "source": "llm"}
            except (LLMError, ValueError, AttributeError, TypeError) as e:
                log.warning("Synthesizer failed, using rule-based summary")
        return {"synthesis": synthesis, "steps": _step(state["steps"], "Synthesizer", "synthesise",
                                                      f"summary from {synthesis['source']}", t0)}

    def _similarity(self, doc_ids: list[str]) -> list[list[float]]:
        try:
            ids, mat = self.citense.db.load_embeddings(self.citense.embedder.name)
            owner = {c.chunk_id: c.doc_id for c in self.citense.db.list_chunks()}
            vecs = []
            for d in doc_ids:
                rows = [i for i, cid in enumerate(ids) if owner.get(cid) == d]
                if not rows:
                    return []
                v = mat[rows].mean(axis=0)
                vecs.append(v / (np.linalg.norm(v) or 1.0))
            sim = np.vstack(vecs) @ np.vstack(vecs).T
            return [[round(float(x), 3) for x in row] for row in sim]
        except Exception as e:
            log.info("Similarity unavailable")
            return []

    def composer(self, state: CompareState) -> dict:
        t0 = time.perf_counter()
        self._report("Assembling the dashboard", 0.96)
        names = self._names(state)
        docs = {d: self.citense.db.get_document(d) for d in state["doc_ids"]}
        exs = state.get("extractions") or {}
        results = []
        for d, e in exs.items():
            if not e or not e.results:
                continue
            for r in located_results(e, self.citense.db.list_chunks(d)).results:
                results.append({"paper": names[d], "doc_id": d, "method": r.method, "dataset": r.dataset,
                                "metric": r.metric, "value": r.value, "higher_is_better": r.higher_is_better,
                                "page": r.page, "verified": r.verified, "evidence": r.evidence})
        syn = state["synthesis"]
        verified = [c for c in state["cells"] if c.status == "verified"]
        overall = sum(c.faithfulness for c in verified) / len(verified) if verified else 0.0
        order = {a: i for i, a in enumerate(self.aspects)}
        cells = sorted(state["cells"], key=lambda c: (order[c.aspect], state["doc_ids"].index(c.doc_id)))
        md = ["# Paper comparison", "", "| Aspect | " + " | ".join(names[d] for d in state["doc_ids"]) + " |",
              "|---|" + "---|" * len(state["doc_ids"])]
        for aspect in self.aspects:
            row = [c.text.replace("|", "/").replace("\n", " ") for d in state["doc_ids"]
                   for c in cells if c.doc_id == d and c.aspect == aspect]
            md.append(f"| **{aspect}** | " + " | ".join(row) + " |")
        md += ["", "## Evidence by cell", ""]
        for cell in verified:
            md.extend(f"- {names[cell.doc_id]}, {cell.aspect} [{ref.marker}], p. {ref.page}: {ref.snippet}"
                      for ref in cell.citations)
        md.append("")
        md += ["## Papers", ""] + [f"- **{names[d]}**: {docs[d].title} ({docs[d].year or 'n.d.'})" for d in state["doc_ids"]]
        steps = _step(state["steps"], "Composer", "assemble",
                      f"{len(verified)}/{len(cells)} verified cells, {len(results)} results", t0)
        comp = PaperComparison(
            doc_ids=list(state["doc_ids"]), titles={d: docs[d].title for d in state["doc_ids"]},
            years={d: docs[d].year for d in state["doc_ids"]}, aspects=self.aspects, cells=cells,
            summary=syn["summary"], similarities=syn["similarities"], differences=syn["differences"],
            best_for=syn["best_for"], synthesis_source=syn["source"], results=results,
            datasets={d: (exs.get(d).datasets if exs.get(d) else []) for d in state["doc_ids"]},
            methods={d: (exs.get(d).methods if exs.get(d) else []) for d in state["doc_ids"]},
            similarity=self._similarity(state["doc_ids"]), overall_faithfulness=round(overall, 3), steps=steps,
            backend=self.backend, report_markdown="\n".join(md).strip() + "\n")
        return {"comparison": comp, "steps": steps}

    def run(self, doc_ids: list[str]) -> PaperComparison:
        ids = list(dict.fromkeys(doc_ids or []))
        if not 2 <= len(ids) <= 6:
            raise ValueError("Select between 2 and 6 papers to compare.")
        missing = [d for d in ids if self.citense.db.get_document(d) is None]
        if missing:
            raise KeyError(f"Unknown paper(s): {', '.join(missing)}")
        t0 = time.perf_counter()
        with self.tracer.span("paper_comparison", "chain", inputs={"papers": len(ids)}) as root:
            state = self.app.invoke({"doc_ids": ids, "steps": []}, {"recursion_limit": 8 + 4 * self.max_rounds + 2})
            comp: PaperComparison = state["comparison"]
            comp.latency_ms = round((time.perf_counter() - t0) * 1000, 1)
            root.outputs = {"faithfulness": comp.overall_faithfulness}
        self._report("Done", 1.0)
        return comp
