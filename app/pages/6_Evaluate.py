"""Evaluate: retrieval ablations, answer-quality metrics, optional RAGAS, and traces."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import streamlit as st

from citense.evaluation.runner import (
    default_ablation,
    evaluate_answers,
    evaluate_hallucination,
    evaluate_retrieval,
    list_reports,
    load_eval_set,
    save_eval_set,
    save_report,
    synthesize_eval_set,
)
from citense.rag.pipeline import retrieval_config_from
from citense.schemas import EvalExample
from citense.service import SAMPLE_DIR
from ui import PALETTE, empty_state, get_app, page, plotly_ok, stretch, style_fig

page("Evaluate", "🧪", subtitle="Measure retrieval quality, answer faithfulness and how much the guardrails reduce hallucinations.", eyebrow="Maintainers")
from ui import public_mode  # noqa: E402

if public_mode():
    st.info("Evaluation runs many model calls, so it is available only when Citense runs on your own machine "
            "(see the README).")
    st.stop()
app = get_app()

if not app.documents():
    empty_state("No papers yet", "Add papers on the Library page, or load the demo library from the Overview page.", icon="library_add")
    st.stop()

tab_set, tab_ret, tab_ans, tab_hall, tab_traces, tab_reports = st.tabs(
    ["Question set", "Retrieval", "Answers", "Hallucination", "Traces", "Reports"])

# ------------------------------------------------------------------ eval set
with tab_set:
    src = st.radio("Source", ["Bundled sample set", "Upload JSONL/JSON", "Generate from my library"], horizontal=True)
    if src == "Bundled sample set":
        if st.button("Load sample set"):
            st.session_state["eval_set"] = load_eval_set(SAMPLE_DIR / "eval_set.jsonl")
        st.caption("16 questions labelled against the demo corpus (load the demo library first).")
    elif src == "Upload JSONL/JSON":
        up = st.file_uploader("Eval set", type=["jsonl", "json"])
        st.caption('Each line: {"question": "...", "relevant_doc_ids": ["<doc id> or title:<fragment>"], '
                   '"reference_answer": "...", "keywords": ["..."]}')
        if up is not None:
            tmp = app.settings.eval_dir / f"uploaded_{up.name}"
            tmp.write_bytes(up.getvalue())
            try:
                st.session_state["eval_set"] = load_eval_set(tmp)
            except Exception as e:
                st.error(f"Could not parse eval set: {e}")
    else:
        per_doc = st.slider("Questions per paper", 1, 5, 2)
        use_llm = st.toggle("Write questions with the LLM", value=not app.llm.is_extractive)
        if st.button("Generate"):
            docs = app.documents()
            chunks = {d.doc_id: app.db.list_chunks(d.doc_id) for d in docs}
            with st.spinner("Generating questions…"):
                exs = synthesize_eval_set(docs, chunks, app.llm if use_llm else None, per_doc=per_doc)
            st.session_state["eval_set"] = exs
            path = save_eval_set(exs, app.settings.eval_dir / "synthetic_eval_set.jsonl")
            st.success(f"Generated {len(exs)} questions → {path.name}")
    exs: list[EvalExample] = st.session_state.get("eval_set", [])
    if exs:
        st.dataframe(pd.DataFrame([{"qid": e.qid, "question": e.question, "relevant": ", ".join(e.relevant_doc_ids),
                                    "reference": e.reference_answer[:120]} for e in exs]),
                     hide_index=True, **stretch(st.dataframe))

exs = st.session_state.get("eval_set", [])

# ------------------------------------------------------------------ retrieval ablation
with tab_ret:
    st.markdown("Compares **BM25**, **dense**, **hybrid (RRF)** and **hybrid + cross-encoder rerank** on the same "
                "questions. Relevance is judged at document level.")
    k = st.slider("k (cut-off)", 1, 10, 3)
    if st.button("Run retrieval evaluation", type="primary", disabled=not exs):
        bar = st.progress(0.0)
        summary, per_q = evaluate_retrieval(app.retriever, exs, default_ablation(retrieval_config_from(app.settings)),
                                            k=k, progress=lambda f: bar.progress(min(f, 1.0)))
        bar.empty()
        st.session_state["ret_eval"] = (summary, per_q, k)
        save_report(app.settings.eval_dir, "retrieval", {"k": k, "summary": summary, "per_question": per_q})
    if "ret_eval" in st.session_state:
        summary, per_q, k_used = st.session_state["ret_eval"]
        st.dataframe(summary, hide_index=True, **stretch(st.dataframe))
        if plotly_ok() and not summary.empty:
            import plotly.express as px

            cols = [c for c in summary.columns if c not in ("config", "latency_ms")]
            long = summary.melt(id_vars="config", value_vars=cols, var_name="metric", value_name="score")
            cmap = {c: PALETTE[i % len(PALETTE)] for i, c in enumerate(summary["config"])}
            fig = px.bar(long, x="metric", y="score", color="config", barmode="group", color_discrete_map=cmap,
                         text_auto=".2f")
            fig.update_traces(marker_line_color="rgba(0,0,0,0)", hovertemplate="%{x}: %{y:.3f}<extra>%{fullData.name}</extra>")
            fig.update_layout(yaxis_range=[0, 1.05], yaxis_title=None, xaxis_title=None, legend_title=None,
                              bargap=0.25, bargroupgap=0.08)
            st.plotly_chart(style_fig(fig), **stretch(st.plotly_chart))
        with st.expander("Per-question results"):
            st.dataframe(per_q, hide_index=True, **stretch(st.dataframe))

# ------------------------------------------------------------------ answer evaluation
with tab_ans:
    st.markdown("Runs the full pipeline on every question and scores **faithfulness**, citation coverage and "
                "precision, context precision, answer relevancy, keyword recall and token-F1 vs the reference.")
    st.caption(f"Model: `{app.llm.name}` – with a local LLM this takes roughly 5–30 s per question.")
    limit = st.number_input("Max questions", 1, max(len(exs), 1), min(len(exs), 10) if exs else 1)
    if st.button("Run answer evaluation", type="primary", disabled=not exs):
        bar = st.progress(0.0)
        s, df = evaluate_answers(app.pipeline, exs[: int(limit)], app.embedder,
                                 progress=lambda f: bar.progress(min(f, 1.0)))
        bar.empty()
        st.session_state["ans_eval"] = (s, df)
        save_report(app.settings.eval_dir, "answers", {"summary": s, "rows": df})
    if "ans_eval" in st.session_state:
        s, df = st.session_state["ans_eval"]
        keys = ["faithfulness", "citation_coverage", "context_precision", "citation_precision", "answer_relevancy",
                "keyword_recall", "answer_f1", "ok_rate"]
        cols = st.columns(4)
        for i, key in enumerate([k for k in keys if k in s]):
            cols[i % 4].metric(key.replace("_", " ").title(), f"{s[key]:.2f}")
        st.dataframe(df, hide_index=True, **stretch(st.dataframe))
        with st.expander("Optional: score these answers with RAGAS (LLM-as-judge)"):
            st.caption("Requires `pip install -r requirements-integrations.txt` and a generative LLM.")
            if st.button("Run RAGAS"):
                try:
                    from citense.evaluation.ragas_adapter import ragas_evaluate

                    answers = [app.ask(q, log_history=False) for q in df["question"]]
                    refs = [e.reference_answer for e in exs[: len(answers)]]
                    with st.spinner("RAGAS is judging answers…"):
                        st.dataframe(ragas_evaluate(answers, app.settings, refs), **stretch(st.dataframe))
                except Exception as e:
                    st.error(f"RAGAS unavailable: {e}")

# ------------------------------------------------------------------ hallucination benchmark
with tab_hall:
    st.markdown("Answers each question three ways and scores them against the relevant papers' text: "
                "**LLM only** (no retrieval), **RAG without verification**, and **RAG + verification** (strict "
                "guardrails). Metrics: grounded-sentence rate, hallucinated-number rate, keyword recall, token F1 and "
                "refusal rate.")
    if app.llm.is_extractive:
        st.info("This benchmark needs a generative LLM – choose Ollama or an API provider in Settings.")
    else:
        h_limit = st.number_input("Max questions ", 1, max(len(exs), 1), min(len(exs), 8) if exs else 1)
        if st.button("Run hallucination benchmark", type="primary", disabled=not exs):
            bar = st.progress(0.0)
            try:
                hs, hq = evaluate_hallucination(app.pipeline, exs[: int(h_limit)],
                                                progress=lambda f: bar.progress(min(f, 1.0)))
                st.session_state["hall_eval"] = (hs, hq)
                save_report(app.settings.eval_dir, "hallucination", {"summary": hs, "rows": hq})
            except Exception as e:
                st.error(f"Benchmark failed: {e}")
            finally:
                bar.empty()
    if "hall_eval" in st.session_state:
        hs, hq = st.session_state["hall_eval"]
        st.dataframe(hs, hide_index=True, **stretch(st.dataframe))
        if plotly_ok() and not hs.empty:
            import plotly.express as px

            long = hs.melt(id_vars="system", value_vars=["grounded_rate", "hallucinated_number_rate", "answer_f1"],
                           var_name="metric", value_name="score")
            fig = px.bar(long, x="metric", y="score", color="system", barmode="group", text_auto=".2f",
                         color_discrete_map={k: PALETTE[i] for i, k in enumerate(hs["system"])})
            fig.update_layout(yaxis_range=[0, 1.05], xaxis_title=None, yaxis_title=None, legend_title=None)
            st.plotly_chart(style_fig(fig), **stretch(st.plotly_chart))
        with st.expander("Per-question answers"):
            st.dataframe(hq, hide_index=True, **stretch(st.dataframe))

# ------------------------------------------------------------------ traces
with tab_traces:
    traces = app.tracer.list_traces(30)
    st.caption("Every question is traced step by step (written to workspace/traces). "
               "Set LANGSMITH_TRACING=true and LANGSMITH_API_KEY to mirror traces to LangSmith.")
    if not traces:
        st.info("No traces yet – ask a question first.")
    for t in traces:
        inp = t.get("inputs") or {}
        q = inp.get("question") or inp.get("title") or t["name"]
        with st.expander(f"{t['timestamp'][:19]} · {t['name']} · {t['duration_ms'] / 1000:.2f}s · {str(q)[:70]}"):
            rows = []

            def walk(span, depth=0):
                rows.append({"step": "  " * depth + span["name"], "type": span["run_type"],
                             "ms": span["duration_ms"], "error": span.get("error") or ""})
                for ch in span.get("children", []):
                    walk(ch, depth + 1)

            walk(t)
            st.dataframe(pd.DataFrame(rows), hide_index=True, **stretch(st.dataframe))
            st.json(t.get("outputs") or {}, expanded=False)

# ------------------------------------------------------------------ saved reports
with tab_reports:
    reports = list_reports(app.settings.eval_dir)
    if not reports:
        st.info("No saved reports yet.")
    for r in reports[:20]:
        with st.expander(r.name):
            data = json.loads(Path(r).read_text(encoding="utf-8"))
            summ = data.get("summary") or data.get("retrieval_summary")
            if isinstance(summ, list):
                st.dataframe(pd.DataFrame(summ), hide_index=True, **stretch(st.dataframe))
            elif isinstance(summ, dict):
                st.json(summ)
            st.download_button("Download JSON", r.read_text(encoding="utf-8"), file_name=r.name, key=f"dl_{r.name}")
