"""Real-paper evaluation of Citense.

1. Downloads ~30 open-access arXiv papers on retrieval, RAG and LLM evaluation (the corpus).
2. An LLM writes one paraphrased question per sampled passage. The passage it came from is the gold label.
3. Retrieval ablation at passage level: BM25, dense, hybrid, hybrid + rerank, + query rewriting/HyDE.
4. Answer benchmark: LLM-only vs RAG vs RAG + verification on answerable questions, plus
   out-of-corpus questions that should be refused.
5. Paired bootstrap 95% confidence intervals for the key differences.

Writes eval_results/results.json and eval_results/REPORT.md.
"""
from __future__ import annotations

import json
import os
import random
import re
import statistics
import sys
import time
from dataclasses import replace
from pathlib import Path

import numpy as np
import requests

for k in [k for k, v in os.environ.items() if k.startswith("CITENSE_") and v == ""]:
    del os.environ[k]  # unset secrets arrive as empty strings
if not os.environ.get("CITENSE_LLM_API_KEY"):  # no Cloudflare: promote a free fallback to primary
    for key, model, url in (("CITENSE_GROQ_API_KEY", "openai/gpt-oss-120b", "https://api.groq.com/openai/v1"),
                            ("CITENSE_GEMINI_API_KEY", "gemini-3.8-flash",
                             "https://generativelanguage.googleapis.com/v1beta/openai")):
        if os.environ.get(key):
            os.environ.update(CITENSE_LLM_PROVIDER="openai_compatible", CITENSE_LLM_MODEL=model,
                              CITENSE_LLM_BASE_URL=url, CITENSE_LLM_API_KEY=os.environ[key])
            break

from citense.config import load_settings  # noqa: E402
from citense.evaluation.runner import groundedness  # noqa: E402
from citense.llm.clients import LLMError, Message, parse_json_response  # noqa: E402
from citense.rag.pipeline import retrieval_config_from  # noqa: E402
from citense.rag.prompts import INSUFFICIENT  # noqa: E402
from citense.rag.query_transform import transform_query  # noqa: E402
from citense.service import Citense  # noqa: E402

OUT = Path("eval_results")
PAPERS = Path("eval_papers")
SEED = 13
N_QUESTIONS = int(os.environ.get("N_QUESTIONS", "60"))
N_ANSWER = int(os.environ.get("N_ANSWER", "40"))

ARXIV_IDS = [
    "2005.11401",  # RAG (Lewis et al.)
    "2004.04906",  # DPR
    "2007.01282",  # Fusion-in-Decoder
    "2002.08909",  # REALM
    "2112.04426",  # RETRO
    "2208.03299",  # Atlas
    "2212.10496",  # HyDE
    "2310.11511",  # Self-RAG
    "2312.10997",  # RAG survey
    "2307.03172",  # Lost in the Middle
    "2104.08663",  # BEIR
    "2004.12832",  # ColBERT
    "2112.09118",  # Contriever
    "2309.15217",  # RAGAS
    "2401.15884",  # Corrective RAG
    "2305.14283",  # Query rewriting for RAG
    "2210.03629",  # ReAct
    "2302.04761",  # Toolformer
    "2305.06983",  # FLARE
    "1901.04085",  # BERT passage re-ranking
    "2212.03533",  # E5 embeddings
    "2309.07597",  # BGE / C-Pack
    "2201.11903",  # Chain-of-thought
    "2203.11171",  # Self-consistency
    "2305.14251",  # FActScore
    "2303.08896",  # SelfCheckGPT
    "2311.05232",  # Hallucination survey
    "2404.16130",  # GraphRAG
]

# Questions the corpus cannot answer. A grounded system should refuse them.
UNANSWERABLE = [
    "What learning rate schedule was used to pre-train Llama 3 405B?",
    "How many GPUs were used to train GPT-4?",
    "What top-1 accuracy does ResNet-50 reach on ImageNet when trained with MixUp?",
    "What batch size does AlphaFold 2 use during training?",
    "What BLEU score does the original Transformer reach on WMT 2014 English-German?",
    "Which vector database does Spotify use for podcast search?",
    "What is the context window of Claude 2?",
    "How many parameters does the Mistral 7B sliding-window attention layer use per head?",
    "What word error rate does Whisper large-v2 report on LibriSpeech test-clean?",
    "What reward model accuracy does InstructGPT report on held-out labeller comparisons?",
    "Which optimiser and weight decay were used to train Stable Diffusion v1.5?",
    "What F1 does SpanBERT reach on SQuAD 2.0?",
]

