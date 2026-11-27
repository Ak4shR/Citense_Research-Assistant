"""Compare: structured data extraction + cross-study dashboards + statistics."""
from __future__ import annotations

import numpy as np
import streamlit as st

from citense.analysis.compare import best_per_dataset, coverage_matrix, filter_results, leaderboard, trend_frame
from citense.analysis.stats import compare_groups, describe_by, paired_comparison, trend_test
from ui import PALETTE, SEQUENTIAL, empty_state, get_app, page, plotly_ok, stretch, style_fig

page("Compare studies", "📊", subtitle="Pull the methods, datasets and results out of every paper into one table, then compare them with charts and simple statistics.", eyebrow="Explore")
app = get_app()

docs = app.documents()
if not docs:
    empty_state("No papers yet", "Add papers on the Library page, or load the demo library from the Overview page.", icon="library_add")
    st.stop()

# ------------------------------------------------------------------ extraction controls
n_ext = len(app.db.list_extractions())
with st.container(border=True):
    st.markdown(f"**Study details** · {n_ext} of {len(docs)} papers processed. Citense reads each paper and "
                "records its objective, methods, datasets, sample size, findings and reported results. Every "
                "number is checked against a sentence in the paper.")
    c1, c2, c3 = st.columns([1.2, 1.2, 1])
    use_llm = c3.toggle("Use AI", value=not app.llm.is_extractive,
                        help="Off = faster, simpler pattern-based reading (no AI needed).")
    run_missing = c1.button("Process new papers", type="primary", disabled=n_ext == len(docs))
    run_all = c2.button("Process all again")
    if run_missing or run_all:
        bar = st.progress(0.0)
        try:
            app.extract_all(only_missing=not run_all, use_llm=use_llm,
                            progress=lambda f, t: bar.progress(min(f, 1.0), text=f"Reading: {t[:60]}"))
        finally:
            bar.empty()
        st.rerun()

studies = app.studies_df()
results = app.results_df()
if studies.empty:
    st.info("No study details yet. Click **Process new papers** to get started.")
    st.stop()

tab_studies, tab_results, tab_charts, tab_stats = st.tabs(["Studies", "Results", "Charts", "Statistics"])

# ------------------------------------------------------------------ studies
with tab_studies:
    st.dataframe(studies.drop(columns=["doc_id"]), hide_index=True, **stretch(st.dataframe))
    pick = st.selectbox("Inspect a study", studies["doc_id"], format_func=lambda d: studies.set_index("doc_id").loc[d, "title"])
    ex = app.db.get_extraction(pick)
    if ex:
        c1, c2 = st.columns(2)
        with c1:
            st.markdown(f"**Objective:** {ex.objective or '—'}")
            st.markdown(f"**Methods:** {', '.join(ex.methods) or '—'}")
            st.markdown(f"**Datasets:** {', '.join(ex.datasets) or '—'}")
            st.markdown(f"**Sample size:** {ex.sample_size or '—'}")
        with c2:
            st.markdown("**Key findings**")
            for f in ex.key_findings or ["—"]:
                st.markdown(f"- {f}")
            st.markdown("**Limitations**")
            for f in ex.limitations or ["—"]:
                st.markdown(f"- {f}")
        for w in ex.warnings:
            st.caption(f"⚠️ {w}")
    st.download_button("Studies CSV", studies.to_csv(index=False), "citense_studies.csv")

if results.empty:
    with tab_results:
        st.info("No quantitative results were extracted.")
    st.stop()

metrics = results["metric"].value_counts().index.tolist()

# ------------------------------------------------------------------ results table
with tab_results:
    c1, c2, c3, c4 = st.columns([1, 2, 2, 1])
    metric = c1.selectbox("Metric", ["(all)"] + metrics)
    ds_sel = c2.multiselect("Datasets", sorted(results["dataset"].unique()))
    m_sel = c3.multiselect("Methods", sorted(results["method"].unique()))
    verified = c4.toggle("Verified only", value=False, help="Only numbers whose evidence sentence was found in the paper.")
    view = filter_results(results, None if metric == "(all)" else metric, ds_sel or None, m_sel or None, verified)
    st.dataframe(view.drop(columns=["doc_id"]), hide_index=True, **stretch(st.dataframe),
                 column_config={"verified": st.column_config.CheckboxColumn("verified")})
    st.caption(f"{len(view)} results · {view['verified'].mean():.0%} verified against source text" if len(view) else "")
    st.download_button("Results CSV", view.to_csv(index=False), "citense_results.csv")

