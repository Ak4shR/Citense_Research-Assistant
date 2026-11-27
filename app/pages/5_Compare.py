"""Compare papers: agents read several papers and lay them side by side in a dashboard."""
from __future__ import annotations

import html
import re

import streamlit as st

from ui import (PALETTE, cited_html, empty_state, get_app, page, panel, plotly_ok, section, stretch, style_fig,
                svg_icon)

page("Compare papers", "🧮", eyebrow="Analyse",
     subtitle="Pick two to six papers. Citense's agents read each one, fill in the same aspects for all of them, "
              "fact-check every cell and summarise how they agree and differ.")
app = get_app()
docs = app.documents()
if len(docs) < 2:
    empty_state("Add at least two papers", "Comparisons need two or more papers. Add some on the Library page, or "
                "load the demo library from the Overview page.", icon="library_add")
    st.stop()

labels = {d.doc_id: f"{d.title} ({d.year or 'n.d.'})" for d in docs}
prev = [d for d in st.session_state.get("compare_ids", []) if d in labels]
selected = st.multiselect("Papers to compare", list(labels), default=prev or list(labels)[:3],
                          format_func=lambda k: labels[k], max_selections=6,
                          help="Choose between 2 and 6 papers.")
c1, _ = st.columns([1, 4])
go = c1.button("Compare papers", type="primary", disabled=len(selected) < 2, **stretch(st.button))
if len(selected) < 2:
    st.caption("Select at least two papers.")

key = tuple(selected)
results = st.session_state.setdefault("comparisons", {})
if go:
    bar = st.progress(0.0, text="Starting…")
    try:
        results[key] = app.compare_papers(selected, progress=lambda label, f: bar.progress(min(max(f, 0.0), 1.0),
                                                                                             text=label))
        st.session_state["compare_ids"] = selected
    except Exception as e:
        bar.empty()
        st.error(f"Could not compare these papers: {e}")
        st.stop()
    bar.empty()

comp = results.get(key)
if comp is None:
    empty_state("Ready when you are", "Click <b>Compare papers</b> to build the side-by-side view.", icon="compare_arrows")
    st.stop()


def short(d: str) -> str:
    from citense.agents.paper_intel import short_name

    return short_name(comp.titles.get(d, d))


names = {d: short(d) for d in comp.doc_ids}
colors = {d: PALETTE[i % len(PALETTE)] for i, d in enumerate(comp.doc_ids)}

# ---------------------------------------------------------------- paper cards
cols = st.columns(len(comp.doc_ids))
for col, d in zip(cols, comp.doc_ids):
    n_ok = sum(c.status == "verified" for c in comp.cells if c.doc_id == d)
    col.markdown(f'<div class="cz-panel cz-pcard" style="--pc:{colors[d]}"><div class="nm">'
                 f'<span style="color:{colors[d]}">●</span> {html.escape(names[d])}</div>'
                 f'<div class="tt">{html.escape(comp.titles[d])} · {comp.years.get(d) or "n.d."}</div>'
                 f'<div class="tt">{n_ok}/{len(comp.aspects)} aspects found</div></div>', unsafe_allow_html=True)

# ---------------------------------------------------------------- at a glance
st.markdown(
    f'<div class="cz-panel tldr"><h4>{svg_icon("sparkles", 15)}At a glance</h4>'
    f'<div class="body">{html.escape(comp.summary)}</div></div>', unsafe_allow_html=True)
c1, c2 = st.columns(2, gap="medium")
with c1:
    panel("Similarities", ("<ul>" + "".join(f"<li>{html.escape(s)}</li>" for s in comp.similarities) + "</ul>")
          if comp.similarities else "No clear overlaps found.", "layers", "" if comp.similarities else "muted")
with c2:
    panel("Differences", ("<ul>" + "".join(f"<li>{html.escape(s)}</li>" for s in comp.differences) + "</ul>")
          if comp.differences else "No clear differences found.", "compare_arrows", "" if comp.differences else "muted")
if comp.best_for:
    panel("Which paper when", "<ul>" + "".join(
        f"<li><b>{html.escape(b.get('paper', ''))}</b>: {html.escape(b.get('use_when', ''))}</li>"
        for b in comp.best_for) + "</ul>", "target")
if comp.synthesis_source == "llm":
    st.caption("This summary was written by the AI from the verified table below.")

# ---------------------------------------------------------------- comparison matrix
section("Side by side", "Each cell was researched in that paper only and fact-checked. Hover a number for its page.")
head = "".join(f'<th><span class="sw" style="background:{colors[d]}"></span>{html.escape(names[d])}</th>'
               for d in comp.doc_ids)
rows = []
for aspect in comp.aspects:
    tds = []
    for d in comp.doc_ids:
        c = comp.cell(d, aspect)
        if c is None or c.status != "verified":
            tds.append('<td class="nr">Not reported</td>')
        else:
            tds.append(f"<td>{cited_html(c.text, c.citations)}</td>")
    rows.append(f"<tr><th>{html.escape(aspect)}</th>{''.join(tds)}</tr>")
