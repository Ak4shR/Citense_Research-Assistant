"""Compare papers: agents read several papers and lay them side by side in an analytical dashboard."""
from __future__ import annotations

import html
import re

import streamlit as st

from citense.analysis.compare_insights import (benchmarks, coverage, head_to_head, metric_label, set_overlap, takeaways,
                                               win_counts)
from flow import flow_from_steps, render_flow
from ui import (PALETTE, LiveFlow, cited_html, empty_state, flow_toggle, get_app, page, panel, plotly_ok, section,
                stretch, style_fig, svg_icon)

page("Compare Papers", "🧮", eyebrow="Analyse",
     subtitle="Pick two to six papers. Citense's agents read each one, answer the same questions for all of them, "
              "fact-check every cell, rank their reported results and explain where they agree and differ.")
app = get_app()
docs = app.documents()
if len(docs) < 2:
    empty_state("Add at least two papers", "Comparisons need two or more papers. Add some on the Library page, or "
                "load the demo library from the Overview page.", icon="library_add")
    st.stop()

labels = {d.doc_id: f"{d.title} ({d.year or 'n.d.'})" for d in docs}
prev = [d for d in st.session_state.get("compare_ids", []) if d in labels]
selected = st.multiselect("Papers to Compare", list(labels), default=prev or list(labels)[:3],
                          format_func=lambda k: labels[k], max_selections=6, help="Choose between 2 and 6 papers.")
try:
    c1, c2, c3, _ = st.columns([1.1, 1.4, 1, 2], vertical_alignment="center")
except TypeError:  # older Streamlit
    c1, c2, c3, _ = st.columns([1.1, 1.4, 1, 2])
go = c1.button("Compare Papers", type="primary", disabled=len(selected) < 2, **stretch(st.button))
with c2:
    show_flow = flow_toggle("compare")
regen = c3.button("Regenerate", disabled=tuple(selected) not in st.session_state.get("comparisons", {}),
                  help="Run the agents again instead of using the saved comparison.")
go = go or regen
if len(selected) < 2:
    st.caption("Select at least two papers.")

key = tuple(selected)
results = st.session_state.setdefault("comparisons", {})
if go:
    flow = LiveFlow("compare", show_flow)
    bar = st.progress(0.0, text="Starting…")
    try:
        results[key] = app.compare_papers(selected, on_event=flow.sink, refresh=regen,
                                          progress=lambda label, f: bar.progress(min(max(f, 0.0), 1.0), text=label))
        st.session_state["compare_ids"] = selected
    except Exception as e:
        bar.empty()
        st.error(f"Could not compare these papers: {e}")
        st.stop()
    bar.empty()

comp = results.get(key)
if comp is None:
    empty_state("Ready when you are", "Click <b>Compare Papers</b> to build the dashboard.", icon="compare_arrows")
    st.stop()


def short(d: str) -> str:
    from citense.agents.paper_intel import short_name

    return short_name(comp.titles.get(d, d))


names = {d: short(d) for d in comp.doc_ids}
colors = {d: PALETTE[i % len(PALETTE)] for i, d in enumerate(comp.doc_ids)}
cov = coverage(comp)
benches = benchmarks(comp.results)
wins = win_counts(benches, comp.doc_ids)
esc = html.escape


def swatch(d: str) -> str:
    return f'<span style="display:inline-block;width:9px;height:9px;border-radius:3px;background:{colors[d]}"></span>'


