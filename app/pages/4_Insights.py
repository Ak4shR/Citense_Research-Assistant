"""Insights page (TF-IDF + NMF themes, K-means groups of similar papers, trends)."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from citense.analysis.insights import compute_insights
from ui import PALETTE, SEQUENTIAL, color_map, empty_state, get_app, page, plotly_ok, stretch, style_fig

page("Themes & Trends", "🧠", subtitle="See what your library covers: the main themes, which papers are alike, and which ideas are gaining or losing attention over time.", eyebrow="Explore")
app = get_app()

if not app.documents():
    empty_state("No papers yet", "Add papers on the Library page, or load the demo library from the Overview page.", icon="library_add")
    st.stop()

c1, c2 = st.columns([1, 3])
n_topics = c1.number_input("Number of Themes (0 = Automatic)", 0, 12, 0)
if c2.button("Refresh") or "insights" not in st.session_state or \
        st.session_state.get("insights_key") != (len(app.documents()), n_topics):
    with st.spinner("Analysing your library…"):
        st.session_state["insights"] = compute_insights(app, n_topics=int(n_topics))
        st.session_state["insights_key"] = (len(app.documents()), n_topics)
ins = st.session_state["insights"]

for w in ins.warnings:
    st.caption(f"ℹ️ {w}")
m1, m2, m3 = st.columns(3)
m1.metric("Papers Analysed", ins.n_papers)
m2.metric("Themes", len(ins.topics))
m3.metric("Groups of Similar Papers", ins.n_clusters)

tab_topics, tab_map, tab_trends = st.tabs(["Themes", "Similar Papers", "Trends"])

with tab_topics:
    if not ins.topics:
        st.info("Add a few more papers to see themes.")
    else:
        if plotly_ok():
            import plotly.express as px

            cols = st.columns(2)
            for i, t in enumerate(ins.topics):
                df = pd.DataFrame({"term": t.terms[:8][::-1], "weight": t.weights[:8][::-1]})
                fig = px.bar(df, x="weight", y="term", orientation="h", color_discrete_sequence=[PALETTE[i % 8]])
                fig.update_traces(hovertemplate="%{y}: %{x:.3f}<extra></extra>", marker_line_width=0)
                fig.update_layout(title=f"Theme {t.topic_id + 1}: {t.label}  ({t.n_papers} papers)",
                                  xaxis_title="how characteristic the word is", yaxis_title=None, showlegend=False)
                cols[i % 2].plotly_chart(style_fig(fig, 300), **stretch(st.plotly_chart))
        if not ins.doc_topics.empty:
            st.markdown("**Themes in each paper**")
            show = ins.doc_topics.drop(columns=["doc_id"]).copy()
            show["dominant_topic"] = show["dominant_topic"] + 1
            show = show.rename(columns=lambda c: c.replace("topic_", "Theme ").replace("dominant_topic", "Main Theme")
                               .replace("title", "Paper").replace("year", "Year"))
            st.dataframe(show, hide_index=True, **stretch(st.dataframe))

with tab_map:
    if ins.clusters.empty:
        st.info("Add a few more papers to group them by similarity.")
    elif plotly_ok():
        import plotly.express as px

        cmap = color_map(ins.clusters["cluster_label"])
        fig = px.scatter(ins.clusters, x="x", y="y", color="cluster_label", color_discrete_map=cmap,
                         hover_data={"title": True, "year": True, "topic": True, "x": False, "y": False,
                                     "cluster_label": False})
        fig.update_traces(marker=dict(size=14, line=dict(width=2, color="white")))
        fig.update_layout(title="Papers that cover similar content appear close together", legend_title=None)
        fig.update_xaxes(showticklabels=False, title=None)
        fig.update_yaxes(showticklabels=False, title=None, showgrid=False)
        st.plotly_chart(style_fig(fig, 460), **stretch(st.plotly_chart))
        st.dataframe(ins.clusters[["title", "year", "cluster_label", "topic"]].sort_values("cluster_label")
                     .rename(columns={"title": "Paper", "year": "Year", "cluster_label": "Group", "topic": "Main Theme"}),
                     hide_index=True, **stretch(st.dataframe))

with tab_trends:
    if ins.keyword_trends.empty and ins.topic_trends.empty:
        st.info("Trends appear once your library has papers from at least two different years.")
    elif plotly_ok():
        import plotly.express as px

        if ins.rising_terms:
            st.markdown("**Gaining attention:** " + ", ".join(ins.rising_terms[:8]))
        if ins.declining_terms:
            st.markdown("**Losing attention:** " + ", ".join(ins.declining_terms[:8]))
        if not ins.keyword_trends.empty:
            terms = sorted(ins.keyword_trends["term"].unique())
            default = [t for t in (ins.rising_terms[:3] + ins.declining_terms[:2]) if t in terms] or terms[:4]
            pick = st.multiselect("Words to Compare", terms, default=default)
            df = ins.keyword_trends[ins.keyword_trends["term"].isin(pick)]
            if not df.empty:
                fig = px.line(df, x="year", y="share", color="term", markers=True,
                              color_discrete_map=color_map(df["term"]))
                fig.update_traces(line=dict(width=2), marker=dict(size=8))
                fig.update_layout(title="Share of papers mentioning each term, by year", yaxis_tickformat=".0%",
                                  xaxis=dict(dtick=1), legend_title=None)
                st.plotly_chart(style_fig(fig), **stretch(st.plotly_chart))
        if not ins.topic_trends.empty:
            mat = ins.topic_trends.set_index("year")
            mat.columns = [f"Theme {i + 1}: {ins.topics[i].label}" if i < len(ins.topics) else c
                           for i, c in enumerate(mat.columns)]
            fig = px.imshow(mat.T, aspect="auto", color_continuous_scale=SEQUENTIAL, text_auto=".2f",
                            labels=dict(color="share", x="year", y=""))
            fig.update_layout(title="How much each theme appears, by year")
            st.plotly_chart(style_fig(fig, 120 + 40 * len(mat.columns)), **stretch(st.plotly_chart))
