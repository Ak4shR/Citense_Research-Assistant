"""Citense - overview.  Run with:  streamlit run app/Home.py"""
from __future__ import annotations

import html

import streamlit as st

from ui import _logo_svg, card, empty_state, get_app, kpis, page, public_mode, section, stretch

page("Overview", "📚", header=False)
app = get_app()

st.markdown(
    f"""
<div class="cz-hero">
  <div class="logo">{_logo_svg(88)}</div>
  <div class="cz-eyebrow">Your Research Assistant</div>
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
            ("pages/8_Paper_report.py", "Open a Paper Report", ":material/summarize:"),
            ("pages/5_Compare.py", "Compare Papers", ":material/compare:"),
            ("pages/2_Ask.py", "Ask a Question", ":material/forum:")]):
        try:
            col.page_link(path, label=label, icon=icon)
        except Exception:
            pass

if not getattr(app, "ai_connected", True):
    msg = ("**The AI Assistant isn't connected**, so Citense works in quote mode: reports, comparisons and answers "
           "are built from the most relevant passages.")
    if not public_mode():
        msg += " Run `citense configure` once in a terminal, then restart, for fully written reports."
    st.info(msg)

with st.form("quick_add", clear_on_submit=True, border=False):
    try:
        c1, c2 = st.columns([5, 1], vertical_alignment="bottom")
    except TypeError:  # older Streamlit
        c1, c2 = st.columns([5, 1])
    link = c1.text_input("Add a Paper from arXiv", placeholder="Paste an arXiv link or id, e.g. "
                         "https://arxiv.org/abs/1706.03762", key="quick_link")
    quick = c2.form_submit_button("Add Paper", type="primary", **stretch(st.button))
if quick and link:
    from citense.ingest.arxiv_client import parse_arxiv_refs

    if not parse_arxiv_refs(link):
        st.warning("That doesn't look like an arXiv link or id. Example: https://arxiv.org/abs/1706.03762")
    else:
        with st.spinner("Fetching from arXiv…"):
            try:
                rows = app.import_arxiv_links(link, limit=3)
            except Exception as e:
                rows = []
                st.warning(str(e))
        for r in rows:
            if r["status"] in ("added", "exists"):
                st.success(f"{'Added' if r['status'] == 'added' else 'Already in your library'}: {r['title']}")
            else:
                st.error(f"arXiv:{r['ref']}: {r['error']}")

stats = app.stats()
kpis([
    ("Papers", stats["documents"], "in your library"),
    ("Paper Reports", app.report_count(), "ready to open"),
    ("Questions Answered", len(app.history(500)), "all with citations"),
    ("Literature Reviews", len(app.list_reviews()), "saved for you"),
])

if stats["documents"] == 0:
    empty_state("Your library is empty",
                "Upload PDFs or import papers from arXiv on the Library page, or load the demo library to see "
                "how Citense works.", icon="library_add")
    c1, _ = st.columns([1, 3])
    if c1.button("Load Demo Library", type="primary"):
        bar = st.progress(0.0, text="Adding papers…")
        rep = app.ingest_samples(lambda f, name: bar.progress(min(f, 1.0), text=f"Adding {name}"))
        bar.empty()
        st.success(f"Added {len(rep['added'])} papers.")
        st.rerun()

section("What Citense Does")
features = [
    ("Paper Reports", "A structured dashboard for any paper: summary, problem, contributions, method and "
     "architecture, data, results with charts, and limitations.", "report"),
    ("Compare Papers", "Select up to six papers for a results leaderboard, an evidence matrix, where they agree "
     "and conflict, shared datasets and methods, and a written synthesis.", "compare_arrows"),
    ("Every Claim Checked", "Statements, numbers and quotes are checked against the cited passage. Anything the "
     "paper doesn't support is removed, never guessed.", "verified"),
    ("Ask Your Library", "Ask anything across your papers and get a clear answer with numbered citations, or an "
     "honest \"not covered\".", "forum"),
    ("Literature Reviews", "Give a topic and get a structured, fully referenced review drawn from your papers.",
     "auto_stories"),
    ("Themes & Trends", "See the main themes in your library, which papers are alike, and which ideas are gaining "
     "attention.", "insights"),
]
for row in range(0, len(features), 3):
    cols = st.columns(3)
    for col, (title, body, icon) in zip(cols, features[row:row + 3]):
        with col:
            card(title, body, icon)

left, right = st.columns([3, 2], gap="large")
with left:
    section("Recently Added")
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
    section("How It Works")
    steps = [("1", "Add Papers", "Upload PDFs or import them from arXiv."),
             ("2", "Report or Compare", "Open a report on one paper, or pick several to compare."),
             ("3", "Watch the Agents", "Turn on Agent Activity to see each agent plan, search, write and fact-check."),
             ("4", "Read with Confidence", "Hover any citation number to see its page; open Sources for the passage.")]
    items = "".join(f'<div class="cz-list-item" style="justify-content:flex-start;gap:14px">'
                    f'<div class="cz-step">{n}</div><div><div class="t">{t}</div><div class="s">{d}</div></div></div>'
                    for n, t, d in steps)
    st.markdown(f'<div class="cz-list">{items}</div>', unsafe_allow_html=True)
