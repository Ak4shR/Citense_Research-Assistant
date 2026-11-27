"""Literature review page (LangGraph planner / retriever / writer / fact-checker / composer agents)."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from ui import LiveFlow, empty_state, flow_toggle, get_app, page, status_badge, stretch

page("Literature Review", "🧭", subtitle="Enter a topic and Citense writes a structured review from your papers. Each section is researched, drafted and fact-checked, and sections without enough evidence are researched again, so every sentence is backed by a citation.", eyebrow="Research")
app = get_app()

docs = app.documents()
if not docs:
    empty_state("No papers yet", "Add papers on the Library page, or load the demo library from the Overview page.", icon="library_add")
    st.stop()

with st.form("review_form"):
    topic = st.text_input("Review Topic", placeholder="e.g. methods for reducing errors in AI-generated answers")
    c1, c2, c3 = st.columns(3)
    n_sections = c1.slider("Sections", 2, 6, 4)
    rounds = c2.slider("Research Rounds", 1, 3, 2, help="How many times a section without enough evidence may be researched again.")
    labels = {d.doc_id: f"{d.title[:50]} ({d.year or 'n.d.'})" for d in docs}
    scope = c3.multiselect("Only Use These Papers", list(labels), format_func=lambda k: labels[k])
    go = st.form_submit_button("Write Review", type="primary")
show_flow = flow_toggle("review")

if go:
    if len((topic or "").strip()) < 3:
        st.error("Please enter a review topic (at least a few words).")
    else:
        flow = LiveFlow("review", show_flow)
        bar = st.progress(0.0, text="Planning the review…")
        try:
            review = app.literature_review(topic, doc_ids=scope or None, max_sections=n_sections, max_rounds=rounds,
                                           progress=lambda label, f: bar.progress(min(max(f, 0.0), 1.0), text=label),
                                           on_event=flow.sink)
            st.session_state["last_review"] = review
            st.session_state["last_review_flow"] = flow.state
        except Exception as e:  # show the error, keep the page alive
            st.error(f"The review could not be completed: {e}")
        finally:
            bar.empty()

review = st.session_state.get("last_review")
if review is not None:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Verified sections", f"{sum(s.status == 'verified' for s in review.sections)}/{len(review.sections)}")
    c2.metric("Verified statements", f"{review.overall_faithfulness:.0%}")
    c3.metric("Papers cited", review.papers_cited)
    c4.metric("Time", f"{review.latency_ms / 1000:.1f}s")
    for w in review.warnings:
        st.caption(f"⚠️ {w}")

    tab_report, tab_sections, tab_agents = st.tabs(["Report", "Section Checks", "How It Was Written"])
    with tab_report:
        st.markdown(review.report_markdown)
        st.download_button("Download Report", review.report_markdown,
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
        flow_state = st.session_state.get("last_review_flow")
        if flow_state is not None:
            from ui import render_flow

            st.markdown(render_flow(flow_state), unsafe_allow_html=True)
        st.dataframe(pd.DataFrame([st_.model_dump() for st_ in review.steps]), hide_index=True,
                     **stretch(st.dataframe))
        st.caption("Plan → research → write → fact-check → research again where needed → assemble")

past = app.list_reviews()
if past:
    with st.expander(f"Saved Reviews ({len(past)})"):
        for p in past[:15]:
            when = (p.get("created_at") or "")[:16].replace("T", " ")
            st.download_button(f"{p['title'] or 'Review'} · {when}", app.get_review(p["key"]),
                               file_name=f"{p['key']}.md", key=f"rv_{p['key']}")
