"""Settings: personal preferences for this browser session. Nothing here changes the app for other people, and
service configuration (AI providers, credentials, database) lives in hosting secrets / `citense configure`."""
from __future__ import annotations

import streamlit as st

from ui import base_app, get_app, page, public_mode

page("Settings", "⚙️", subtitle="Choose how Citense answers. Preferences apply to your session only.",
     eyebrow="Preferences")
app = get_app()
s = app.settings
prefs = dict(st.session_state.get("prefs") or {})
ui_prefs = dict(st.session_state.get("ui_prefs") or {})

LENGTHS = {"Short": 400, "Medium": 900, "Detailed": 1600}
EVIDENCE = {"Answer Anyway": 0.0, "Balanced": 0.02, "Strong Evidence Only": 0.2}
current_length = min(LENGTHS, key=lambda k: abs(LENGTHS[k] - s.max_tokens))
current_evidence = min(EVIDENCE, key=lambda k: abs(EVIDENCE[k] - s.min_rerank_score))

with st.form("preferences"):
    st.subheader("Answers")
    c1, c2 = st.columns(2)
    length = c1.select_slider("Answer Length", list(LENGTHS), value=current_length)
    top_k = c2.slider("Sources per Answer", 2, 15, s.top_k, help="How many passages an answer may draw on.")
    c1, c2 = st.columns(2)
    strict = c1.toggle("Remove Unverified Statements", s.strict_mode,
                       help="On: statements the sources don't support are removed. Off: they are kept but highlighted.")
    broad = c2.toggle("Broader Search", s.use_query_rewriting or s.use_hyde,
                      help="Also searches related phrasings of each question. Finds more, takes a little longer.")
    evidence = st.select_slider("When Evidence Is Weak", list(EVIDENCE), value=current_evidence,
                                help="How sure Citense must be that your papers cover a question before answering.")

    st.subheader("Display")
    show_flow = st.toggle("Show Agent Activity by Default", bool(ui_prefs.get("show_flow", True)),
                          help="Draw a live network of the agents while reports, comparisons and reviews run. "
                               "You can also switch it on or off on each page.")
    skip_refs = st.toggle("Ignore Reference Lists in Uploads", s.drop_references,
                          help="Applies to papers you add from now on.")
    saved = st.form_submit_button("Save Preferences", type="primary")

if saved:
    new_prefs = {"max_tokens": LENGTHS[length], "top_k": int(top_k), "strict_mode": bool(strict),
                 "use_query_rewriting": bool(broad), "use_hyde": bool(broad), "drop_references": bool(skip_refs),
                 "min_rerank_score": EVIDENCE[evidence]}
    try:
        base_app().with_preferences(new_prefs)  # validates the values before they are kept
        st.session_state["prefs"] = new_prefs
        st.session_state["ui_prefs"] = {**ui_prefs, "show_flow": bool(show_flow)}
        st.success("Preferences saved for this session.")
    except Exception as e:
        st.error(f"Could not save preferences: {e}")
if prefs and st.button("Reset to Defaults"):
    st.session_state["prefs"] = {}
    st.rerun()

st.subheader("AI Assistant")
if getattr(app, "ai_connected", not app.llm.is_extractive):
    providers = [label for label, _ in getattr(app.llm, "providers", [])]
    chain = " → ".join(providers) if providers else "configured"
    st.markdown(f"Connected · {chain}. Answers, reports and reviews are written by the AI Assistant and "
                "fact-checked against your papers." + (" If one provider is busy or out of free quota, the next "
                                                        "takes over automatically." if len(providers) > 1 else ""))
else:
    st.markdown("**Not connected.** Citense is working in quote mode: answers show the most relevant passages "
                "from your papers.")
    problem = getattr(app, "llm_problem", "") or ""
    if problem:
        st.caption(problem.replace("Run `citense configure` or add the hosting secrets.", "").strip() +
                   " Add CITENSE_LLM_ACCOUNT_ID and CITENSE_LLM_API_KEY (or CITENSE_GROQ_API_KEY / "
                   "CITENSE_GEMINI_API_KEY) to the app's secrets, then reboot the app.")
    if not public_mode():
        st.markdown("To connect the AI Assistant, run this once in a terminal from the project folder, then restart:")
        st.code("citense configure", language="bash")

st.subheader("Your Data")
if public_mode():
    hours = app.settings.upload_ttl_hours
    keep = f"for {hours:.0f} hours" if hours else "until you delete them"
    st.markdown(f"Papers you upload are private to your session and kept {keep}, then deleted automatically along "
                "with their reports. The demo library is shared and read-only. Bookmark this page's address to come "
                "back to your library.")
    mine = app.my_documents()
    c1, _ = st.columns([1, 3])
    if mine and c1.button(f"Delete My {len(mine)} Upload{'s' * (len(mine) != 1)} Now"):
        for d in mine:
            app.delete_document(d.doc_id)
        st.success("Your uploads were deleted.")
else:
    st.markdown(f"Your library and history are stored in the {app.db.location} database.")
c1, _ = st.columns([1, 3])
if c1.button("Clear My Question History"):
    with app.db.connect() as con:
        if app.is_session:
            con.execute("DELETE FROM qa_history WHERE owner=?", (app.owner,))
        else:
            con.execute("DELETE FROM qa_history")
    st.success("Question history cleared.")
