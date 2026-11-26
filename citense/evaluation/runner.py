"""Run evaluation suites and persist reports.

* :func:`evaluate_retrieval` - ablation across retrieval configurations
  (BM25 vs dense vs hybrid vs hybrid+rerank) on a labelled question set.
* :func:`evaluate_answers` - end-to-end answering with faithfulness / citation metrics.
* :func:`synthesize_eval_set` - bootstrap a question set from your own library.
"""
from __future__ import annotations

import json
import random
import re
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

import pandas as pd

from ..ingest.text_utils import split_sentences
from ..llm.clients import LLMClient, LLMError, Message, parse_json_response
from ..rag.pipeline import RAGPipeline
from ..rag.prompts import QGEN_SYSTEM
from ..retrieval.retriever import HybridRetriever, RetrievalConfig
from ..schemas import Chunk, Document, EvalExample
from .metrics import (
    answer_relevancy,
    citation_precision,
    context_precision,
    keyword_recall,
    retrieval_scores,
    token_f1,
)


def load_eval_set(path: str | Path) -> list[EvalExample]:
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".jsonl":
        items = [json.loads(line) for line in text.splitlines() if line.strip()]
    else:
        items = json.loads(text)
        if isinstance(items, dict):
            items = items.get("examples", [])
    return [EvalExample.model_validate({"qid": it.get("qid", f"q{i + 1}"), **it}) for i, it in enumerate(items)]


def save_eval_set(examples: list[EvalExample], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(e.model_dump_json() for e in examples) + "\n", encoding="utf-8")
    return path


def resolve_relevant(examples: list[EvalExample], docs: dict[str, Document]) -> list[EvalExample]:
    """Map ``title:<fragment>`` references to real doc ids (doc ids are content hashes)."""
    out = []
    for ex in examples:
        ids: list[str] = []
        for ref in ex.relevant_doc_ids:
            if ref in docs:
                ids.append(ref)
            elif ref.startswith("title:"):
                frag = ref[6:].strip().lower()
                ids.extend(d.doc_id for d in docs.values() if frag in d.title.lower())
        out.append(ex.model_copy(update={"relevant_doc_ids": list(dict.fromkeys(ids))}))
    return out


def default_ablation(base: RetrievalConfig) -> dict[str, RetrievalConfig]:
    return {
        "BM25 only": replace(base, mode="bm25", use_reranker=False),
        "Dense only": replace(base, mode="dense", use_reranker=False),
        "Hybrid (RRF)": replace(base, mode="hybrid", use_reranker=False),
        "Hybrid + rerank": replace(base, mode="hybrid", use_reranker=True),
    }


