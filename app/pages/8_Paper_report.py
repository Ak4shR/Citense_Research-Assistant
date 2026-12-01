"""Paper reports: a structured, fact-checked dashboard for one paper."""
from __future__ import annotations

import html
import json

import streamlit as st

from flow import flow_from_steps, render_flow
from ui import (PALETTE, LiveFlow, chips, cited_html, empty_state, flow_toggle, get_app, kpis, page, panel, plotly_ok,
                section, stretch, style_fig, svg_icon)

page("Paper Reports", "📑", eyebrow="Analyse",
     subtitle="A structured report on any paper: what it tackles, how it works, what it found and where it falls "
              "short. Every statement is researched in the paper itself and checked against the cited passage.")
app = get_app()
docs = app.documents()
if not docs:
    empty_state("No papers yet", "Add papers on the Library page, or load the demo library from the Overview page.",
                icon="library_add")
    st.stop()

labels = {d.doc_id: f"{d.title} ({d.year or 'n.d.'})" for d in docs}
default = st.session_state.get("report_doc")
try:
    c1, c2 = st.columns([4, 1.2], vertical_alignment="bottom")
except TypeError:  # older Streamlit
    c1, c2 = st.columns([4, 1.2])
doc_id = c1.selectbox("Paper", list(labels), format_func=lambda k: labels[k],
                      index=list(labels).index(default) if default in labels else 0)
st.session_state["report_doc"] = doc_id
cached = app.cached_report(doc_id)
run = c2.button("Regenerate Report" if cached else "Generate Report", type="primary", **stretch(st.button))
show_flow = flow_toggle("report")

report = cached
if run:
    flow = LiveFlow("report", show_flow)
    bar = st.progress(0.0, text="Starting…")
    try:
        report = app.paper_report(doc_id, refresh=True,
                                  progress=lambda label, f: bar.progress(min(max(f, 0.0), 1.0), text=label),
                                  on_event=flow.sink)
    except Exception as e:  # surface a readable error instead of a stack trace
        bar.empty()
        st.error(f"Could not build the report: {e}")
        st.stop()
    bar.empty()

if report is None:
    empty_state("No report yet", "Click <b>Generate Report</b>. Citense's agents read the paper section by section, "
                "extract its methods, data and results, and fact-check every statement.", icon="report")
    st.stop()

ex = report.extraction
verified = [s for s in report.sections if s.status == "verified"]

# ---------------------------------------------------------------- header
authors = ", ".join(report.authors[:6]) + (" et al." if len(report.authors) > 6 else "")
meta = " · ".join(x for x in [authors or None, str(report.year) if report.year else None,
                              (f"{report.n_pages} page" + "s" * (report.n_pages != 1)) if report.n_pages else None]
                if x)
_doc = app.db.get_document(report.doc_id)
_link = ""
if _doc is not None and _doc.url and _doc.url.startswith("https://arxiv.org/"):
    _link = (f'<a class="cz-pill" href="{html.escape(_doc.url)}" target="_blank" rel="noopener" '
             f'style="text-decoration:none">View on arXiv ↗</a>')
st.markdown(
    f'<div class="cz-panel cz-paperhead"><div class="ttl">{html.escape(report.title)}</div>'
    f'<div class="meta">{html.escape(meta)}</div>'
    f'<div class="cz-meta"><span class="badge" style="color:#4ade80;background:rgba(34,197,94,.12)">'
    f'{svg_icon("verified", 14)}{report.overall_faithfulness:.0%} of statements verified</span>'
    f'<span class="cz-pill"><b>{len(report.references)}</b> passages cited</span>'
    f'<span class="cz-pill"><b>{len(verified)}/{len(report.sections)}</b> sections covered</span>{_link}</div>'
    f'{chips(report.keywords, "cyan") if report.keywords else ""}</div>',
    unsafe_allow_html=True)

kpis([
    ("Datasets", len(ex.datasets) if ex else 0, ", ".join(ex.datasets[:3]) if ex and ex.datasets else "none found"),
    ("Methods Compared", len(ex.methods) if ex else 0, ", ".join(ex.methods[:3]) if ex and ex.methods else "none found"),
    ("Reported Results", len(ex.results) if ex else 0, "numbers checked against the text"),
    ("Sections Covered", f"{len(verified)}/{len(report.sections)}", "with cited evidence"),
])