st.markdown(f'<div class="cz-matrix-wrap"><table class="cz-matrix"><thead><tr><th></th>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>', unsafe_allow_html=True)

# ---------------------------------------------------------------- results, overlap, similarity
section("Numbers and overlap")
tab_res, tab_overlap, tab_sim, tab_trace = st.tabs(["Reported results", "Datasets & methods", "Content similarity",
                                                     "How it was made"])
import pandas as pd  # noqa: E402

with tab_res:
    if not comp.results:
        st.info("None of these papers reported results Citense could extract.")
    elif plotly_ok():
        import plotly.express as px

        df = pd.DataFrame(comp.results)
        counts = df.groupby("metric")["doc_id"].nunique().sort_values(ascending=False)
        shared = [m for m, n in counts.items() if n >= 2]
        options = shared or list(counts.index)
        metric = st.selectbox("Measure", options, help="Measures reported by two or more papers are listed first."
                              if shared else "No measure is shared by two papers; showing each paper's own.")
        sub = df[df["metric"] == metric].copy()
        sub["label"] = sub["method"] + (" · " + sub["dataset"] if sub["dataset"].nunique() > 1 else "")
        higher = bool(sub["higher_is_better"].iloc[0])
        sub = sub.sort_values("value", ascending=not higher)
        fig = px.bar(sub, x="value", y="label", color="paper", orientation="h", text="value",
                     color_discrete_map={names[d]: colors[d] for d in comp.doc_ids},
                     labels={"value": metric, "label": "", "paper": "Paper"})
        fig.update_traces(texttemplate="%{text:.4g}", textposition="outside", marker_line_width=0, cliponaxis=False)
        fig.update_layout(title=f"{metric} ({'higher' if higher else 'lower'} is better)", bargap=0.35)
        fig.update_yaxes(categoryorder="array", categoryarray=list(sub["label"])[::-1])
        st.plotly_chart(style_fig(fig, height=max(280, 44 * len(sub) + 110)), **stretch(st.plotly_chart))
        st.caption("Papers use different setups, so treat cross-paper numbers as a guide, not a controlled experiment.")
        st.dataframe(df[["paper", "method", "dataset", "metric", "value"]].rename(columns=str.capitalize),
                     hide_index=True, **stretch(st.dataframe))

with tab_overlap:
    def overlap(kind: dict[str, list[str]], label: str):
        items = sorted({x for v in kind.values() for x in v}, key=str.lower)
        if not items:
            st.caption(f"No {label.lower()} found.")
            return
        table = pd.DataFrame({names[d]: ["✓" if x in kind.get(d, []) else "" for x in items] for d in comp.doc_ids},
                             index=items)
        table.index.name = label
        st.dataframe(table, **stretch(st.dataframe))

    c1, c2 = st.columns(2)
    with c1:
        overlap(comp.datasets, "Dataset")
    with c2:
        overlap(comp.methods, "Method")

with tab_sim:
    if comp.similarity and plotly_ok():
        import plotly.graph_objects as go

        labels_short = [names[d] for d in comp.doc_ids]
        fig = go.Figure(go.Heatmap(z=comp.similarity, x=labels_short, y=labels_short, zmin=0, zmax=1,
                                   colorscale=[[0, "#0e1a33"], [0.5, "#2370cd"], [1, "#b6d5f8"]],
                                   text=[[f"{v:.2f}" for v in row] for row in comp.similarity],
                                   texttemplate="%{text}", hovertemplate="%{y} ↔ %{x}: %{z:.2f}<extra></extra>",
                                   colorbar=dict(title="Similarity", tickfont=dict(color="#8f9bb6"))))
        fig.update_layout(title="How similar the papers' content is (1 = identical)")
        st.plotly_chart(style_fig(fig, height=360 + 20 * len(labels_short)), **stretch(st.plotly_chart))
    else:
        st.caption("Similarity isn't available for these papers yet.")

with tab_trace:
    st.caption("Plan → extract facts → research each paper → analyse → fact-check → research gaps again → "
               "summarise → assemble")
    st.dataframe(pd.DataFrame([{"Step": s.agent, "What it did": s.detail, "Time (ms)": s.ms} for s in comp.steps]),
                 hide_index=True, **stretch(st.dataframe))

matrix = pd.DataFrame({names[d]: [re.sub(r"\s*\[\d+\]", "", (comp.cell(d, a).text if comp.cell(d, a) else ""))
                                  for a in comp.aspects] for d in comp.doc_ids}, index=comp.aspects)
c1, c2, _ = st.columns([1, 1, 3])
c1.download_button("Download comparison", comp.report_markdown, file_name="paper-comparison.md", mime="text/markdown")
c2.download_button("Download table (CSV)", matrix.to_csv(), file_name="paper-comparison.csv", mime="text/csv")