QGEN = """You write evaluation questions for a research-paper search engine.
Given ONE passage from a paper titled "{title}", write a question that:
- can be answered from this passage alone, with a specific fact (a number, a name, a design choice or a finding);
- is self-contained: name the method, model or dataset; never say "this paper", "the passage" or "the authors";
- is PARAPHRASED: do not copy any run of more than three consecutive words from the passage.
Return JSON: {{"question": "...", "answer": "short answer from the passage", "usable": true}}.
If the passage has no checkable fact (e.g. it is references, a table fragment or boilerplate), return {{"usable": false}}."""

SKIP_SECTIONS = ("reference", "bibliograph", "acknowledg", "appendix", "checklist", "broader impact")


def log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def save(results: dict) -> None:
    OUT.mkdir(exist_ok=True)
    (OUT / "results.json").write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")


def download() -> list[Path]:
    PAPERS.mkdir(exist_ok=True)
    files = []
    for aid in ARXIV_IDS:
        f = PAPERS / f"{aid}.pdf"
        if not f.exists():
            for _ in range(3):
                try:
                    r = requests.get(f"https://export.arxiv.org/pdf/{aid}", timeout=90,
                                     headers={"User-Agent": "citense-eval (github actions)"})
                    if r.ok and r.content[:4] == b"%PDF":
                        f.write_bytes(r.content)
                        break
                except requests.RequestException:
                    pass
                time.sleep(4)
            time.sleep(3)  # be polite to arXiv
        if f.exists():
            files.append(f)
        else:
            log(f"download failed: {aid}")
    return files


def good_chunk(c) -> bool:
    sec = (c.section or "").lower()
    words = c.text.split()
    alpha = sum(ch.isalpha() for ch in c.text) / max(len(c.text), 1)
    return len(words) >= 80 and alpha > 0.6 and not any(s in sec for s in SKIP_SECTIONS) and c.index > 0


def make_questions(app: Citense) -> list[dict]:
    path = OUT / "questions.jsonl"
    if path.exists():
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    rng = random.Random(SEED)
    docs = app.retriever.docs
    by_doc: dict[str, list] = {}
    for c in app.retriever.chunks:
        if good_chunk(c):
            by_doc.setdefault(c.doc_id, []).append(c)
    pool = []  # round-robin across papers so every paper is represented
    for cs in by_doc.values():
        rng.shuffle(cs)
    while any(by_doc.values()):
        for d in list(by_doc):
            if by_doc[d]:
                pool.append(by_doc[d].pop())
    out = []
    for c in pool:
        if len(out) >= N_QUESTIONS:
            break
        title = docs[c.doc_id].title if c.doc_id in docs else ""
        try:
            raw = app.pipeline.llm.generate([Message("system", QGEN.format(title=title)),
                                             Message("user", c.text[:3000])],
                                            temperature=0.3, max_tokens=300, json_schema={})
            data = parse_json_response(raw)
        except (LLMError, ValueError) as e:
            log(f"qgen failed: {str(e)[:120]}")
            time.sleep(5)
            continue
        q = str(data.get("question", "")).strip()
        if not data.get("usable") or len(q) < 15 or re.search(r"\bthis (paper|passage|work|study)\b", q, re.I):
            continue
        out.append({"qid": f"q{len(out) + 1:02d}", "question": q, "answer": str(data.get("answer", "")).strip(),
                    "gold_chunk": c.chunk_id, "gold_doc": c.doc_id, "paper": title})
        log(f"question {len(out)}/{N_QUESTIONS}")
    OUT.mkdir(exist_ok=True)
    path.write_text("\n".join(json.dumps(q) for q in out) + "\n", encoding="utf-8")
    return out


