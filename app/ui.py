"""Shared helpers for the Streamlit pages: app singleton, styling, rendering widgets."""
from __future__ import annotations

import html
import inspect
import re
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # lets `streamlit run app/Home.py` work without `pip install -e .`
    sys.path.insert(0, str(ROOT))

from citense.config import load_settings  # noqa: E402
from citense.schemas import GroundedAnswer  # noqa: E402

# Validated categorical palette (fixed order - colour follows the entity, never its rank).
PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
SEQUENTIAL = ["#eaf2fc", "#b7d3f5", "#7fb0ec", "#4a8fe3", "#257de0", "#1a5fae", "#10407a"]

STATUS_STYLE = {
    "ok": ("✅", "Grounded", "#0f7b3f"),
    "low_confidence": ("⚠️", "Low confidence", "#9a6700"),
    "insufficient_evidence": ("🔎", "Insufficient evidence", "#57606a"),
    "error": ("⛔", "Error", "#b42318"),
}

CSS = """
<style>
.block-container {padding-top: 2rem; max-width: 1200px;}
.cite {display:inline-block; background:#e8f0fe; color:#1a4fa0; border-radius:6px; padding:0 6px;
       font-size:0.78em; font-weight:600; margin:0 1px; vertical-align: 1px;}
.badge {display:inline-block; border-radius:999px; padding:2px 10px; font-size:0.8em; font-weight:600;
        border:1px solid currentColor;}
.src-card {border:1px solid rgba(128,128,128,.25); border-radius:10px; padding:10px 14px; margin-bottom:8px;}
.src-meta {color:#6b7280; font-size:0.85em;}
.unsupported {background: rgba(236,70,71,.12); border-radius:4px;}
.muted {color:#6b7280; font-size:0.9em;}
</style>
"""


def page(title: str, icon: str = "📚") -> None:
    st.set_page_config(page_title=f"{title} · Citense", page_icon=icon, layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)


@st.cache_resource(show_spinner="Loading Citense models and index…")
def get_app():
    from citense.service import Citense

    return Citense(load_settings())


def stretch(func) -> dict:
    """Full-width kwargs compatible with both old (use_container_width) and new (width='stretch') Streamlit."""
    try:
        param = inspect.signature(func).parameters.get("width")
        if param is not None and isinstance(param.default, str):
            return {"width": "stretch"}
    except (TypeError, ValueError):
        pass
    return {"use_container_width": True}


def plotly_ok() -> bool:
    try:
        import plotly  # noqa: F401
        return True
    except ImportError:
        st.info("Install Plotly for charts: `pip install plotly`")
        return False


def style_fig(fig, height: int = 380):
    """Recessive grid/axes, thin marks, fixed colour order, hover on."""
    fig.update_layout(
        height=height, margin=dict(l=10, r=10, t=40, b=10), colorway=PALETTE,
        font=dict(size=13), legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
        hoverlabel=dict(font_size=12), plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
    )
    fig.update_xaxes(showgrid=False, linecolor="rgba(128,128,128,.4)")
    fig.update_yaxes(gridcolor="rgba(128,128,128,.15)", zeroline=False)
    return fig


def color_map(values) -> dict:
    """Stable entity->colour mapping (sorted names, fixed order; >8 entities fold to grey)."""
    names = sorted({str(v) for v in values})
    return {n: (PALETTE[i] if i < len(PALETTE) else "#9ca3af") for i, n in enumerate(names)}


def status_badge(status: str) -> str:
    icon, label, color = STATUS_STYLE.get(status, ("•", status, "#57606a"))
    return f'<span class="badge" style="color:{color}">{icon} {label}</span>'


def render_answer_text(ans: GroundedAnswer) -> str:
    """Escape the answer, turn [n] markers into chips and shade unsupported sentences."""
    text = html.escape(ans.answer)
    for s in ans.sentences:
        if s.markers and not s.supported:
            frag = html.escape(s.sentence)
            if frag and frag in text:
                text = text.replace(frag, f'<span class="unsupported" title="Weakly supported by its cited source">'
                                          f'{frag}</span>', 1)
    text = re.sub(r"\[(\d+)\]", r'<span class="cite">\1</span>', text)
    return text.replace("\n", "<br>")


def render_answer(ans: GroundedAnswer, key: str, show_feedback: bool = True, qa_id: int | None = None) -> None:
    st.markdown(render_answer_text(ans), unsafe_allow_html=True)
    c1, c2, c3, c4 = st.columns([1.4, 1, 1, 1.2])
    c1.markdown(status_badge(ans.status), unsafe_allow_html=True)
    c2.metric("Faithfulness", f"{ans.faithfulness:.0%}", help="Share of answer sentences supported by their cited source.")
    c3.metric("Cited sentences", f"{ans.citation_coverage:.0%}")
    total_ms = sum(ans.latency_ms.values())
    c4.metric("Latency", f"{total_ms / 1000:.1f}s" if total_ms else "—", help=str(ans.latency_ms))
    for w in ans.warnings:
        st.caption(f"⚠️ {w}")
    if ans.removed_sentences and ans.raw_answer:
        with st.expander(f"🛡️ Fact-checker removed {ans.removed_sentences} unverified sentence(s) – view original draft"):
            st.text(ans.raw_answer)

    if ans.citations:
        with st.expander(f"📎 Sources ({len(ans.citations)})", expanded=False):
            for c in ans.citations:
                loc = f"p.{c.page}" + (f" · {html.escape(c.section)}" if c.section else "")
                st.markdown(
                    f'<div class="src-card"><span class="cite">{c.marker}</span> <b>{html.escape(c.title)}</b>'
                    f' <span class="src-meta">({c.year or "n.d."}) · {loc}</span><br>'
                    f'<span class="muted">{html.escape(c.snippet)}</span></div>', unsafe_allow_html=True)
    if ans.contexts:
        with st.expander("🔍 Retrieval details", expanded=False):
            import pandas as pd

            rows = [{"#": i, "title": r.title[:60], "page": r.chunk.page, "section": r.chunk.section,
                     "final score": round(r.score, 4), "BM25 rank": r.bm25_rank, "dense rank": r.dense_rank,
                     "rerank": None if r.rerank_score is None else round(r.rerank_score, 3)}
                    for i, r in enumerate(ans.contexts, start=1)]
            if len(ans.search_queries) > 1:
                st.markdown("**Search queries used** (original + LLM rewrites): " +
                            " · ".join(f"`{q}`" for q in ans.search_queries))
            st.dataframe(pd.DataFrame(rows), hide_index=True, **stretch(st.dataframe))
            if ans.sentences:
                st.markdown("**Claim verification** (citation, numbers, quotes, NLI entailment)")
                st.dataframe(pd.DataFrame([{
                    "claim": s.sentence[:140], "cites": ", ".join(map(str, s.markers)), "verified": s.supported,
                    "lexical support": s.support, "entailment": s.entailment, "contradiction": s.contradiction,
                    "reason": s.reason or "✓", "evidence": s.evidence[:200]} for s in ans.sentences]),
                    hide_index=True, **stretch(st.dataframe))
    if show_feedback and qa_id is not None and hasattr(st, "feedback"):
        rating = st.feedback("thumbs", key=f"fb_{key}")
        if rating is not None:
            get_app().db.rate_answer(qa_id, int(rating))


def health_table(app) -> None:
    for name, (ok, msg) in app.health().items():
        st.markdown(f"{'🟢' if ok else '🟡'} **{name}** — {html.escape(msg)}")
