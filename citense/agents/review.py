"""Multi-agent literature review: planner -> retriever -> writer -> fact-checker (-> retry) -> composer.

    START -> planner -> retriever -> writer -> fact_checker --(sections need retry & rounds left)--> retriever
                                                          \\--(otherwise)--> composer -> END

* **Planner** splits the topic into 3-5 review sections, each with a focused research question.
* **Retriever** runs Citense's full retrieval (query rewriting, HyDE, hybrid search, reranking)
  for every section in parallel.
* **Writer** drafts each section from its evidence only, with inline [n] citations, through the
  same LangChain generation chain used for Q&A.
* **Fact-checker** runs the hallucination guardrails (citation validation, number and quote
  checks, NLI entailment) in strict mode. Unverified sentences are removed; weak sections are
  sent back to the retriever with a wider search, at most ``max_rounds`` times.
* **Composer** stitches verified sections into one report, renumbers citations globally and
  builds the reference list. Sections that never found enough evidence are reported honestly.

All agents share one state dict (LangGraph ``StateGraph``); every step is recorded.
"""
from __future__ import annotations

import contextvars
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Optional, TypedDict

from ..ingest.text_utils import tokenize
from ..llm.clients import LLMError, Message, parse_json_response
from ..rag.guardrails import extractive_answer
from ..rag.pipeline import PreparedQuery, RAGPipeline
from ..rag.prompts import INSUFFICIENT
from ..schemas import AgentStep, Citation, LiteratureReview, ReviewSection
from .events import observed
from .graph import END, START, new_graph

log = logging.getLogger(__name__)

PLANNER_SYSTEM = """You plan a short literature review. Split the topic into {n} sections that together cover it well
(for example background, methods, results/evidence, limitations). For each section write a title (2-6 words) and one
specific research question that the papers can answer. Return JSON:
{{"sections": [{{"title": "...", "question": "..."}}]}}"""

DEFAULT_OUTLINE = [
    ("Background", "What problem does {t} address and why does it matter?"),
    ("Methods and approaches", "Which methods or approaches have been proposed for {t}?"),
    ("Key findings", "What quantitative results and findings are reported for {t}?"),
    ("Limitations and open problems", "What limitations and open problems are reported for {t}?"),
]


class ReviewState(TypedDict, total=False):
    topic: str
    doc_ids: Optional[list[str]]
    year_range: Optional[tuple[int, int]]
    sections: list[ReviewSection]
    prepared: dict[int, PreparedQuery]
    drafts: dict[int, str]
    round: int
    steps: list[AgentStep]
    review: LiteratureReview


def _parallel(fn: Callable[[Any], Any], items: list, workers: int = 4) -> list:
    """Run fn over items in threads, propagating the tracing context into each worker."""
    if len(items) <= 1:
        return [fn(x) for x in items]
    with ThreadPoolExecutor(max_workers=min(workers, len(items))) as pool:
        futures = [pool.submit(contextvars.copy_context().run, fn, x) for x in items]
        return [f.result() for f in futures]


