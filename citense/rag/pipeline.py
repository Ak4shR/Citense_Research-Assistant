"""The question-answering pipeline: validate -> (condense) -> retrieve -> rerank -> prompt
-> generate (or stream) -> guardrails -> :class:`GroundedAnswer`."""
from __future__ import annotations

from ..observability.calls import role

import logging
import time
from enum import Enum
from dataclasses import dataclass, field
from typing import Iterable, Iterator, Optional, Union

from ..config import Settings
from ..llm.clients import LLMClient, LLMError, Message
from ..observability.tracing import Tracer
from ..retrieval.retriever import HybridRetriever, RetrievalConfig
from ..schemas import GroundedAnswer, RetrievedChunk
from ..ingest.chunker import separate_captions
from .guardrails import check_answer, extractive_answer, sanitize_passage, validate_question
from .lc_chain import build_generator
from .prompts import ANSWER_SYSTEM, ANSWER_USER, CONDENSE_SYSTEM, INSUFFICIENT, format_context
from .query_transform import transform_query
from .verification import NLIScorer

log = logging.getLogger(__name__)


class AskStage(Enum):
    WRITING = "writing"
    CHECKING = "checking"


@dataclass
class PreparedQuery:
    question: str
    search_query: str
    contexts: list[RetrievedChunk]
    messages: list[Message]
    timings: dict[str, float] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    context_text: str = ""
    search_queries: list[str] = field(default_factory=list)


def retrieval_config_from(settings: Settings, **overrides) -> RetrievalConfig:
    cfg = RetrievalConfig(
        mode=settings.retrieval_mode, candidates=settings.candidates_per_retriever,
        rerank_top_n=settings.rerank_top_n, top_k=settings.top_k, rrf_k=settings.rrf_k,
        dense_weight=settings.dense_weight, bm25_weight=settings.bm25_weight, use_reranker=settings.use_reranker,
    )
    for k, v in overrides.items():
        if v is not None and hasattr(cfg, k):
            setattr(cfg, k, v)
    return cfg