def rank_metrics(ranked_chunks: list[str], ranked_docs: list[str], q: dict) -> dict:
    def rr(lst, gold, k=10):
        for i, x in enumerate(lst[:k], 1):
            if x == gold:
                return 1.0 / i
        return 0.0

    docs = list(dict.fromkeys(ranked_docs))
    pos = next((i for i, x in enumerate(ranked_chunks[:10], 1) if x == q["gold_chunk"]), None)
    return {
        "passage_hit@1": float(ranked_chunks[:1] == [q["gold_chunk"]]),
        "passage_hit@5": float(q["gold_chunk"] in ranked_chunks[:5]),
        "passage_mrr@10": rr(ranked_chunks, q["gold_chunk"]),
        "passage_ndcg@10": (1.0 / np.log2(pos + 1)) if pos else 0.0,
        "paper_hit@5": float(q["gold_doc"] in docs[:5]),
    }


def bootstrap_diff(a: list[float], b: list[float], n: int = 5000) -> dict:
    """Paired bootstrap of mean(b) - mean(a)."""
    a, b = np.asarray(a), np.asarray(b)
    rng = np.random.default_rng(SEED)
    idx = rng.integers(0, len(a), size=(n, len(a)))
    d = (b[idx] - a[idx]).mean(axis=1)
    return {"diff": round(float(b.mean() - a.mean()), 4), "ci95": [round(float(np.percentile(d, 2.5)), 4),
                                                                   round(float(np.percentile(d, 97.5)), 4)],
            "p_le_0": round(float((d <= 0).mean()), 4)}


def retrieval_ablation(app: Citense, qs: list[dict]) -> dict:
    base = retrieval_config_from(app.settings)
    base = replace(base, top_k=10)
    configs = {
        "BM25 only": (replace(base, mode="bm25", use_reranker=False), False),
        "Dense only (bge-small + FAISS)": (replace(base, mode="dense", use_reranker=False), False),
        "Hybrid (BM25 + dense, RRF)": (replace(base, mode="hybrid", use_reranker=False), False),
        "Hybrid + cross-encoder rerank": (replace(base, mode="hybrid", use_reranker=True), False),
        "Hybrid + rerank + rewriting + HyDE": (replace(base, mode="hybrid", use_reranker=True), True),
    }
    tq_cache_path = OUT / "transforms.json"
    tq_cache = json.loads(tq_cache_path.read_text()) if tq_cache_path.exists() else {}
    per_q: dict[str, list[dict]] = {}
    for name, (cfg, use_tq) in configs.items():
        rows = []
        for q in qs:
            extra, hyde = [], []
            if use_tq:
                if q["qid"] not in tq_cache:
                    try:
                        tq = transform_query(app.pipeline.llm, q["question"], True, True,
                                             app.settings.n_query_rewrites)
                        tq_cache[q["qid"]] = {"rewrites": tq.rewrites, "hyde": tq.hyde_passage}
                    except Exception as e:  # noqa: BLE001
                        log(f"transform failed: {str(e)[:100]}")
                        tq_cache[q["qid"]] = {"rewrites": [], "hyde": ""}
                    tq_cache_path.write_text(json.dumps(tq_cache))
                extra = tq_cache[q["qid"]]["rewrites"]
                hyde = [tq_cache[q["qid"]]["hyde"]] if tq_cache[q["qid"]]["hyde"] else []
            t = time.perf_counter()
            res = app.retriever.retrieve(q["question"], cfg, extra_queries=extra, hyde_passages=hyde)
            ms = (time.perf_counter() - t) * 1000
            m = rank_metrics([r.chunk.chunk_id for r in res.chunks], [r.chunk.doc_id for r in res.chunks], q)
            rows.append({"qid": q["qid"], "latency_ms": ms, **m})
        per_q[name] = rows
        log(f"retrieval done: {name}")
    summary = {}
    for name, rows in per_q.items():
        summary[name] = {k: round(statistics.mean(r[k] for r in rows), 4) for k in rows[0] if k != "qid"}
    names = list(configs)

    def col(name, k):
        return [r[k] for r in per_q[name]]

    tests = {
        "rerank_vs_dense (passage_hit@5)": bootstrap_diff(col(names[1], "passage_hit@5"), col(names[3], "passage_hit@5")),
        "rerank_vs_dense (passage_mrr@10)": bootstrap_diff(col(names[1], "passage_mrr@10"), col(names[3], "passage_mrr@10")),
        "hybrid_vs_dense (passage_hit@5)": bootstrap_diff(col(names[1], "passage_hit@5"), col(names[2], "passage_hit@5")),
        "rerank_vs_hybrid (passage_hit@5)": bootstrap_diff(col(names[2], "passage_hit@5"), col(names[3], "passage_hit@5")),
        "transforms_vs_rerank (passage_hit@5)": bootstrap_diff(col(names[3], "passage_hit@5"), col(names[4], "passage_hit@5")),
    }
    return {"summary": summary, "tests": tests, "per_question": per_q}


