"""Citense - overview.  Run with:  streamlit run app/Home.py"""
from __future__ import annotations

import html

import streamlit as st

from ui import _logo_svg, card, empty_state, get_app, kpis, page, section

page("Overview", "📚", header=False)
app = get_app()

st.markdown(
    f"""
<div class="cz-hero">
  <div class="logo">{_logo_svg(88)}</div>
  <div class="cz-eyebrow">Research intelligence</div>
  <h2>Understand any paper in minutes. Compare many at a glance.</h2>
  <p>Citense turns academic papers into structured reports and side-by-side comparison dashboards: key findings,
  methods, architecture, data and results, every statement linked to the exact page it came from and checked
  before you see it.</p>
</div>
""",
    unsafe_allow_html=True,
)

if hasattr(st, "page_link"):
    c1, c2, c3, _ = st.columns([1.2, 1.2, 1, 2])
    for col, (path, label, icon) in zip((c1, c2, c3), [
            ("pages/8_Paper_report.py", "Open a paper report", ":material/summarize:"),
            ("pages/5_Compare.py", "Compare papers", ":material/compare:"),
            ("pages/2_Ask.py", "Ask a question", ":material/forum:")]):
        try:
            col.page_link(path, label=label, icon=icon)
        except Exception:
            pass

if not getattr(app, "ai_connected", True):
    st.info("**AI isn't connected yet**, so Citense works in quote mode: reports, comparisons and answers are built "
            "from the most relevant passages. Run `citense configure` once in Terminal, then restart, for fully "
            "written reports.")

stats = app.db.stats()
reports_dir = app.settings.workspace / "reports"
n_reports = len(list(reports_dir.glob("*.json"))) if reports_dir.exists() else 0
kpis([
    ("Papers", stats["documents"], "in your library"),
    ("Paper reports", n_reports, "ready to open"),
    ("Questions answered", stats["questions"], "all with citations"),
    ("Literature reviews", len(app.list_reviews()), "saved to your workspace"),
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

section("What Citense does")
features = [
    ("Paper reports", "A structured dashboard for any paper: summary, problem, contributions, method and "
     "architecture, data, results with charts, and limitations.", "report"),
    ("Compare papers", "Select up to six papers and get a side-by-side matrix, shared results charts, overlap of "
     "datasets and methods, and a summary of how they agree and differ.", "compare_arrows"),
    ("Every claim checked", "Statements, numbers and quotes are checked against the cited passage. Anything the "
     "paper doesn't support is removed, never guessed.", "verified"),
    ("Ask your library", "Ask anything across your papers and get a clear answer with numbered citations, or an "
     "honest \"not covered\".", "forum"),
    ("Literature reviews", "Give a topic and get a structured, fully referenced review drawn from your papers.",
     "auto_stories"),
    ("Themes & trends", "See the main themes in your library, which papers are alike, and which ideas are gaining "
     "attention.", "insights"),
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
             ("2", "Report or compare", "Open a report on one paper, or pick several to compare."),
             ("3", "Read with confidence", "Hover any citation number to see its page; open Sources for the passage.")]
    items = "".join(f'<div class="cz-list-item" style="justify-content:flex-start;gap:14px">'
                    f'<div class="cz-step">{n}</div><div><div class="t">{t}</div><div class="s">{d}</div></div></div>'
                    for n, t, d in steps)
    st.markdown(f'<div class="cz-list">{items}</div>', unsafe_allow_html=True)