class RAGPipeline:
    def __init__(self, retriever: HybridRetriever, llm: LLMClient, settings: Settings, tracer: Optional[Tracer] = None,
                 nli: Optional[NLIScorer] = None):
        self.retriever = retriever
        self.llm = llm
        self.settings = settings
        self.tracer = tracer or Tracer(settings.trace_dir, enabled=False)
        self.nli = nli
        self.generator = build_generator(settings, llm)  # LangChain LCEL chain (None if unavailable)

    @property
    def generation_backend(self) -> str:
        if self.llm.is_extractive:
            return "extractive"
        return f"LangChain LCEL ({self.generator.backend})" if self.generator else f"direct ({self.llm.name})"

    def _generate(self, prepared: "PreparedQuery") -> str:
        if self.generator is not None:
            return self.generator.invoke(prepared.context_text, prepared.question)
        return self.llm.generate(prepared.messages, temperature=self.settings.temperature,
                                 max_tokens=self.settings.max_tokens)

    def _stream(self, prepared: "PreparedQuery") -> Iterator[str]:
        if self.generator is not None:
            yield from self.generator.stream(prepared.context_text, prepared.question)
        else:
            yield from self.llm.stream(prepared.messages, temperature=self.settings.temperature,
                                       max_tokens=self.settings.max_tokens)

    # ------------------------------------------------------------------ steps
    @role("condense")
    def condense(self, question: str, history: Optional[list[tuple[str, str]]]) -> str:
        """Rewrite a follow-up ("what about its limitations?") into a standalone query."""
        if not history or self.llm.is_extractive:
            return question
        convo = "\n".join(f"User: {q}\nAssistant: {a[:400]}" for q, a in history[-3:])
        try:
            with self.tracer.span("condense_question", "llm", inputs={"question": question}) as sp:
                out = self.llm.generate(
                    [Message("system", CONDENSE_SYSTEM),
                     Message("user", f"Conversation:\n{convo}\n\nLatest question: {question}\n\nStandalone question:")],
                    temperature=0.0, max_tokens=80,
                ).strip().strip('"')
                sp.outputs = out
            return out if 3 < len(out) < 400 else question
        except LLMError as e:
            log.warning("Condense step failed, using raw question")
            return question

    def prepare(
        self,
        question: str,
        doc_ids: Optional[Iterable[str]] = None,
        year_range: Optional[tuple[int, int]] = None,
        history: Optional[list[tuple[str, str]]] = None,
        **retrieval_overrides,
    ) -> PreparedQuery:
        q = validate_question(question)
        timings: dict[str, float] = {}
        t = time.perf_counter()
        search_q = self.condense(q, history)
        if history:
            timings["condense"] = (time.perf_counter() - t) * 1000
        use_rw = retrieval_overrides.pop("use_query_rewriting", None)
        use_hyde = retrieval_overrides.pop("use_hyde", None)
        # words added to the search (never to the question the model answers), e.g. the paper's title when a
        # question is asked about one paper: "What are the limitations?" -> "... Self-RAG: Learning to ..."
        hint = (retrieval_overrides.pop("search_hint", None) or "").strip()
        if hint and hint.lower() not in search_q.lower():
            search_q = f"{search_q} {hint}"
        min_rel = retrieval_overrides.pop("min_rerank_score", None)
        min_rel = self.settings.min_rerank_score if min_rel is None else float(min_rel)
        use_rw = self.settings.use_query_rewriting if use_rw is None else use_rw
        use_hyde = self.settings.use_hyde if use_hyde is None else use_hyde
        adaptive = retrieval_overrides.pop("adaptive", False) and not self.llm.is_extractive
        cfg = retrieval_config_from(self.settings, **retrieval_overrides)
        cfg.conversation = history
        cfg.original_question = q
        warnings: list[str] = []
        rewrites: list[str] = []
        hyde: list[str] = []
        initial = None
        if adaptive:
            # Only the interactive cloud path opts in. Never buy a speculative HyDE paragraph.
            use_hyde = False
            timings["query_transform"] = 0.0
            t = time.perf_counter()
            initial = self.retriever.retrieve(search_q, cfg, doc_ids=doc_ids, year_range=year_range,
                                              extra_queries=[], hyde_passages=[])
            first_ms = (time.perf_counter() - t) * 1000
            # Match the cloud retriever's existing weak-ranking boundary. A follow-up
            # already paid for a standalone query, so don't ask another planner.
            strong = any(c.score >= self.settings.min_relevance and c.rerank_score is not None
                         and c.rerank_score >= max(.2, min_rel) for c in initial.chunks)
            use_rw = use_rw and not strong and not history
        if use_rw or use_hyde:
            t = time.perf_counter()
            with self.tracer.span("query_transform", "llm", inputs={"query": search_q}) as sp:
                count = 1 if adaptive else self.settings.n_query_rewrites
                tq = transform_query(self.llm, search_q, use_rw, use_hyde, count)
                rewrites, hyde = tq.rewrites, [tq.hyde_passage] if tq.hyde_passage else []
                warnings += tq.warnings
                sp.outputs = {"rewrites": rewrites, "hyde": bool(hyde)}
            timings.update(tq.timings)
            timings["query_transform"] = (time.perf_counter() - t) * 1000
        with self.tracer.span("retrieve", "retriever", inputs={"query": search_q, "mode": cfg.mode,
                                                              "top_k": cfg.top_k, "rewrites": rewrites}) as sp:
            if initial is not None and not rewrites:
                res = initial
            else:
                retry_start = time.perf_counter()
                try:
                    res = self.retriever.retrieve(search_q, cfg, doc_ids=doc_ids, year_range=year_range,
                                                  extra_queries=rewrites, hyde_passages=hyde)
                except (RuntimeError, TimeoutError):
                    if initial is None:
                        raise
                    warnings.append("Broader search was unavailable. Using the original search results.")
                    res = initial
                if initial is not None:

                    def peak(result):
                        return max((c.rerank_score or 0 for c in result.chunks
                                    if c.score >= self.settings.min_relevance), default=-1)

                    if peak(initial) > peak(res):
                        res = initial
                    if res is initial:
                        timings["extra_retrieval"] = (time.perf_counter() - retry_start) * 1000
                    else:
                        timings["initial_retrieval"] = first_ms
            sp.outputs = [{"chunk_id": r.chunk.chunk_id, "title": r.title, "page": r.chunk.page,
                           "score": round(r.score, 4)} for r in res.chunks]
        timings.update({f"retrieve_{k}": v for k, v in res.timings_ms.items()})
        contexts = [r for r in res.chunks if r.score >= self.settings.min_relevance]
        # refuse early when even the best passage is judged irrelevant by the reranker
        reranked = [r.rerank_score for r in contexts if r.rerank_score is not None]
        if reranked and max(reranked) < min_rel:
            warnings.append("None of your papers seem to cover this question closely enough to answer it.")
            contexts = []
        for rc in contexts:
            text, _ = separate_captions(rc.chunk.text)
            clean, flagged = sanitize_passage(text)
            if clean != rc.chunk.text:
                rc.chunk = rc.chunk.model_copy(update={"text": clean})
            if flagged:
                warnings.append(f"Ignored instruction-like text found in a source ({rc.title}, p.{rc.chunk.page}).")
        context_text = format_context(contexts)
        messages = [
            Message("system", ANSWER_SYSTEM),
            Message("user", ANSWER_USER.format(context=context_text, question=q)),
        ]
        return PreparedQuery(q, search_q, contexts, messages, timings, warnings, context_text,
                             [search_q] + rewrites)

    def finalize(self, prepared: PreparedQuery, raw_answer: str, gen_ms: float = 0.0,
                 strict: Optional[bool] = None) -> GroundedAnswer:
        """Verify an answer. ``strict`` overrides the strict-mode setting (reports and comparisons force it on)."""
        t_verify = time.perf_counter()
        with self.tracer.span("guardrails", "parser", inputs={"answer": raw_answer[:2000]}) as sp:
            rep = check_answer(raw_answer, prepared.contexts, self.settings.support_threshold,
                               self.settings.min_faithfulness, nli=self.nli,
                               entailment_threshold=self.settings.entailment_threshold,
                               strict=(self.settings.strict_mode if strict is None else strict)
                               and not self.llm.is_extractive)
            sp.outputs = {"status": rep.status, "faithfulness": rep.faithfulness, "warnings": rep.warnings}
        timings = dict(prepared.timings)
        if gen_ms:
            timings["generate"] = gen_ms
        timings["verify"] = (time.perf_counter() - t_verify) * 1000
        return GroundedAnswer(
            question=prepared.question, answer=rep.answer, citations=rep.citations, sentences=rep.sentences,
            faithfulness=rep.faithfulness, citation_coverage=rep.citation_coverage, status=rep.status,
            warnings=prepared.warnings + rep.warnings, contexts=prepared.contexts, model=self.llm.name,
            raw_answer=rep.raw_answer, removed_sentences=rep.removed, search_queries=prepared.search_queries,
            latency_ms={k: round(v, 1) for k, v in timings.items()},
        )

    # ------------------------------------------------------------------ public API
    def ask(self, question: str, doc_ids=None, year_range=None, history=None, **overrides) -> GroundedAnswer:
        with self.tracer.span("ask", "chain", inputs={"question": question}) as root:
            try:
                prepared = self.prepare(question, doc_ids, year_range, history, **overrides)
            except Exception as e:
                return self._error(question, e)
            if not prepared.contexts:
                ans = self.finalize(prepared, INSUFFICIENT)
                ans.trace_id = root.span_id
                root.outputs = {"status": ans.status}
                return ans
            t = time.perf_counter()
            try:
                if self.llm.is_extractive:
                    raw = extractive_answer(prepared.question, prepared.contexts)
                else:
                    with self.tracer.span("generate", "llm", inputs={"model": self.llm.name}) as sp:
                        raw = self._generate(prepared)
                        sp.outputs = raw
            except LLMError as e:
                ans = self._error(question, e, prepared)
                root.outputs = {"status": "error"}
                return ans
            ans = self.finalize(prepared, raw, (time.perf_counter() - t) * 1000)
            ans.trace_id = root.span_id
            root.outputs = {"status": ans.status, "faithfulness": ans.faithfulness, "answer": ans.answer}
            return ans

    def ask_stream(self, question: str, doc_ids=None, year_range=None, history=None,
                   *, progress_only: bool = False, **overrides) -> Iterator[Union[str, AskStage, GroundedAnswer]]:
        """Web clients receive stage transitions instead of raw pieces before the final answer."""
        with self.tracer.span("ask_stream", "chain", inputs={"question": question}) as root:
            try:
                prepared = self.prepare(question, doc_ids, year_range, history, **overrides)
            except Exception as e:
                yield self._error(question, e)
                return
            if progress_only and prepared.contexts:
                yield AskStage.WRITING
            if not prepared.contexts or self.llm.is_extractive:
                raw = extractive_answer(prepared.question, prepared.contexts) if prepared.contexts else INSUFFICIENT
                if progress_only:
                    yield AskStage.CHECKING
                else:
                    yield raw
                ans = self.finalize(prepared, raw)
                ans.trace_id = root.span_id
                yield ans
                return
            pieces: list[str] = []
            t = time.perf_counter()
            try:
                with self.tracer.span("generate", "llm", inputs={"model": self.llm.name}) as sp:
                    for piece in self._stream(prepared):
                        if piece is None:
                            continue
                        piece = piece if isinstance(piece, str) else str(piece)
                        if piece and "generate_first" not in prepared.timings:
                            prepared.timings["generate_first"] = (time.perf_counter() - t) * 1000
                        pieces.append(piece)
                        if not progress_only:
                            yield piece
                    sp.outputs = "".join(pieces)
            except LLMError as e:
                yield self._error(question, e, prepared)
                return
            except Exception as e:  # never surface a raw stack/validation error to the reader
                log.warning("Streaming generation failed")
                yield self._error(question, LLMError(f"The AI service returned an unexpected response ({type(e).__name__})."),
                                  prepared)
                return
            if progress_only:
                yield AskStage.CHECKING
            ans = self.finalize(prepared, "".join(pieces), (time.perf_counter() - t) * 1000)
            ans.trace_id = root.span_id
            root.outputs = {"status": ans.status, "faithfulness": ans.faithfulness}
            yield ans

    def _error(self, question: str, err: Exception, prepared: Optional[PreparedQuery] = None) -> GroundedAnswer:
        return GroundedAnswer(question=question or "?", answer=f"⚠️ {err}", status="error", warnings=[str(err)],
                              contexts=prepared.contexts if prepared else [], model=self.llm.name)