def _title(name: str) -> str:
    small = {"and", "of", "the", "in", "on", "for", "&"}
    return " ".join(w if (w in small and i) else w[:1].upper() + w[1:] for i, w in enumerate(name.split()))


def _panel(title: str, icon: str, cls: str = "") -> None:
    s = report.section(title)
    if s is None or s.status != "verified" or not s.text:
        panel(_title(title), "Not covered in the paper.", icon, "muted")
    else:
        panel(_title(title), cited_html(s.text, report.references), icon, cls)  # markers renumbered report-wide


_panel("Summary", "sparkles", "tldr")
left, right = st.columns(2, gap="medium")
with left:
    _panel("Research problem", "target")
    _panel("Method & architecture", "layers")
    _panel("Key results", "chart")
with right:
    _panel("Key contributions", "sparkles")
    _panel("Data & experimental setup", "database")
    _panel("Limitations & future work", "alert")

# ---------------------------------------------------------------- results dashboard
if ex and ex.results and plotly_ok():
    import pandas as pd
    import plotly.express as px

    section("Reported Results", "Every number below was found in the paper and checked against its sentence.")
    df = pd.DataFrame([r.model_dump() for r in ex.results])
    metrics = list(dict.fromkeys(df["metric"]))
    tab_chart, tab_table = st.tabs(["Chart", "Table"])
    with tab_chart:
        from citense.analysis.compare_insights import metric_label

        metric = st.selectbox("Measure", metrics, key="report_metric", format_func=metric_label) \
            if len(metrics) > 1 else metrics[0]
        sub = df[df["metric"] == metric].copy()
        sub["label"] = sub["method"] + (" · " + sub["dataset"] if sub["dataset"].nunique() > 1 else "")
        higher = bool(sub["higher_is_better"].iloc[0])
        sub = sub.sort_values("value", ascending=not higher)
        fig = px.bar(sub, x="value", y="label", orientation="h", text="value",
                     color_discrete_sequence=[PALETTE[0]], labels={"value": metric_label(metric), "label": ""})
        fig.update_traces(texttemplate="%{text:.4g}", textposition="outside", marker_line_width=0, cliponaxis=False,
                          hovertemplate="%{y}<br>" + metric_label(metric) + ": %{x:.4g}<extra></extra>")
        fig.update_layout(title=f"{metric_label(metric)} ({'higher' if higher else 'lower'} is better)")
        fig.update_yaxes(categoryorder="array", categoryarray=list(sub["label"])[::-1])
        st.plotly_chart(style_fig(fig, height=max(260, 46 * len(sub) + 90)), **stretch(st.plotly_chart))
    with tab_table:
        show = df[["method", "dataset", "metric", "value", "evidence", "page"]].rename(columns=str.capitalize)
        st.dataframe(show, hide_index=True, **stretch(st.dataframe))

if ex and (ex.datasets or ex.methods):
    c1, c2 = st.columns(2)
    if ex.datasets:
        with c1:
            panel("Datasets", chips(ex.datasets), "database")
    if ex.methods:
        with c2:
            panel("Methods & Baselines", chips(ex.methods), "layers")

# ---------------------------------------------------------------- sources, trace, export
with st.expander(f"Sources ({len(report.references)})"):
    for c in report.references:
        st.markdown(f'<div class="src-card"><b>[{c.marker}]</b> <span class="src-meta">p.{c.page}'
                    f'{" · " + html.escape(c.section) if c.section else ""}</span><br>'
                    f'<span class="muted">{html.escape(c.snippet[:420])}</span></div>', unsafe_allow_html=True)
with st.expander("How This Report Was Made", expanded=bool(run and show_flow)):
    st.markdown(render_flow(flow_from_steps("report", report.steps)), unsafe_allow_html=True)
    import pandas as pd

    st.dataframe(pd.DataFrame([{"Step": s.agent, "What it did": s.detail, "Time (ms)": s.ms} for s in report.steps]),
                 hide_index=True, **stretch(st.dataframe))
c1, c2, _ = st.columns([1, 1, 3])
slug = "".join(ch if ch.isalnum() else "-" for ch in report.title.lower())[:50].strip("-") or "report"
c1.download_button("Download Report", report.report_markdown, file_name=f"{slug}.md", mime="text/markdown")
c2.download_button("Download Data (JSON)", json.dumps(report.model_dump(), indent=2, default=str),
                   file_name=f"{slug}.json", mime="application/json")