class LiteratureReviewAgents:
    # Subclasses (paper reports, comparisons) override these.
    strict: Optional[bool] = None  # None = follow the user's setting; True = always remove unverified sentences
    transform_queries = True  # query rewriting + HyDE on the first pass (retries always widen the search)
    on_event = None  # optional callback for live agent-activity events (see agents/events.py)
    writer_template = ("Write the '{title}' section of a literature review (one paragraph, 80-160 words) "
                       "answering: {question}")

    def __init__(self, pipeline: RAGPipeline, max_sections: int = 4, max_rounds: int = 2,
                 prefer_langgraph: bool = True, progress: Optional[Callable[[str, float], None]] = None):
        self.pipeline = pipeline
        self.llm = pipeline.llm
        self.tracer = pipeline.tracer
        self.max_sections = max(2, min(max_sections, 6))
        self.max_rounds = max(1, max_rounds)
        self.progress = progress
        self.app = self._build_graph(prefer_langgraph)

    def _build_graph(self, prefer_langgraph: bool):
        graph, self.backend = new_graph(ReviewState, prefer_langgraph)
        for name in ("planner", "retriever", "writer", "fact_checker", "composer"):
            graph.add_node(name, observed(self, name, getattr(self, name)))
        graph.add_edge(START, "planner")
        graph.add_edge("planner", "retriever")
        graph.add_edge("retriever", "writer")
        graph.add_edge("writer", "fact_checker")
        graph.add_conditional_edges("fact_checker", self.route, {"retry": "retriever", "compose": "composer"})
        graph.add_edge("composer", END)
        return graph.compile()

    def writer_instruction(self, section: ReviewSection) -> str:
        return self.writer_template.format(title=section.title, question=section.question)

    # ------------------------------------------------------------------ helpers
    def _step(self, state: ReviewState, agent: str, action: str, detail: str, t0: float) -> list[AgentStep]:
        steps = list(state.get("steps", []))
        steps.append(AgentStep(agent=agent, action=action, detail=detail[:400], ms=round((time.perf_counter() - t0) * 1000, 1)))
        return steps

    def _report(self, label: str, frac: float) -> None:
        if self.progress:
            try:
                self.progress(label, frac)
            except Exception:  # never let a UI callback break the run
                pass

    # ------------------------------------------------------------------ agents
    def planner(self, state: ReviewState) -> dict:
        t0 = time.perf_counter()
        self._report("Planner: outlining the review", 0.05)
        topic = state["topic"]
        sections: list[ReviewSection] = []
        source = "template"
        if not self.llm.is_extractive:
            try:
                with self.tracer.span("planner", "llm", inputs={"topic": topic}):
                    raw = self.llm.generate(
                        [Message("system", PLANNER_SYSTEM.format(n=self.max_sections)), Message("user", topic)],
                        temperature=0.2, max_tokens=500, json_schema={})
                data = parse_json_response(raw)
                items = data.get("sections", []) if isinstance(data, dict) else []
                for it in items:
                    title = str(it.get("title", "")).strip()[:80]
                    question = str(it.get("question", "")).strip()[:300]
                    if title and len(tokenize(question)) >= 2:
                        sections.append(ReviewSection(title=title, question=question))
                sections = sections[: self.max_sections]
                source = "llm"
            except (LLMError, ValueError, AttributeError, TypeError) as e:
                log.info("Planner LLM failed, using template outline")
                sections = []
        if len(sections) < 2:
            source = "template"
            sections = [ReviewSection(title=t, question=q.format(t=topic))
                        for t, q in DEFAULT_OUTLINE[: self.max_sections]]
        detail = f"{len(sections)} sections ({source}): " + "; ".join(s.title for s in sections)
        return {"sections": sections, "round": 0, "prepared": {}, "drafts": {},
                "steps": self._step(state, "Planner", "outline", detail, t0)}

    def retriever(self, state: ReviewState) -> dict:
        t0 = time.perf_counter()
        rnd = state.get("round", 0) + 1  # every retriever pass is a new round
        self._report(f"Retriever: searching evidence (round {rnd})", 0.2 if rnd == 1 else 0.6)
        sections = [s.model_copy() for s in state["sections"]]
        prepared = dict(state.get("prepared", {}))
        todo = [i for i, s in enumerate(sections) if s.status in ("pending", "retry")]
        base_k = self.pipeline.settings.top_k

        def run(i: int):
            s = sections[i]
            # each retry widens the search and forces query rewriting
            overrides: dict[str, Any] = {"top_k": min(base_k + 3 * s.attempts, 15)}
            if not self.transform_queries:  # scoped to known-relevant papers: no expansion, no relevance refusal
                overrides.update(use_query_rewriting=False, use_hyde=False, min_rerank_score=0.0)
            elif s.attempts:
                overrides["use_query_rewriting"] = True
            overrides.update(self.section_overrides(s))
            q = f"{state['topic']}: {s.question}" if s.attempts else s.question
            return i, self.pipeline.prepare(q, doc_ids=state.get("doc_ids"), year_range=state.get("year_range"),
                                            **overrides)

        with self.tracer.span("retriever", "retriever", inputs={"sections": len(todo), "round": rnd}):
            for i, prep in _parallel(run, todo):
                prepared[i] = prep
        found = sum(len(prepared[i].contexts) for i in todo)
        detail = f"round {rnd}: {len(todo)} section(s), {found} passages"
        return {"sections": sections, "prepared": prepared, "round": rnd,
                "steps": self._step(state, "Retriever", "search", detail, t0)}

    def section_overrides(self, section: ReviewSection) -> dict:
        return {}

    def writer(self, state: ReviewState) -> dict:
        t0 = time.perf_counter()
        self._report("Writer: drafting sections", 0.4 if state.get("round", 1) == 1 else 0.7)
        sections = state["sections"]
        prepared = state["prepared"]
        drafts = dict(state.get("drafts", {}))
        todo = [i for i, s in enumerate(sections) if s.status in ("pending", "retry")]

        def run(i: int):
            prep = prepared[i]
            if not prep.contexts:
                return i, INSUFFICIENT
            if self.llm.is_extractive:
                return i, extractive_answer(sections[i].question, prep.contexts, max_sentences=5, check_question=False)
            task = PreparedQuery(
                question=self.writer_instruction(sections[i]),
                search_query=prep.search_query, contexts=prep.contexts, messages=[],
                context_text=prep.context_text)
            from ..rag.prompts import ANSWER_SYSTEM, ANSWER_USER

            task.messages = [Message("system", ANSWER_SYSTEM),
                             Message("user", ANSWER_USER.format(context=prep.context_text, question=task.question))]
            try:
                return i, self.pipeline._generate(task)
            except LLMError as e:
                log.warning("Writer failed")
                return i, extractive_answer(sections[i].question, prep.contexts, max_sentences=5, check_question=False)

        with self.tracer.span("writer", "llm", inputs={"sections": len(todo)}):
            for i, text in _parallel(run, todo):
                drafts[i] = text
        detail = f"drafted {len(todo)} section(s)"
        return {"drafts": drafts, "steps": self._step(state, "Writer", "draft", detail, t0)}

    def fact_checker(self, state: ReviewState) -> dict:
        t0 = time.perf_counter()
        self._report("Fact-checker: verifying every claim", 0.55 if state.get("round", 1) == 1 else 0.85)
        sections = [s.model_copy() for s in state["sections"]]
        prepared, drafts = state["prepared"], state["drafts"]
        min_f = self.pipeline.settings.min_faithfulness
        verdicts = []
        with self.tracer.span("fact_checker", "parser", inputs={"round": state.get("round", 1)}):
            for i, s in enumerate(sections):
                if s.status not in ("pending", "retry"):
                    continue
                ans = self.pipeline.finalize(prepared[i], drafts.get(i, INSUFFICIENT), strict=self.strict)
                s.attempts += 1
                s.text = ans.answer
                s.citations = ans.citations
                s.faithfulness = ans.faithfulness
                s.removed_sentences = ans.removed_sentences
                s.warnings = ans.warnings
                good = ans.status == "ok" and ans.faithfulness >= min_f and bool(ans.citations)
                if good:
                    s.status = "verified"
                elif s.attempts < self.max_rounds:
                    s.status = "retry"
                else:
                    s.status = "insufficient"
                    s.text = ""
                    s.citations = []
                verdicts.append(f"{s.title}: {s.status} (faithfulness {ans.faithfulness:.2f})")
        return {"sections": sections, "steps": self._step(state, "Fact-checker", "verify", "; ".join(verdicts), t0)}

    def route(self, state: ReviewState) -> str:
        """Pure function of state (LangGraph discards mutations made inside routers)."""
        if any(s.status == "retry" for s in state["sections"]) and state.get("round", 1) < self.max_rounds:
            return "retry"
        return "compose"

    def composer(self, state: ReviewState) -> dict:
        t0 = time.perf_counter()
        self._report("Composer: assembling the report", 0.95)
        sections = state["sections"]
        global_ids: dict[str, int] = {}
        references: list[Citation] = []
        body: list[str] = []
        verified = [s for s in sections if s.status == "verified" and s.citations]
        seen_lines: set[str] = set()
        empty: list[str] = []
        for s in verified:
            local = {c.marker: c for c in s.citations}

            def renumber(m: re.Match) -> str:
                c = local.get(int(m.group(1)))
                if c is None:
                    return ""
                key = c.chunk_id
                if key not in global_ids:
                    global_ids[key] = len(global_ids) + 1
                    references.append(c.model_copy(update={"marker": global_ids[key]}))
                return f"[{global_ids[key]}]"

            lines = []
            for line in s.text.splitlines():
                if line.strip().lower().startswith("most relevant evidence from your library"):
                    continue
                key = re.sub(r"\W+", " ", re.sub(r"\[\d+\]", " ", line)).strip().lower()
                if key and line.lstrip().startswith(("-", "*", "•")) and key in seen_lines:
                    continue  # evidence bullet already used in an earlier section
                seen_lines.add(key)
                lines.append(line)
            text = re.sub(r"\[(\d+)\]", renumber, "\n".join(lines).strip())
            text = re.sub(r"\n{3,}", "\n\n", text)
            if len(tokenize(re.sub(r"\[\d+\]", "", text))) < 3:
                empty.append(s.title)
                continue
            body.append(f"## {s.title}\n\n{text}\n")
        missing = [s.title for s in sections if s not in verified] + empty
        papers = len({r.doc_id for r in references})
        overall = sum(s.faithfulness for s in verified) / len(verified) if verified else 0.0
        topic = state["topic"]
        md = [f"# Literature review: {topic}", ""]
        if verified:
            md.append(f"_This review synthesises evidence from {papers} paper(s) in your library. "
                      f"Every sentence was checked against its cited source._")
        else:
            md.append("_Not enough evidence was found in your library to write this review._")
        md += [""] + body
        if missing:
            md += ["", "## Gaps", "", "Not enough verified evidence was found for: " + ", ".join(missing) + "."]
        if references:
            md += ["", "## References", ""]
            md += [f"[{r.marker}] {r.title} ({r.year or 'n.d.'}), p.{r.page}" + (f", {r.section}" if r.section else "")
                   for r in references]
        steps = self._step(state, "Composer", "assemble",
                           f"{len(verified)} verified section(s), {len(references)} citations, {papers} papers", t0)
        review = LiteratureReview(
            topic=topic, sections=sections, report_markdown="\n".join(md).strip() + "\n", references=references,
            overall_faithfulness=round(overall, 3), papers_cited=papers, rounds=state.get("round", 1),
            steps=steps, backend=self.backend,
            warnings=[f"No verified evidence for: {', '.join(missing)}"] if missing else [],
        )
        return {"review": review, "steps": steps}

    # ------------------------------------------------------------------ entry point
    def run(self, topic: str, doc_ids: Optional[list[str]] = None,
            year_range: Optional[tuple[int, int]] = None) -> LiteratureReview:
        topic = (topic or "").strip()
        if len(topic) < 3:
            raise ValueError("Please enter a longer review topic.")
        t0 = time.perf_counter()
        with self.tracer.span("literature_review", "chain", inputs={"topic": topic}) as root:
            state = self.app.invoke({"topic": topic, "doc_ids": doc_ids, "year_range": year_range, "steps": []},
                                    {"recursion_limit": 4 + 4 * self.max_rounds + 2})
            review: LiteratureReview = state["review"]
            review.latency_ms = round((time.perf_counter() - t0) * 1000, 1)
            root.outputs = {"sections": len(review.sections), "faithfulness": review.overall_faithfulness}
        self._report("Done", 1.0)
        return review


class ResearchNotes(LiteratureReviewAgents):
    """Two fixed questions avoid a planning request and keep the project overview predictable."""

    strict = True

    def planner(self, state: ReviewState) -> dict:
        topic = state["topic"]
        questions = [
            ("Shared themes", f"Which specific methods or findings recur in at least two papers about {topic}? "
             "Cite both papers for each shared observation."),
            ("Open problems", f"Which limitations or future work do the authors explicitly identify for {topic}? "
             "Attribute each to its own paper."),
        ]
        return {"sections": [ReviewSection(title=t, question=q) for t, q in questions],
                "round": 0, "prepared": {}, "drafts": {}, "steps": []}

    def writer_instruction(self, section: ReviewSection) -> str:
        return section.question + " Write at most two concise sentences. Cite each sentence individually."
