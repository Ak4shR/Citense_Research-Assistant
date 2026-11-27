"""Settings: user preferences for answers, reviews and data. Service configuration (AI provider, credentials,
models, retrieval internals) lives in .env / `citense configure`, not in the UI."""
from __future__ import annotations

import streamlit as st

from ui import demo_mode, get_app, page

page("Settings", "⚙️", subtitle="Choose how Citense answers and manage your data.", eyebrow="Account")
app = get_app()
s = app.settings

LENGTHS = {"Short": 400, "Medium": 900, "Detailed": 1600}
current_length = min(LENGTHS, key=lambda k: abs(LENGTHS[k] - s.max_tokens))

with st.form("preferences"):
    st.subheader("Answers")
    c1, c2 = st.columns(2)
    length = c1.select_slider("Answer length", list(LENGTHS), value=current_length)
    top_k = c2.slider("Sources per answer", 2, 15, s.top_k, help="How many passages an answer may draw on.")
    c1, c2 = st.columns(2)
    strict = c1.toggle("Remove statements that can't be verified", s.strict_mode,
                       help="On: unverified statements are removed from answers. Off: they are kept but highlighted.")
    broad = c2.toggle("Broader search", s.use_query_rewriting or s.use_hyde,
                      help="Also searches for related phrasings of each question. Finds more, takes a little longer.")
    refuse = st.select_slider(
        "When evidence is weak", ["Answer anyway", "Balanced", "Only answer with strong evidence"],
        value="Balanced" if 0.0 < s.min_rerank_score < 0.1 else
        ("Answer anyway" if s.min_rerank_score <= 0.0 else "Only answer with strong evidence"),
        help="How confident Citense must be that your papers cover a question before answering it.")

    st.subheader("Library")
    skip_refs = st.toggle("Ignore reference lists when searching", s.drop_references,
                          help="Applies to papers added from now on.")

    saved = st.form_submit_button("Save preferences", type="primary")

if saved:
    new = s.model_copy(update={
        "max_tokens": LENGTHS[length], "top_k": int(top_k), "strict_mode": strict,
        "use_query_rewriting": broad, "use_hyde": broad, "drop_references": skip_refs,
        "min_rerank_score": {"Answer anyway": 0.0, "Balanced": 0.02, "Only answer with strong evidence": 0.2}[refuse],
    })
    try:
        app.apply_settings(new)
        st.success("Preferences saved.")
    except Exception as e:
        st.error(f"Could not save preferences: {e}")

st.subheader("AI assistant")
if getattr(app, "ai_connected", not app.llm.is_extractive):
    st.markdown("Connected. Answers and literature reviews are written by the AI assistant and fact-checked "
                "against your papers.")
else:
    st.markdown("**Not connected.** Citense is answering in quote mode, showing the most relevant passages "
                "from your papers. To connect the AI assistant, run this once in Terminal from the project "
                "folder, then restart the app:")
    st.code("citense configure", language="bash")

st.subheader("Your data")
st.caption(f"Papers, history and reviews are stored on this computer in `{app.settings.workspace}`.")
c1, _ = st.columns([1, 3])
if not demo_mode() and c1.button("Clear question history"):
    with app.db.connect() as con:
        con.execute("DELETE FROM qa_history")
    st.success("Question history cleared.")