# ------------------------------------------------------------------ dashboards
with tab_charts:
    if plotly_ok():
        import plotly.express as px
        import plotly.graph_objects as go

        c1, c2 = st.columns([1, 3])
        metric_c = c1.selectbox("Metric", metrics, key="chart_metric")
        sub = results[results["metric"] == metric_c]
        datasets = sorted(sub["dataset"].unique())

        st.markdown(f"#### Leaderboard – best reported **{metric_c}** per method × dataset")
        lb = leaderboard(results, metric_c)
        if not lb.empty:
            mat = lb.drop(columns=["mean"])
            fig = px.imshow(mat, text_auto=".1f", aspect="auto", color_continuous_scale=SEQUENTIAL,
                            labels=dict(color=metric_c, x="dataset", y="method"))
            fig.update_traces(hovertemplate="%{y} on %{x}: %{z:.2f}<extra></extra>")
            st.plotly_chart(style_fig(fig, 80 + 38 * len(mat)), **stretch(st.plotly_chart))

        left, right = st.columns(2)
        with left:
            ds_pick = st.selectbox("Dataset", datasets, key="bar_ds")
            bar_df = (sub[sub["dataset"] == ds_pick].groupby("method", as_index=False)["value"].max()
                      .sort_values("value"))
            fig = px.bar(bar_df, x="value", y="method", orientation="h", text="value",
                         color_discrete_sequence=[PALETTE[0]])
            fig.update_traces(texttemplate="%{text:.1f}", textposition="outside", marker_line_width=0,
                              hovertemplate="%{y}: %{x:.2f}<extra></extra>")
            fig.update_layout(title=f"{metric_c} on {ds_pick}", xaxis_title=metric_c, yaxis_title=None)
            st.plotly_chart(style_fig(fig, 120 + 34 * len(bar_df)), **stretch(st.plotly_chart))
        with right:
            st.markdown("&nbsp;")
            bpd = best_per_dataset(results, metric_c)
            st.markdown("**State of the art per dataset**")
            st.dataframe(bpd, hide_index=True, **stretch(st.dataframe))

        st.markdown(f"#### Trend over publication years – {metric_c}")
        trend_ds = st.selectbox("Dataset for trend", ["(all datasets)"] + datasets, key="trend_ds")
        tsub = sub[sub["year"].notna()].copy()
        if trend_ds != "(all datasets)":
            tsub = tsub[tsub["dataset"] == trend_ds]
        if len(tsub) >= 2:
            # scatter forms validate only 3 categorical slots: fold the rest into "Other"
            top3 = tsub["dataset"].value_counts().index[:3].tolist()
            tsub["series"] = np.where(tsub["dataset"].isin(top3), tsub["dataset"], "Other")
            cmap = {d: PALETTE[i] for i, d in enumerate(top3)} | {"Other": "#9ca3af"}
            fig = px.scatter(tsub, x="year", y="value", color="series", color_discrete_map=cmap,
                             hover_data={"method": True, "title": True, "dataset": True, "series": False})
            fig.update_traces(marker=dict(size=10, line=dict(width=2, color="white")))
            tr = trend_test(results, metric_c, None if trend_ds == "(all datasets)" else trend_ds)
            if tr:
                xs = np.array([tsub["year"].min(), tsub["year"].max()], dtype=float)
                fig.add_trace(go.Scatter(x=xs, y=tr.intercept + tr.slope_per_year * xs, mode="lines", name="OLS trend",
                                         line=dict(width=2, dash="dash", color="#6b7280")))
            fig.update_layout(xaxis=dict(dtick=1), yaxis_title=metric_c, legend_title=None)
            st.plotly_chart(style_fig(fig), **stretch(st.plotly_chart))
            tf = trend_frame(results, metric_c, None if trend_ds == "(all datasets)" else trend_ds)
            if tr:
                st.caption(tr.interpretation)
            with st.expander("Per-year table"):
                st.dataframe(tf, hide_index=True, **stretch(st.dataframe))
        else:
            st.caption("Not enough dated results for a trend.")

        st.markdown("#### Evidence coverage – results per paper × dataset")
        cov = coverage_matrix(results)
        if not cov.empty:
            fig = px.imshow(cov, text_auto=True, aspect="auto", color_continuous_scale=SEQUENTIAL)
            fig.update_traces(hovertemplate="%{y}<br>%{x}: %{z} results<extra></extra>")
            st.plotly_chart(style_fig(fig, 80 + 34 * len(cov)), **stretch(st.plotly_chart))

# ------------------------------------------------------------------ statistics
with tab_stats:
    st.caption("These numbers come from different papers with different setups, so treat them as a summary of "
               "what has been reported, not as a controlled experiment. Comparisons within the same paper are fairest.")
    metric_s = st.selectbox("Metric", metrics, key="stat_metric")
    st.markdown("**Summary by method** (average with 95% confidence range)")
    st.dataframe(describe_by(results, "method", metric_s), hide_index=True, **stretch(st.dataframe))
    methods = sorted(results.loc[results["metric"] == metric_s, "method"].unique())
    if len(methods) >= 2:
        c1, c2 = st.columns(2)
        a = c1.selectbox("Method A", methods, index=0)
        b = c2.selectbox("Method B", methods, index=1)
        if a != b:
            gc = compare_groups(results, metric_s, a, b)
            st.markdown(f"**Across all papers:** {gc.interpretation}")
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Average difference", f"{gc.mean_diff:+.2f}")
            m2.metric("95% confidence range", f"[{gc.ci_low:.2f}, {gc.ci_high:.2f}]" if not np.isnan(gc.ci_low) else "—")
            m3.metric("p-value", f"{gc.welch_p:.3g}" if not np.isnan(gc.welch_p) else "—",
                      help="Below 0.05 usually means the difference is unlikely to be chance.")
            m4.metric("Effect size", f"{gc.cohens_d:.2f}" if not np.isnan(gc.cohens_d) else "—",
                      help="Cohen's d: about 0.2 small, 0.5 medium, 0.8 large.")
            with st.expander("Full statistics"):
                st.json(gc.to_dict())
            pc = paired_comparison(results, metric_s, a, b)
            st.markdown(f"**Within the same paper and dataset:** "
                        f"{pc.n_pairs} pair(s) · {a} wins {pc.wins_a}, {b} wins {pc.wins_b}, ties {pc.ties}"
                        + (f" · mean diff {pc.mean_diff:+.2f}" if pc.n_pairs else ""))
            if pc.n_pairs:
                st.dataframe(pc.pairs, hide_index=True, **stretch(st.dataframe))
    else:
        st.caption("At least two methods with this measure are needed for a comparison.")
