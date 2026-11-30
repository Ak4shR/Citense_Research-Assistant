"""Ask: chat with your library; every answer is citation-grounded and guard-railed."""
from __future__ import annotations

from datetime import datetime

import streamlit as st

from citense.schemas import GroundedAnswer
from ui import empty_state, flow_toggle, get_app, page, render_answer

page("Ask Your Library", "💬", subtitle="Every sentence is cited and checked against its source. If the evidence is not in your papers, Citense says so.", eyebrow="Research")
app = get_app()

docs = app.documents()
if not docs:
    empty_state("No papers yet", "Add papers on the Library page, or load the demo library from the Overview page.",
                icon="library_add")
    st.stop()

# ------------------------------------------------------------------ search options (collapsible bar)
s = app.settings
mode, use_rerank = s.retrieval_mode, s.use_reranker
with st.expander("Search Options", expanded=False):
    labels = {d.doc_id: f"{d.title[:60]} ({d.year or 'n.d.'})" for d in docs}
    c1, c2 = st.columns([3, 2])
    selected = c1.multiselect("Only Search These Papers", list(labels), format_func=lambda k: labels[k],
                              help="Leave empty to search your whole library.")
    years = sorted({d.year for d in docs if d.year})
    year_range = None
    if len(years) >= 2:
        yr = c2.slider("Publication Years", years[0], years[-1], (years[0], years[-1]))
        if yr != (years[0], years[-1]):
            year_range = yr
    c1, c2, c3, c4 = st.columns([1.4, 1, 1, 1])
    top_k = c1.slider("Sources per Answer", 1, 15, s.top_k, help="How many passages the answer may draw on.")
    use_rw = c2.toggle("Broader Search", value=s.use_query_rewriting or s.use_hyde,
                       help="Also searches for related phrasings of your question. Finds more, takes a little longer.")
    stream = c3.toggle("Stream Answer", value=True, help="Show the answer as it is written.")
    use_history = c4.toggle("Remember the Conversation", value=True,
                            help="Lets follow-up questions refer to earlier ones.")
    show_flow = flow_toggle("ask")
    if st.button("Clear Chat"):
        st.session_state["chat"] = []
        st.rerun()

if not getattr(app, "ai_connected", True):
    st.caption("Quote mode: answers are built from the most relevant passages because no AI service is connected.")

if "chat" not in st.session_state:
    st.session_state["chat"] = []  # list of dicts: {question, answer: GroundedAnswer, qa_id}

# ------------------------------------------------------------------ history
for i, turn in enumerate(st.session_state["chat"]):
    with st.chat_message("user"):
        st.markdown(turn["question"])
    with st.chat_message("assistant", avatar="assistant"):
        render_answer(turn["answer"], key=f"h{i}", qa_id=turn.get("qa_id"), show_flow=show_flow)

if not st.session_state["chat"]:
    st.markdown("**Try Asking**")
    examples = [
        "What are the main ways to make answers more accurate?",
        "When does keyword search work better than semantic search?",
        "Is a very long context window a replacement for search?",
    ]
    cols = st.columns(len(examples))
    for c, ex in zip(cols, examples):
        if c.button(ex, key=f"ex_{ex[:10]}"):
            st.session_state["pending_q"] = ex
            st.rerun()

question = st.chat_input("Ask a question about your papers…") or st.session_state.pop("pending_q", None)

if question:
    with st.chat_message("user"):
        st.markdown(question)
    history = [(t["question"], t["answer"].answer) for t in st.session_state["chat"]] if use_history else None
    kwargs = dict(doc_ids=selected or None, year_range=year_range, history=history, mode=mode, top_k=top_k,
                  use_reranker=use_rerank, use_query_rewriting=use_rw and s.use_query_rewriting,
                  use_hyde=use_rw and s.use_hyde)
    if selected and len(selected) <= 3:
        kwargs["min_rerank_score"] = 0.0  # you chose these papers: answer from them instead of refusing early
    from citense.limits import LimitError

    def _answer(stream: bool, kwargs: dict):
        if stream:
            holder: dict = {}

            def tokens():
                for item in app.ask_stream(question, **kwargs):
                    if isinstance(item, GroundedAnswer):
                        holder["answer"] = item
                    else:
                        yield item

            placeholder = st.empty()
            with placeholder.container():
                st.caption("Searching your papers…")
                st.write_stream(tokens())
            placeholder.empty()
            return holder.get("answer")
        with st.spinner("Searching your papers and checking the answer…"):
            return app.ask(question, **kwargs)

    with st.chat_message("assistant", avatar="assistant"):
        final: GroundedAnswer | None = None
        try:
            final = _answer(stream, kwargs)
        except LimitError as e:
            st.warning(str(e))
            final = None
        if final is not None:
            qa_id = None
            if final.status != "error":
                hist = app.history(1)
                qa_id = hist[0]["id"] if hist else None
            render_answer(final, key=f"n{len(st.session_state['chat'])}", qa_id=qa_id, show_flow=show_flow)
            st.session_state["chat"].append({"question": question, "answer": final, "qa_id": qa_id})

# ------------------------------------------------------------------ export
if st.session_state["chat"]:
    lines = [f"# Citense session – {datetime.now():%Y-%m-%d %H:%M}\n"]
    for t in st.session_state["chat"]:
        a: GroundedAnswer = t["answer"]
        lines.append(f"## Q: {t['question']}\n\n{a.answer}\n")
        lines.append(f"_Verified statements: {a.faithfulness:.0%}_\n")
        for c in a.citations:
            lines.append(f"[{c.marker}] {c.title} ({c.year or 'n.d.'}), p.{c.page}" +
                         (f", {c.section}" if c.section else ""))
        lines.append("")
    st.download_button("Export Conversation", "\n".join(lines), file_name="citense_session.md")
