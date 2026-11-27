"""Citense - overview.  Run with:  streamlit run app/Home.py"""
from __future__ import annotations

import html

import streamlit as st

from ui import card, empty_state, get_app, kpis, page, section

page("Overview", "📚", header=False)
app = get_app()

st.markdown(
    """
<div class="cz-hero">
  <div class="cz-eyebrow">Your research assistant</div>
  <h2>Answers you can trace back to the page.</h2>
  <p>Ask questions about your papers, get literature reviews written for you, and see what your library
  covers. Every statement links to the exact passage it came from, and anything that can't be backed by
  your papers is left out.</p>
</div>
""",
    unsafe_allow_html=True,
)

if not getattr(app, "ai_connected", True):
    st.info("**AI answers aren't connected yet**, so Citense answers by quoting the most relevant passages. "
            "To get written answers and literature reviews, run `citense configure` once in Terminal from the "
            "project folder, then restart the app.")

stats = app.db.stats()
reviews = len(app.list_reviews()) if hasattr(app, "list_reviews") else 0
kpis([
    ("Papers", stats["documents"], "in your library"),
    ("Questions answered", stats["questions"], "all with citations"),
    ("Literature reviews", reviews, "saved to your workspace"),
])

if stats["documents"] == 0:
    empty_state("Your library is empty",
                "Upload PDFs or import papers from arXiv on the Library page, or load the demo library to see "
                "how Citense works.", icon="library_add")
    c1, _ = st.columns([1, 3])
    if c1.button("Load demo library", type="primary"):
        bar = st.progress(0.0, text="Adding papers…")
        rep = app.ingest_samples(lambda f, name: bar.progress(min(f, 1.0), text=f"Adding {name}"))
        bar.empty()
        st.success(f"Added {len(rep['added'])} papers.")
        st.rerun()

section("What you can do")
features = [
    ("Ask your library", "Ask anything about your papers and get a clear answer with numbered citations. "
     "If your papers don't cover it, Citense says so instead of guessing.", "forum"),
    ("Write literature reviews", "Give a topic and get a structured review with background, methods, findings "
     "and open problems, each section fully referenced.", "auto_stories"),
    ("Every claim checked", "Statements, numbers and quotes are checked against the cited passage before you "
     "see them. Anything unsupported is removed.", "verified"),
    ("Discover themes", "See the main topics in your library, which papers are alike, and which ideas are "
     "gaining or losing attention over time.", "insights"),
    ("Compare studies", "Pull methods, datasets and results out of each paper into one table, then compare "
     "them side by side.", "compare_arrows"),
    ("Private by design", "Your papers and notes stay in your own workspace on this computer.", "lock"),
]
for row in range(0, len(features), 3):
    cols = st.columns(3)
    for col, (title, body, icon) in zip(cols, features[row:row + 3]):
        with col:
            card(title, body, icon)

left, right = st.columns([3, 2], gap="large")
with left:
    section("Recently added")
    docs = app.documents()
    if docs:
        items = "".join(
            f'<div class="cz-list-item"><div><div class="t">{html.escape(d.title)}</div>'
            f'<div class="s">{d.year or "Year unknown"}'
            f'{f" · {d.n_pages} page" + "s" * (d.n_pages != 1) if d.n_pages else ""}</div></div></div>'
            for d in docs[:6])
        st.markdown(f'<div class="cz-list">{items}</div>', unsafe_allow_html=True)
    else:
        st.caption("No papers yet.")
with right:
    section("How it works")
    steps = [("1", "Add papers", "Upload PDFs or import them from arXiv."),
             ("2", "Ask or review", "Ask a question or pick a topic for a literature review."),
             ("3", "Read with confidence", "Open Sources under any answer to see the passage each number points to.")]
    items = "".join(f'<div class="cz-list-item" style="justify-content:flex-start;gap:14px">'
                    f'<div class="cz-ico" style="flex:0 0 32px;height:32px;font-weight:700">{n}</div>'
                    f'<div><div class="t">{t}</div><div class="s">{d}</div></div></div>' for n, t, d in steps)
    st.markdown(f'<div class="cz-list">{items}</div>', unsafe_allow_html=True)
