"""Literature Review: LangGraph planner -> retriever -> writer -> fact-checker -> composer agents."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from ui import get_app, page, status_badge, stretch

page("Literature Review", "🧭")
app = get_app()
st.title("🧭 Multi-agent literature review")
st.caption("A planner splits your topic into sections, retriever agents gather evidence in parallel, a writer drafts "
           "each section with citations, and a fact-checker verifies every sentence (sending weak sections back for "
           "another search) before a composer assembles the final report.")

docs = app.documents()
if not docs:
    st.warning("Your library is empty – add papers on the Library page first.")
    st.stop()

with st.form("review_form"):
    topic = st.text_input("Review topic", placeholder="e.g. hybrid retrieval and reranking for RAG")
    c1, c2, c3 = st.columns(3)
    n_sections = c1.slider("Sections", 2, 6, 4)
    rounds = c2.slider("Max fact-check rounds", 1, 3, 2, help="How many times weak sections may be re-researched.")
    labels = {d.doc_id: f"{d.title[:50]} ({d.year or 'n.d.'})" for d in docs}
    scope = c3.multiselect("Limit to papers", list(labels), format_func=lambda k: labels[k])
    go = st.form_submit_button("🧭 Write review", type="primary")

if go:
    if len((topic or "").strip()) < 3:
        st.error("Please enter a review topic (at least a few words).")
    else:
        bar = st.progress(0.0, text="Starting agents…")
        try:
            review = app.literature_review(topic, doc_ids=scope or None, max_sections=n_sections, max_rounds=rounds,
                                           progress=lambda label, f: bar.progress(min(max(f, 0.0), 1.0), text=label))
            st.session_state["last_review"] = review
        except Exception as e:  # show the error, keep the page alive
            st.error(f"The review could not be completed: {e}")
        finally:
            bar.empty()

review = st.session_state.get("last_review")
if review is not None:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Verified sections", f"{sum(s.status == 'verified' for s in review.sections)}/{len(review.sections)}")
    c2.metric("Faithfulness", f"{review.overall_faithfulness:.0%}")
    c3.metric("Papers cited", review.papers_cited)
    c4.metric("Time", f"{review.latency_ms / 1000:.1f}s", help=f"Graph backend: {review.backend}")
    for w in review.warnings:
        st.caption(f"⚠️ {w}")

    tab_report, tab_sections, tab_agents = st.tabs(["📄 Report", "🔎 Section checks", "🤖 Agent trace"])
    with tab_report:
        st.markdown(review.report_markdown)
        st.download_button("⬇️ Download report (Markdown)", review.report_markdown,
                           file_name="citense_literature_review.md")
    with tab_sections:
        for s in review.sections:
            status = {"verified": "ok", "insufficient": "insufficient_evidence"}.get(s.status, "low_confidence")
            with st.expander(f"{s.title} · {s.status} · faithfulness {s.faithfulness:.0%} · attempts {s.attempts}"):
                st.markdown(status_badge(status), unsafe_allow_html=True)
                st.markdown(f"**Research question:** {s.question}")
                if s.removed_sentences:
                    st.caption(f"Fact-checker removed {s.removed_sentences} unverified sentence(s).")
                for w in s.warnings:
                    st.caption(f"⚠️ {w}")
                for c in s.citations:
                    st.caption(f"[{c.marker}] {c.title} ({c.year or 'n.d.'}), p.{c.page}")
    with tab_agents:
        st.dataframe(pd.DataFrame([st_.model_dump() for st_ in review.steps]), hide_index=True,
                     **stretch(st.dataframe))
        st.caption("Planner → Retriever → Writer → Fact-checker → (retry → Retriever) → Composer")

past = app.list_reviews()
if past:
    with st.expander(f"📁 Saved reviews ({len(past)})"):
        for p in past[:15]:
            st.download_button(p.name, p.read_text(encoding="utf-8"), file_name=p.name, key=f"rv_{p.name}")
