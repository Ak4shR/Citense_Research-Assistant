"""Citense - home / dashboard.  Run with:  streamlit run app/Home.py"""
from __future__ import annotations

import streamlit as st

from ui import get_app, health_table, page

page("Home", "📚")
app = get_app()

st.title("📚 Citense")
st.markdown("##### Citation-grounded research copilot for scientific literature")
st.caption("Hybrid retrieval (BM25 + dense + RRF) · query rewriting & HyDE · cross-encoder reranking · Llama 3 via "
           "LangChain · NLI-verified citations · LangGraph literature-review agents · topic modelling & clustering")

stats = app.db.stats()
c1, c2, c3, c4 = st.columns(4)
c1.metric("Papers", stats["documents"])
c2.metric("Indexed chunks", stats["chunks"])
c3.metric("Papers extracted", stats["extractions"])
c4.metric("Questions answered", stats["questions"])

if stats["documents"] == 0:
    st.info("Your library is empty. Add your own PDFs on the **Library** page, import from arXiv, "
            "or load the bundled demo corpus to explore every feature right away.")
    if st.button("✨ Load demo library (8 synthetic papers)", type="primary"):
        bar = st.progress(0.0, text="Ingesting…")
        rep = app.ingest_samples(lambda f, name: bar.progress(min(f, 1.0), text=f"Indexing {name}"))
        bar.empty()
        st.success(f"Added {len(rep['added'])} papers.")
        st.rerun()

left, right = st.columns([3, 2])
with left:
    st.subheader("How to use Citense")
    st.markdown(
        """
1. **Library** – upload PDFs / text, or search and import arXiv papers. Each paper is split into
   section-aware chunks and indexed for both keyword (BM25) and semantic (vector) search.
2. **Ask** – ask research questions. Every sentence of the answer carries a numbered citation;
   guardrails check that each cited source really supports the sentence and flag weak or invented claims.
3. **Literature Review** – a team of LangGraph agents (planner, retriever, writer, fact-checker) writes a
   cited review of any topic; every sentence is verified and weak sections are re-researched.
4. **Insights** – TF-IDF topic modelling, K-means clustering and trend analysis across your papers.
5. **Compare** – extract methods, datasets, sample sizes and quantitative results from every paper into
   a validated table, then compare studies with leaderboards, trend lines and statistical tests.
6. **Evaluate** – measure retrieval quality (hit@k, MRR, nDCG) across BM25 / dense / hybrid / reranked
   configurations and score answer faithfulness on a question set; inspect per-step traces.
7. **Settings** – choose the LLM (local Ollama Llama 3, or any OpenAI-compatible API), embedding and
   reranker models, chunking and guardrail thresholds.
"""
    )
with right:
    st.subheader("System status")
    health_table(app)
    st.caption(f"Workspace: `{app.settings.workspace}`")

docs = app.documents()
if docs:
    st.subheader("Recently added")
    for d in docs[:5]:
        st.markdown(f"- **{d.title}** ({d.year or 'n.d.'}) · {d.n_chunks} chunks · _{d.source}_")