def is_refusal(text: str) -> bool:
    t = text.lower()
    return INSUFFICIENT.lower()[:40] in t or "not contain enough information" in t


def answer_benchmark(app: Citense, qs: list[dict]) -> dict:
    llm = app.pipeline.llm
    chunks_by_doc: dict[str, list[str]] = {}
    for c in app.retriever.chunks:
        chunks_by_doc.setdefault(c.doc_id, []).append(c.text)
    sys_prompt = ("You are a research assistant. Answer the question concisely (2-4 sentences) from your own "
                  "knowledge, including specific numbers where relevant.")
    cache_path = OUT / "answers.json"
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    items = [dict(q, kind="answerable") for q in qs[:N_ANSWER]] + \
            [{"qid": f"u{i + 1:02d}", "question": u, "kind": "unanswerable"} for i, u in enumerate(UNANSWERABLE)]
    for it in items:
        if it["qid"] in cache:
            continue
        try:
            only = llm.generate([Message("system", sys_prompt), Message("user", it["question"])],
                                temperature=0.1, max_tokens=300)
        except LLMError as e:
            only = f"[LLM error: {e}]"
        t = time.perf_counter()
        try:
            ans = app.pipeline.ask(it["question"])
        except Exception as e:  # noqa: BLE001
            log(f"ask failed: {str(e)[:120]}")
            continue
        ms = (time.perf_counter() - t) * 1000
        cache[it["qid"]] = {
            "kind": it["kind"], "question": it["question"], "gold_doc": it.get("gold_doc"),
            "llm_only": only, "rag_raw": ans.raw_answer or ans.answer, "rag_verified": ans.answer,
            "status": ans.status, "faithfulness": ans.faithfulness, "citation_coverage": ans.citation_coverage,
            "cited_docs": [c.doc_id for c in ans.citations], "latency_ms": ms,
            "contexts": [c.chunk.text for c in ans.contexts],
        }
        cache_path.write_text(json.dumps(cache))
        log(f"answered {len(cache)}/{len(items)}")
    systems = {"LLM only": "llm_only", "RAG (no verification)": "rag_raw", "RAG + verification": "rag_verified"}
    summary: dict[str, dict] = {}
    per: dict[str, list] = {s: [] for s in systems}
    for name, key in systems.items():
        grounded, bad_num, refused_ans, refused_un = [], [], [], []
        for qid, r in cache.items():
            text = r[key]
            ref = is_refusal(text)
            if r["kind"] == "unanswerable":
                refused_un.append(float(ref))
                continue
            refused_ans.append(float(ref))
            if ref or text.startswith("[LLM error"):
                continue
            evidence = chunks_by_doc.get(r["gold_doc"], []) + r["contexts"]
            g, hn, n = groundedness(text, evidence, app.pipeline.nli, app.settings.entailment_threshold)
            if n:
                grounded.append(g)
                bad_num.append(hn)
                per[name].append({"qid": qid, "grounded": g})
        summary[name] = {
            "grounded_sentence_rate": round(statistics.mean(grounded), 4) if grounded else None,
            "unsupported_number_rate": round(statistics.mean(bad_num), 4) if bad_num else None,
            "refusal_rate_answerable": round(statistics.mean(refused_ans), 4) if refused_ans else None,
            "refusal_rate_unanswerable": round(statistics.mean(refused_un), 4) if refused_un else None,
            "n_scored": len(grounded),
        }
    ans_rows = [r for r in cache.values() if r["kind"] == "answerable"]
    cit = [float(any(d == r["gold_doc"] for d in r["cited_docs"])) for r in ans_rows if r["cited_docs"]]
    summary["RAG + verification"].update({
        "mean_faithfulness": round(statistics.mean([r["faithfulness"] for r in ans_rows if r["faithfulness"] is not None]), 4)
        if ans_rows else None,
        "cites_correct_paper": round(statistics.mean(cit), 4) if cit else None,
        "median_latency_s": round(statistics.median([r["latency_ms"] for r in cache.values()]) / 1000, 2),
    })
    tests = {}
    a = {r["qid"]: r["grounded"] for r in per["LLM only"]}
    b = {r["qid"]: r["grounded"] for r in per["RAG + verification"]}
    common = sorted(set(a) & set(b))
    if len(common) >= 10:
        tests["verified_vs_llm_only (grounded rate)"] = bootstrap_diff([a[q] for q in common], [b[q] for q in common])
    return {"summary": summary, "tests": tests, "n_items": len(cache)}


