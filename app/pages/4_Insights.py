"""Insights: TF-IDF topic modelling, K-means paper clustering, paper map and trends."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from citense.analysis.insights import compute_insights
from ui import PALETTE, SEQUENTIAL, color_map, get_app, page, plotly_ok, stretch, style_fig

page("Insights", "🧠")
app = get_app()
st.title("🧠 Library insights")
st.caption("Topics are found with TF-IDF + NMF over every chunk, papers are grouped with K-means on their embeddings "
           "(k chosen by silhouette score), and trends show how often terms and topics appear per year.")

if not app.documents():
    st.warning("Add papers first (Library page).")
    st.stop()

c1, c2 = st.columns([1, 3])
n_topics = c1.number_input("Topics (0 = automatic)", 0, 12, 0)
if c2.button("🔄 Recompute") or "insights" not in st.session_state or \
        st.session_state.get("insights_key") != (len(app.documents()), n_topics):
    with st.spinner("Modelling topics and clustering papers…"):
        st.session_state["insights"] = compute_insights(app, n_topics=int(n_topics))
        st.session_state["insights_key"] = (len(app.documents()), n_topics)
ins = st.session_state["insights"]

for w in ins.warnings:
    st.caption(f"ℹ️ {w}")
m1, m2, m3, m4 = st.columns(4)
m1.metric("Papers", ins.n_papers)
m2.metric("Topics", len(ins.topics))
m3.metric("Clusters", ins.n_clusters)
m4.metric("Silhouette", "—" if pd.isna(ins.silhouette) else f"{ins.silhouette:.2f}",
          help="Cluster separation from -1 to 1; higher means more distinct groups.")

tab_topics, tab_map, tab_trends = st.tabs(["🏷️ Topics", "🗺️ Paper map", "📈 Trends"])

with tab_topics:
    if not ins.topics:
        st.info("Not enough text to model topics yet.")
    else:
        if plotly_ok():
            import plotly.express as px

            cols = st.columns(2)
            for i, t in enumerate(ins.topics):
                df = pd.DataFrame({"term": t.terms[:8][::-1], "weight": t.weights[:8][::-1]})
                fig = px.bar(df, x="weight", y="term", orientation="h", color_discrete_sequence=[PALETTE[i % 8]])
                fig.update_traces(hovertemplate="%{y}: %{x:.3f}<extra></extra>", marker_line_width=0)
                fig.update_layout(title=f"Topic {t.topic_id + 1}: {t.label}  ({t.n_papers} papers)",
                                  xaxis_title="term weight", yaxis_title=None, showlegend=False)
                cols[i % 2].plotly_chart(style_fig(fig, 300), **stretch(st.plotly_chart))
        if not ins.doc_topics.empty:
            st.markdown("**Topic mix per paper**")
            show = ins.doc_topics.drop(columns=["doc_id"]).copy()
            show["dominant_topic"] = show["dominant_topic"] + 1
            st.dataframe(show, hide_index=True, **stretch(st.dataframe))

with tab_map:
    if ins.clusters.empty:
        st.info("Embeddings are needed to cluster papers.")
    elif plotly_ok():
        import plotly.express as px

        cmap = color_map(ins.clusters["cluster_label"])
        fig = px.scatter(ins.clusters, x="x", y="y", color="cluster_label", color_discrete_map=cmap,
                         hover_data={"title": True, "year": True, "topic": True, "x": False, "y": False,
                                     "cluster_label": False})
        fig.update_traces(marker=dict(size=14, line=dict(width=2, color="white")))
        fig.update_layout(title="Papers placed by content similarity (PCA of embeddings)", xaxis_title="component 1",
                          yaxis_title="component 2", legend_title=None)
        st.plotly_chart(style_fig(fig, 460), **stretch(st.plotly_chart))
        st.dataframe(ins.clusters[["title", "year", "cluster_label", "topic"]].sort_values("cluster_label"),
                     hide_index=True, **stretch(st.dataframe))

with tab_trends:
    if ins.keyword_trends.empty and ins.topic_trends.empty:
        st.info("Trends need papers from at least two different years.")
    elif plotly_ok():
        import plotly.express as px

        if ins.rising_terms:
            st.markdown("**Rising terms:** " + ", ".join(ins.rising_terms[:8]))
        if ins.declining_terms:
            st.markdown("**Declining terms:** " + ", ".join(ins.declining_terms[:8]))
        if not ins.keyword_trends.empty:
            terms = sorted(ins.keyword_trends["term"].unique())
            default = [t for t in (ins.rising_terms[:3] + ins.declining_terms[:2]) if t in terms] or terms[:4]
            pick = st.multiselect("Terms", terms, default=default)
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
            mat.columns = [f"Topic {i + 1}: {ins.topics[i].label}" if i < len(ins.topics) else c
                           for i, c in enumerate(mat.columns)]
            fig = px.imshow(mat.T, aspect="auto", color_continuous_scale=SEQUENTIAL, text_auto=".2f",
                            labels=dict(color="avg weight", x="year", y=""))
            fig.update_layout(title="Average topic weight per year")
            st.plotly_chart(style_fig(fig, 120 + 40 * len(mat.columns)), **stretch(st.plotly_chart))
