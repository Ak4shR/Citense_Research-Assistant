"""Ask: chat with your library; every answer is citation-grounded and guard-railed."""
from __future__ import annotations

from datetime import datetime

import streamlit as st

from citense.schemas import GroundedAnswer
from ui import get_app, page, render_answer

page("Ask", "💬")
app = get_app()
st.title("💬 Ask your library")

docs = app.documents()
if not docs:
    st.warning("Your library is empty – add papers on the Library page (or load the demo library on Home).")
    st.stop()

# ------------------------------------------------------------------ sidebar controls
with st.sidebar:
    st.header("Search scope")
    labels = {d.doc_id: f"{d.title[:60]} ({d.year or 'n.d.'})" for d in docs}
    selected = st.multiselect("Limit to papers", list(labels), format_func=lambda k: labels[k],
                              help="Leave empty to search the whole library.")
    years = sorted({d.year for d in docs if d.year})
    year_range = None
    if len(years) >= 2:
        yr = st.slider("Publication year", years[0], years[-1], (years[0], years[-1]))
        if yr != (years[0], years[-1]):
            year_range = yr
    st.header("Retrieval")
    s = app.settings
    modes = ["hybrid", "dense", "bm25"]
    mode = st.selectbox("Mode", modes, index=modes.index(s.retrieval_mode),
                        help="hybrid = BM25 + vectors fused with Reciprocal Rank Fusion")
    top_k = st.slider("Sources given to the LLM (top-k)", 1, 15, s.top_k)
    use_rerank = st.toggle("Cross-encoder reranking", value=s.use_reranker)
    use_rw = st.toggle("Query rewriting + HyDE", value=s.use_query_rewriting or s.use_hyde,
                       help="The LLM writes alternative search queries and a hypothetical answer passage to search with.")
    stream = st.toggle("Stream answer", value=True)
    use_history = st.toggle("Use conversation context", value=True,
                            help="Rewrites follow-up questions into standalone queries.")
    st.caption(f"LLM: `{app.llm.name}`")
    if st.button("🧹 Clear chat"):
        st.session_state["chat"] = []
        st.rerun()

if "chat" not in st.session_state:
    st.session_state["chat"] = []  # list of dicts: {question, answer: GroundedAnswer, qa_id}

# ------------------------------------------------------------------ history
for i, turn in enumerate(st.session_state["chat"]):
    with st.chat_message("user"):
        st.markdown(turn["question"])
    with st.chat_message("assistant", avatar="📚"):
        render_answer(turn["answer"], key=f"h{i}", qa_id=turn.get("qa_id"))

if not st.session_state["chat"]:
    st.markdown("**Try asking:**")
    examples = [
        "Does cross-encoder reranking improve answer faithfulness, and at what cost?",
        "When is BM25 more robust than dense retrieval?",
        "Compare RAG and long-context prompting for literature review.",
    ]
    cols = st.columns(len(examples))
    for c, ex in zip(cols, examples):
        if c.button(ex, key=f"ex_{ex[:10]}"):
            st.session_state["pending_q"] = ex
            st.rerun()

question = st.chat_input("Ask a research question…") or st.session_state.pop("pending_q", None)

if question:
    with st.chat_message("user"):
        st.markdown(question)
    history = [(t["question"], t["answer"].answer) for t in st.session_state["chat"]] if use_history else None
    kwargs = dict(doc_ids=selected or None, year_range=year_range, history=history, mode=mode, top_k=top_k,
                  use_reranker=use_rerank, use_query_rewriting=use_rw and s.use_query_rewriting,
                  use_hyde=use_rw and s.use_hyde)
    with st.chat_message("assistant", avatar="📚"):
        final: GroundedAnswer | None = None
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
                st.caption("🔎 Retrieving evidence, then generating…")
                st.write_stream(tokens())
            placeholder.empty()
            final = holder.get("answer")
        else:
            with st.spinner("Retrieving evidence and generating a grounded answer…"):
                final = app.ask(question, **kwargs)
        if final is not None:
            qa_id = None
            if final.status != "error":
                hist = app.db.list_history(1)
                qa_id = hist[0]["id"] if hist else None
            render_answer(final, key=f"n{len(st.session_state['chat'])}", qa_id=qa_id)
            st.session_state["chat"].append({"question": question, "answer": final, "qa_id": qa_id})

# ------------------------------------------------------------------ export
if st.session_state["chat"]:
    lines = [f"# Citense session – {datetime.now():%Y-%m-%d %H:%M}\n"]
    for t in st.session_state["chat"]:
        a: GroundedAnswer = t["answer"]
        lines.append(f"## Q: {t['question']}\n\n{a.answer}\n")
        lines.append(f"_Status: {a.status} · faithfulness {a.faithfulness:.0%}_\n")
        for c in a.citations:
            lines.append(f"[{c.marker}] {c.title} ({c.year or 'n.d.'}), p.{c.page}" +
                         (f", {c.section}" if c.section else ""))
        lines.append("")
    st.download_button("⬇️ Export conversation (Markdown)", "\n".join(lines), file_name="citense_session.md")