def md_bold(text: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", esc(text))


# ---------------------------------------------------------------- legend: one card per paper
cards = []
for d in comp.doc_ids:
    dots = "".join(f'<i class="{"on" if ok else ""}" title="{esc(a)}: {"found" if ok else "not reported"}"></i>'
                   for a, ok in cov[d].items())
    n_res = sum(r.get("doc_id") == d for r in comp.results)
    extra = f" · leads {wins[d]} benchmark{'s' * (wins[d] != 1)}" if wins.get(d) else ""
    cards.append(f'<div class="it" style="--pc:{colors[d]}"><div class="nm">{swatch(d)}{esc(names[d])}</div>'
                 f'<div class="sub">{esc(comp.titles[d][:90])} · {comp.years.get(d) or "n.d."}</div>'
                 f'<div class="sub">{sum(cov[d].values())}/{len(comp.aspects)} aspects · {n_res} results{extra}</div>'
                 f'<div class="cz-dots">{dots}</div></div>')
st.markdown(f'<div class="cz-legend">{"".join(cards)}</div>', unsafe_allow_html=True)

tab_over, tab_matrix, tab_bench, tab_data, tab_agents = st.tabs(
    ["Overview", "Evidence Matrix", "Benchmarks", "Methods & Data", "Agent Activity"])

# ---------------------------------------------------------------- overview
with tab_over:
    left, right = st.columns([1.35, 1], gap="large")
    with left:
        items = takeaways(comp, names)
        if items:
            lis = "".join(f'<li><span class="ic">{svg_icon(t["icon"], 15)}</span><div>{md_bold(t["text"])}</div></li>'
                          for t in items)
            panel("Key Takeaways", f'<ul class="cz-take">{lis}</ul>', "sparkles")
        panel("Summary", esc(comp.summary) or "No summary available.", "auto_stories", "tldr")
        if comp.synthesis_source == "llm":
            st.caption("Written by the AI Assistant from the verified evidence matrix.")
    with right:
        panel("Where They Agree", ("<ul>" + "".join(f"<li>{esc(s)}</li>" for s in comp.similarities) + "</ul>")
              if comp.similarities else "No clear overlaps found.", "layers", "" if comp.similarities else "muted")
        panel("Where They Differ", ("<ul>" + "".join(f"<li>{esc(s)}</li>" for s in comp.differences) + "</ul>")
              if comp.differences else "No clear differences found.", "compare_arrows",
              "" if comp.differences else "muted")
        if comp.best_for:
            panel("Which Paper When", "<ul>" + "".join(
                f"<li><b>{esc(b.get('paper', ''))}</b>: {esc(b.get('use_when', ''))}</li>"
                for b in comp.best_for) + "</ul>", "target")

    if plotly_ok():
        import plotly.express as px
        import plotly.graph_objects as go_

        c1, c2 = st.columns(2, gap="large")
        years = [(d, comp.years.get(d)) for d in comp.doc_ids if comp.years.get(d)]
        with c1:
            if len(years) >= 2:
                import pandas as pd

                tl = pd.DataFrame([{"Paper": names[d], "Year": y, "Aspects found": sum(cov[d].values()),
                                    "Results": sum(r.get("doc_id") == d for r in comp.results)} for d, y in years])
                fig = px.scatter(tl, x="Year", y="Paper", size="Aspects found", color="Paper", size_max=26,
                                 color_discrete_map={names[d]: colors[d] for d in comp.doc_ids},
                                 hover_data={"Results": True, "Aspects found": True})
                fig.update_layout(title="Publication Timeline", showlegend=False)
                fig.update_xaxes(dtick=1, tickformat="d")
                st.plotly_chart(style_fig(fig, height=120 + 46 * len(years)), **stretch(st.plotly_chart))
            else:
                st.caption("Publication years are needed for a timeline.")
        with c2:
            if comp.similarity:
                lab = [names[d] for d in comp.doc_ids]
                fig = go_.Figure(go_.Heatmap(z=comp.similarity, x=lab, y=lab, zmin=0, zmax=1,
                                             colorscale=[[0, "#0e1a33"], [0.5, "#2370cd"], [1, "#b6d5f8"]],
                                             text=[[f"{v:.2f}" for v in row] for row in comp.similarity],
                                             texttemplate="%{text}", hovertemplate="%{y} ↔ %{x}: %{z:.2f}<extra></extra>",
                                             colorbar=dict(title="Similarity", tickfont=dict(color="#8f9bb6"))))
                fig.update_layout(title="Content Similarity (1 = identical)")
                st.plotly_chart(style_fig(fig, height=320 + 18 * len(lab)), **stretch(st.plotly_chart))

# ---------------------------------------------------------------- evidence matrix
with tab_matrix:
    st.caption("Each cell was researched in that paper only and fact-checked. Hover a citation for its page.")
    chooser = getattr(st, "pills", None)
    if chooser is not None:
        try:
            shown = chooser("Aspects", comp.aspects, selection_mode="multi", default=comp.aspects, key="cmp_aspects")
        except TypeError:
            shown = comp.aspects
    else:
        shown = st.multiselect("Aspects", comp.aspects, default=comp.aspects, key="cmp_aspects")
    shown = [a for a in comp.aspects if a in (shown or comp.aspects)]
    gaps_only = st.toggle("Only Rows Where Papers Differ in Coverage", False, key="cmp_gaps",
                          help="Hide aspects that every paper reports (or none does).")
    head = "".join(f'<th>{swatch(d)} {esc(names[d])}</th>' for d in comp.doc_ids)
    rows = []
    for aspect in shown:
        found = [cov[d][aspect] for d in comp.doc_ids]
        if gaps_only and (all(found) or not any(found)):
            continue
        tds = []
        for d in comp.doc_ids:
            c = comp.cell(d, aspect)
            tds.append('<td class="nr">Not reported</td>' if c is None or c.status != "verified"
                       else f"<td>{cited_html(c.text, c.citations)}</td>")
        rows.append(f"<tr><th>{esc(aspect)}<br><small>{sum(found)}/{len(found)} papers</small></th>{''.join(tds)}</tr>")
    if rows:
        st.markdown(f'<div class="cz-matrix-wrap"><table class="cz-matrix"><thead><tr><th></th>{head}</tr></thead>'
                    f'<tbody>{"".join(rows)}</tbody></table></div>', unsafe_allow_html=True)
    else:
        st.caption("No rows match this filter.")

# ---------------------------------------------------------------- benchmarks
import pandas as pd  # noqa: E402

with tab_bench:
    if benches:
        st.caption(f"{len(benches)} benchmark{'s' * (len(benches) != 1)} reported by two or more of these papers. "
                   "Each paper's best reported number is shown; setups differ, so read gaps as indicative.")
        for b in benches[:8]:
            vals = [e["value"] for e in b.entries]
            lo, hi = min(vals), max(vals)
            rows = []
            for rank, e in enumerate(b.entries, 1):
                d = e["doc_id"]
                frac = 1.0 if hi == lo else ((e["value"] - lo) / (hi - lo) if b.higher_is_better
                                             else (hi - e["value"]) / (hi - lo))
                width = 14 + 86 * frac
                gap = b.gap_to_best(e["value"])
                gap_txt = "Best" if rank == 1 else (f"−{gap:.3g}" if gap > 0 else "Tie")
                page_txt = f" · p.{e['page']}" if e.get("page") else ""
                rows.append(
                    f'<div class="row{" lead" if rank == 1 else ""}" style="--pc:{colors.get(d, PALETTE[0])}" '
                    f'title="{esc(e.get("evidence") or "")}"><div class="rk">{rank}</div>'
                    f'<div class="who">{esc(names.get(d, e["paper"]))}<small>{esc(e["method"][:40])}{page_txt}</small></div>'
                    f'<div class="bar"><i style="width:{width:.0f}%"></i></div>'
                    f'<div class="val">{e["value"]:.4g}</div><div class="gap">{gap_txt}</div></div>')
            st.markdown(f'<div class="cz-board"><div class="hd"><b>{esc(metric_label(b.metric))} · {esc(b.dataset)}</b>'
                        f'<span>{"higher" if b.higher_is_better else "lower"} is better · {len(b.entries)} papers</span>'
                        f'</div>{"".join(rows)}</div>', unsafe_allow_html=True)
        if len(comp.doc_ids) > 1 and any(v[1] for v in head_to_head(benches, comp.doc_ids).values()):
            section("Head to Head", "Benchmarks won by the row paper against the column paper (wins / shared).")
            h2h = head_to_head(benches, comp.doc_ids)
            ths = "".join(f"<th>{swatch(d)} {esc(names[d])}</th>" for d in comp.doc_ids)
            trs = []
            for a in comp.doc_ids:
                tds = []
                for b_ in comp.doc_ids:
                    if a == b_:
                        tds.append('<td class="self">—</td>')
                        continue
                    w, n = h2h[(a, b_)]
                    share = w / n if n else 0
                    bg = f"rgba(74,222,128,{0.08 + 0.32 * share:.2f})" if n else "transparent"
                    tds.append(f'<td style="background:{bg}">{f"{w} / {n}" if n else "—"}</td>')
                trs.append(f'<tr><th class="r">{swatch(a)} {esc(names[a])}</th>{"".join(tds)}</tr>')
            st.markdown(f'<div class="cz-matrix-wrap" style="padding:10px"><table class="cz-h2h"><thead><tr><th></th>'
                        f'{ths}</tr></thead><tbody>{"".join(trs)}</tbody></table></div>', unsafe_allow_html=True)
    elif comp.results:
        st.info("These papers report results on different benchmarks, so there is nothing to rank side by side. "
                "All reported numbers are listed below.")
    else:
        st.info("None of these papers reported results Citense could extract.")
    if comp.results:
        with st.expander(f"All Reported Results ({len(comp.results)})", expanded=not benches):
            df = pd.DataFrame(comp.results)
            cols = [c for c in ("paper", "method", "dataset", "metric", "value", "page") if c in df.columns]
            st.dataframe(df[cols].rename(columns=str.capitalize), hide_index=True, **stretch(st.dataframe))

# ---------------------------------------------------------------- methods & data
with tab_data:
    def set_block(title: str, sets: dict[str, list[str]], icon: str) -> None:
        ov = set_overlap(sets)
        if not any(sets.values()):
            panel(title, "Nothing found.", icon, "muted")
            return
        from ui import chips

        body = ['<div class="cz-set">']
        body.append("<h5>Shared by all</h5>" + (chips(ov["all"], "cyan") if ov["all"] else
                                                 '<span class="muted">Nothing in common.</span>'))
        if ov["some"]:
            body.append("<h5>Shared by some</h5>" + "".join(
                f'<div style="margin:3px 0"><span class="cz-chip">{esc(item)}</span> '
                f'<span class="muted" style="font-size:.78rem">{", ".join(esc(names[d]) for d in docs_)}</span></div>'
                for item, docs_ in list(ov["some"].items())[:12]))
        for d in comp.doc_ids:
            if ov["unique"].get(d):
                body.append(f"<h5>{swatch(d)} Only {esc(names[d])}</h5>" + chips(ov["unique"][d][:12]))
        body.append("</div>")
        panel(title, "".join(body), icon)

    c1, c2 = st.columns(2, gap="large")
    with c1:
        set_block("Datasets", comp.datasets, "database")
    with c2:
        set_block("Methods & Baselines", comp.methods, "layers")

# ---------------------------------------------------------------- agents
with tab_agents:
    st.markdown(render_flow(flow_from_steps("compare", comp.steps)), unsafe_allow_html=True)
    st.dataframe(pd.DataFrame([{"Agent": s.agent, "What It Did": s.detail, "Time (ms)": s.ms} for s in comp.steps]),
                 hide_index=True, **stretch(st.dataframe))

matrix = pd.DataFrame({names[d]: [re.sub(r"\s*\[\d+\]", "", (comp.cell(d, a).text if comp.cell(d, a) else ""))
                                  for a in comp.aspects] for d in comp.doc_ids}, index=comp.aspects)
c1, c2, _ = st.columns([1, 1, 3])
c1.download_button("Download Comparison", comp.report_markdown, file_name="paper-comparison.md", mime="text/markdown")
c2.download_button("Download Table (CSV)", matrix.to_csv(), file_name="paper-comparison.csv", mime="text/csv")