def report_md(res: dict) -> str:
    lines = ["# Citense evaluation on real papers", "",
             f"Corpus: {res['corpus']['papers']} arXiv papers, {res['corpus']['chunks']} passages. "
             f"Questions: {res['n_questions']} LLM-written, paraphrased questions, each labelled with the one "
             f"passage it came from. LLM: {res['llm']}.", "", "## Retrieval (passage level)", "",
             "| Config | Passage hit@1 | Passage hit@5 | MRR@10 | nDCG@10 | Paper hit@5 | Latency ms |",
             "|---|---|---|---|---|---|---|"]
    for name, m in res["retrieval"]["summary"].items():
        lines.append(f"| {name} | {m['passage_hit@1']:.3f} | {m['passage_hit@5']:.3f} | {m['passage_mrr@10']:.3f} | "
                     f"{m['passage_ndcg@10']:.3f} | {m['paper_hit@5']:.3f} | {m['latency_ms']:.0f} |")
    lines += ["", "Paired bootstrap (5,000 resamples), difference and 95% CI:", ""]
    for k, v in res["retrieval"]["tests"].items():
        lines.append(f"- {k}: {v['diff']:+.3f} [{v['ci95'][0]:+.3f}, {v['ci95'][1]:+.3f}]")
    if "answers" in res:
        lines += ["", "## Answers", "", "| System | Grounded sentences | Unsupported numbers | Refused (answerable) | "
                  "Refused (out-of-corpus) |", "|---|---|---|---|---|"]
        for name, m in res["answers"]["summary"].items():
            f = lambda x: "n/a" if x is None else f"{x:.3f}"  # noqa: E731
            lines.append(f"| {name} | {f(m['grounded_sentence_rate'])} | {f(m['unsupported_number_rate'])} | "
                         f"{f(m['refusal_rate_answerable'])} | {f(m['refusal_rate_unanswerable'])} |")
        v = res["answers"]["summary"]["RAG + verification"]
        lines += ["", f"RAG + verification: mean faithfulness {v.get('mean_faithfulness')}, cites the correct paper "
                  f"{v.get('cites_correct_paper')}, median latency {v.get('median_latency_s')} s."]
        for k, t in res["answers"]["tests"].items():
            lines.append(f"- {k}: {t['diff']:+.3f} [{t['ci95'][0]:+.3f}, {t['ci95'][1]:+.3f}]")
    return "\n".join(lines) + "\n"


def main() -> int:
    OUT.mkdir(exist_ok=True)
    settings = load_settings(".citense-eval")
    app = Citense(settings)
    log(f"LLM: {app.pipeline.llm.name}; embedder: {settings.embedding_model}; reranker: {settings.reranker_model}")
    files = download()
    log(f"downloaded {len(files)} papers")
    if not app.documents():
        app.ingest_many(files)
    app.retriever.refresh()
    res = {"llm": app.pipeline.llm.name, "embedding_model": settings.embedding_model,
           "reranker_model": settings.reranker_model,
           "corpus": {"papers": len(app.documents()), "chunks": len(app.retriever.chunks),
                      "titles": [d.title for d in app.documents()]}}
    save(res)
    qs = make_questions(app)
    res["n_questions"] = len(qs)
    log(f"{len(qs)} questions")
    res["retrieval"] = retrieval_ablation(app, qs)
    save(res)
    (OUT / "REPORT.md").write_text(report_md(res), encoding="utf-8")
    if os.environ.get("SKIP_ANSWERS") != "1":
        res["answers"] = answer_benchmark(app, qs)
        save(res)
    (OUT / "REPORT.md").write_text(report_md(res), encoding="utf-8")
    print(report_md(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