def evaluate_retrieval(
    retriever: HybridRetriever,
    examples: list[EvalExample],
    configs: dict[str, RetrievalConfig],
    k: int = 5,
    progress: Optional[Callable[[float], None]] = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Returns (summary_per_config, per_question_rows)."""
    examples = resolve_relevant(examples, retriever.docs)
    rows = []
    total = len(configs) * max(len(examples), 1)
    done = 0
    for name, cfg in configs.items():
        cfg = replace(cfg, top_k=max(cfg.top_k, k))
        for ex in examples:
            t = time.perf_counter()
            res = retriever.retrieve(ex.question, cfg)
            ms = (time.perf_counter() - t) * 1000
            ranked = [r.chunk.doc_id for r in res.chunks]
            scores = retrieval_scores(ranked, set(ex.relevant_doc_ids), k)
            rows.append({"config": name, "qid": ex.qid, "question": ex.question, "latency_ms": ms,
                         "top_docs": ", ".join(dict.fromkeys(ranked))[:300], **scores})
            done += 1
            if progress:
                progress(done / total)
    per_q = pd.DataFrame(rows)
    if per_q.empty:
        return pd.DataFrame(), per_q
    metric_cols = [c for c in per_q.columns if c not in {"config", "qid", "question", "top_docs"}]
    summary = per_q.groupby("config", sort=False)[metric_cols].mean().round(4).reset_index()
    return summary, per_q


def evaluate_answers(
    pipeline: RAGPipeline,
    examples: list[EvalExample],
    embedder=None,
    progress: Optional[Callable[[float], None]] = None,
) -> tuple[dict[str, float], pd.DataFrame]:
    examples = resolve_relevant(examples, pipeline.retriever.docs)
    rows = []
    for i, ex in enumerate(examples):
        t = time.perf_counter()
        ans = pipeline.ask(ex.question)
        ms = (time.perf_counter() - t) * 1000
        rel = set(ex.relevant_doc_ids)
        ctx_docs = [c.chunk.doc_id for c in ans.contexts]
        cited = [c.doc_id for c in ans.citations]
        rows.append({
            "qid": ex.qid, "question": ex.question, "status": ans.status, "answer": ans.answer,
            "faithfulness": ans.faithfulness, "citation_coverage": ans.citation_coverage,
            "context_precision": context_precision(ctx_docs, rel) if rel else None,
            "citation_precision": citation_precision(cited, rel) if rel else None,
            "answer_relevancy": answer_relevancy(ex.question, ans.answer, embedder),
            "keyword_recall": keyword_recall(ans.answer, ex.keywords),
            "answer_f1": token_f1(ans.answer, ex.reference_answer),
            "n_citations": len(ans.citations), "n_warnings": len(ans.warnings), "latency_ms": ms,
        })
        if progress:
            progress((i + 1) / len(examples))
    df = pd.DataFrame(rows)
    summary: dict[str, float] = {}
    if not df.empty:
        for col in ["faithfulness", "citation_coverage", "context_precision", "citation_precision",
                    "answer_relevancy", "keyword_recall", "answer_f1", "latency_ms"]:
            vals = pd.to_numeric(df[col], errors="coerce").dropna()
            if len(vals):
                summary[col] = round(float(vals.mean()), 4)
        summary["ok_rate"] = round(float((df["status"] == "ok").mean()), 4)
        summary["n"] = float(len(df))
    return summary, df


def save_report(eval_dir: Path, name: str, payload: dict) -> Path:
    eval_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = eval_dir / f"{stamp}_{re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')}.json"

    def conv(o):
        if isinstance(o, pd.DataFrame):
            return o.to_dict(orient="records")
        return str(o)

    path.write_text(json.dumps(payload, default=conv, indent=2), encoding="utf-8")
    return path


def list_reports(eval_dir: Path) -> list[Path]:
    return sorted(eval_dir.glob("*.json"), reverse=True) if eval_dir.exists() else []


def synthesize_eval_set(
    docs: list[Document],
    chunks_by_doc: dict[str, list[Chunk]],
    llm: Optional[LLMClient] = None,
    per_doc: int = 2,
    seed: int = 7,
) -> list[EvalExample]:
    """Create questions from your own papers.

    With an LLM, a question + reference answer is written for a sampled passage.
    Without one, a template question is built from an informative sentence, using the
    sentence itself as reference answer and its key terms as keywords."""
    rng = random.Random(seed)
    out: list[EvalExample] = []
    for doc in docs:
        chunks = [c for c in chunks_by_doc.get(doc.doc_id, []) if len(c.text.split()) > 40]
        if not chunks:
            continue
        for c in rng.sample(chunks, min(per_doc, len(chunks))):
            q, ref = None, ""
            if llm is not None and not llm.is_extractive:
                try:
                    raw = llm.generate([Message("system", QGEN_SYSTEM), Message("user", c.text[:2500])],
                                       temperature=0.3, max_tokens=200, json_schema={})
                    data = parse_json_response(raw)
                    q, ref = str(data.get("question", "")).strip(), str(data.get("answer", "")).strip()
                except (LLMError, ValueError, AttributeError):
                    q = None
            if not q:
                sents = [s for s in split_sentences(c.text) if 8 <= len(s.split()) <= 45]
                if not sents:
                    continue
                best = max(sents, key=lambda s: sum(ch.isdigit() for ch in s) + len(set(s.split())) / 10)
                section = c.section.lower() if c.section else "this work"
                q = f"According to '{doc.title}', what is reported in the {section} section about " \
                    f"{' '.join(w for w in best.split()[:8] if w.isalpha())[:80].lower()}?"
                ref = best
            keywords = [w for w in re.findall(r"\b[A-Za-z][A-Za-z0-9\-]{3,}\b", ref) if w[0].isupper()][:5]
            out.append(EvalExample(qid=f"syn-{doc.doc_id}-{c.index}", question=q, relevant_doc_ids=[doc.doc_id],
                                   reference_answer=ref, keywords=keywords))
    return out


# --------------------------------------------------------------------------- hallucination benchmark
LLM_ONLY_SYSTEM = ("You are a research assistant. Answer the question concisely (2-4 sentences) from your own "
                   "knowledge, including specific numbers where relevant.")


def groundedness(answer: str, evidence_texts: list[str], nli=None, threshold: float = 0.5) -> tuple[float, float, int]:
    """Share of answer sentences supported by the evidence, share containing numbers absent from it, #sentences.

    Citation-independent, so a plain LLM answer can be scored on the same footing as RAG."""
    from ..ingest.text_utils import content_overlap, split_sentences, tokenize
    from ..rag.verification import LexicalNLI, best_evidence, unsupported_numbers

    sents = [re.sub(r"\[\d+(?:\s*[,;\-–]\s*\d+)*\]", "", s).strip() for s in split_sentences(answer)]
    sents = [s for s in sents if len(tokenize(s)) >= 3 and not s.endswith(":")]
    if not sents:
        return 0.0, 0.0, 0
    joined = "\n\n".join(evidence_texts)
    grounded = bad_num = 0
    for s in sents:
        ev, lex = best_evidence(s, joined)
        ok = lex >= 0.5
        if nli is not None and not isinstance(nli, LexicalNLI):
            ent, con = nli.score(ev, s)
            ok = (ent >= threshold or lex >= 0.75) and con < 0.5
        nums = unsupported_numbers(s, evidence_texts)
        bad_num += bool(nums)
        grounded += ok and not nums
    return grounded / len(sents), bad_num / len(sents), len(sents)


def evaluate_hallucination(
    pipeline: RAGPipeline,
    examples: list[EvalExample],
    progress: Optional[Callable[[float], None]] = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compare LLM-only vs RAG (raw) vs RAG + verification (strict). Returns (summary, per-question rows)."""
    from ..rag.prompts import INSUFFICIENT

    if pipeline.llm.is_extractive:
        raise ValueError("The hallucination benchmark needs a generative LLM (switch provider in Settings).")
    examples = resolve_relevant(examples, pipeline.retriever.docs)
    chunks_by_doc: dict[str, list[str]] = {}
    for c in pipeline.retriever.chunks:
        chunks_by_doc.setdefault(c.doc_id, []).append(c.text)
    rows = []
    for i, ex in enumerate(examples):
        evidence = [t for d in ex.relevant_doc_ids for t in chunks_by_doc.get(d, [])]
        if not evidence:
            continue
        try:
            llm_only = pipeline.llm.generate([Message("system", LLM_ONLY_SYSTEM), Message("user", ex.question)],
                                             temperature=0.1, max_tokens=300)
        except LLMError as e:
            llm_only = f"[LLM error: {e}]"
        ans = pipeline.ask(ex.question)
        systems = {"LLM only": llm_only,
                   "RAG (no verification)": ans.raw_answer or ans.answer,
                   "RAG + verification": ans.answer}
        for name, text in systems.items():
            refused = INSUFFICIENT.lower()[:40] in text.lower()
            g, hn, n = (0.0, 0.0, 0) if refused else groundedness(text, evidence, pipeline.nli,
                                                                   pipeline.settings.entailment_threshold)
            rows.append({"qid": ex.qid, "system": name, "grounded_rate": g, "hallucinated_number_rate": hn,
                         "sentences": n, "refused": refused,
                         "keyword_recall": keyword_recall(text, ex.keywords),
                         "answer_f1": token_f1(text, ex.reference_answer), "answer": text[:500]})
        if progress:
            progress((i + 1) / len(examples))
    per_q = pd.DataFrame(rows)
    if per_q.empty:
        return pd.DataFrame(), per_q
    answered = per_q[~per_q["refused"]]
    summary = answered.groupby("system", sort=False)[["grounded_rate", "hallucinated_number_rate"]].mean()
    summary = summary.join(per_q.groupby("system", sort=False)[["keyword_recall", "answer_f1"]].mean())
    summary["refusal_rate"] = per_q.groupby("system", sort=False)["refused"].mean()
    order = ["LLM only", "RAG (no verification)", "RAG + verification"]
    summary = summary.reindex([o for o in order if o in summary.index]).round(4).reset_index()
    return summary, per_q
