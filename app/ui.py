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
    "ok": ("verified", "Grounded", "#047857", "#ecfdf5"),
    "low_confidence": ("warning", "Low confidence", "#b45309", "#fffbeb"),
    "insufficient_evidence": ("search_off", "Insufficient evidence", "#475569", "#f1f5f9"),
    "error": ("error", "Error", "#b91c1c", "#fef2f2"),
}

# Navigation: (script path relative to Home.py, label, material icon). Grouped like a product sidebar.
NAV = [
    ("Workspace", [("Home.py", "Overview", ":material/space_dashboard:"),
                   ("pages/1_Library.py", "Library", ":material/library_books:")]),
    ("Research", [("pages/2_Ask.py", "Ask", ":material/forum:"),
                  ("pages/3_Review.py", "Literature review", ":material/auto_stories:")]),
    ("Analyse", [("pages/4_Insights.py", "Insights", ":material/insights:"),
                 ("pages/5_Compare.py", "Compare studies", ":material/compare_arrows:"),
                 ("pages/6_Evaluate.py", "Evaluate", ":material/science:")]),
    ("System", [("pages/7_Settings.py", "Settings", ":material/tune:")]),
]

LOGO_SVG = (
    '<svg width="30" height="30" viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg">'
    '<rect width="32" height="32" rx="9" fill="url(#czg)"/>'
    '<path d="M9 10.5h9.5M9 15h14M9 19.5h8" stroke="#fff" stroke-width="2.2" stroke-linecap="round"/>'
    '<circle cx="22.5" cy="20.5" r="3.2" stroke="#fff" stroke-width="2"/>'
    '<defs><linearGradient id="czg" x1="0" y1="0" x2="32" y2="32"><stop stop-color="#6366f1"/>'
    '<stop offset="1" stop-color="#8b5cf6"/></linearGradient></defs></svg>'
)

# Inline SVG icons (Lucide, ISC licence) - no icon font needed, so they render even offline.
_ICON_PATHS = {
    "forum": '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    "auto_stories": '<path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/>',
    "insights": '<polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/>',
    "compare_arrows": '<path d="M8 3 4 7l4 4"/><path d="M4 7h16"/><path d="m16 21 4-4-4-4"/><path d="M20 17H4"/>',
    "science": '<path d="M4.5 3h15"/><path d="M6 3v16a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V3"/><path d="M6 14h12"/>',
    "lock": '<rect width="18" height="11" x="3" y="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    "library_add": '<path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/><path d="M12 7v6"/><path d="M9 10h6"/>',
    "inbox": '<polyline points="22 12 16 12 14 15 10 15 8 12 2 12"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/>',
    "verified": '<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>',
    "warning": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
    "search_off": '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/><path d="m13.5 8.5-5 5"/><path d="m8.5 8.5 5 5"/>',
    "error": '<circle cx="12" cy="12" r="10"/><path d="m15 9-6 6"/><path d="m9 9 6 6"/>',
    "info": '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
}


def svg_icon(name: str, size: int = 20) -> str:
    path = _ICON_PATHS.get(name, _ICON_PATHS["info"])
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{path}</svg>')


CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Source+Serif+4:opsz,wght@8..60,400;8..60,600&display=swap');
:root {
  --cz-ink:#0f172a; --cz-muted:#64748b; --cz-faint:#94a3b8; --cz-border:#e6e8ef; --cz-bg:#f6f7fb;
  --cz-surface:#ffffff; --cz-accent:#4f46e5; --cz-accent-soft:#eef2ff;
  --cz-radius:14px; --cz-shadow:0 1px 2px rgba(15,23,42,.04), 0 4px 16px rgba(15,23,42,.05);
}
html, body, .stApp, button, input, textarea, select { font-family:'Inter', system-ui, -apple-system, sans-serif; }
.stApp { background: var(--cz-bg); }
#MainMenu, footer, [data-testid="stToolbar"], [data-testid="stDecoration"], [data-testid="stStatusWidget"] { visibility:hidden; height:0; }
[data-testid="stHeader"] { background: transparent; }
.block-container { padding-top: 2.2rem; padding-bottom: 4rem; max-width: 1240px; }
h1, h2, h3, h4 { color: var(--cz-ink); letter-spacing: -0.015em; }
h3 { font-size: 1.12rem !important; font-weight: 650 !important; }

/* ---------- sidebar ---------- */
[data-testid="stSidebar"] { background: linear-gradient(180deg,#0f172a 0%,#131c33 100%); border-right: 1px solid #1e293b; }
[data-testid="stSidebar"] * { color: #cbd5e1; }
[data-testid="stSidebarNav"] { display:none; }
.cz-brand { display:flex; align-items:center; gap:10px; padding: 4px 6px 14px; }
.cz-brand b { color:#fff !important; font-size:1.18rem; letter-spacing:-.02em; }
.cz-brand span { display:block; font-size:.72rem; color:#94a3b8 !important; margin-top:-2px; }
.cz-navlabel { font-size:.68rem; text-transform:uppercase; letter-spacing:.09em; color:#64748b !important;
  font-weight:600; margin: 14px 8px 4px; }
[data-testid="stSidebar"] [data-testid="stPageLink-NavLink"] { border-radius:9px; padding: 5px 10px; margin: 1px 0; transition: background .15s; }
[data-testid="stSidebar"] [data-testid="stPageLink-NavLink"]:hover { background: rgba(148,163,184,.12); }
[data-testid="stSidebar"] [data-testid="stPageLink-NavLink"] p { color:#e2e8f0 !important; font-weight:500; font-size:.92rem; }
[data-testid="stSidebar"] [data-testid="stPageLink-NavLink"] [data-testid="stIconMaterial"] { color:#a5b4fc !important; }
[data-testid="stSidebar"] [data-testid="stPageLink-NavLink"][aria-current="page"],
[data-testid="stSidebar"] [data-testid="stPageLink"] a[aria-current="page"] { background: rgba(99,102,241,.25) !important; }
.cz-sidecard { margin-top: 22px; padding: 12px 14px; border-radius: 12px;
  background: rgba(148,163,184,.08); border: 1px solid rgba(148,163,184,.14); font-size:.8rem; line-height:1.55; }
.cz-sidecard b { color:#f1f5f9 !important; font-weight:600; }
.cz-dot { display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:6px; vertical-align:1px; }
[data-testid="stSidebar"] hr { border-color:#1e293b; }

/* ---------- page header ---------- */
.cz-header { margin: 0 0 22px; }
.cz-eyebrow { font-size:.74rem; font-weight:600; text-transform:uppercase; letter-spacing:.1em; color: var(--cz-accent); margin-bottom:6px; }
.cz-title { font-size: 1.9rem !important; font-weight: 700 !important; color: var(--cz-ink); letter-spacing:-.025em; line-height:1.15 !important; margin:0 !important; padding:0 !important; }
.cz-subtitle { color: var(--cz-muted); font-size: .98rem; margin-top: 8px; max-width: 780px; line-height:1.55; }

/* ---------- cards / tiles ---------- */
.cz-card { background: var(--cz-surface); border:1px solid var(--cz-border); border-radius: var(--cz-radius);
  padding: 18px 20px; box-shadow: var(--cz-shadow); min-height: 112px; margin-bottom: 12px; }
.cz-card h4 { margin:0 0 4px; font-size:.98rem; font-weight:650; padding:0; }
.cz-card p { margin:0; color: var(--cz-muted); font-size:.88rem; line-height:1.55; }
.cz-kpis { display:grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 14px; margin: 4px 0 22px; }
.cz-kpi { background: var(--cz-surface); border:1px solid var(--cz-border); border-radius: var(--cz-radius);
  padding: 16px 18px; box-shadow: var(--cz-shadow); }
.cz-kpi .lbl { font-size:.8rem; color: var(--cz-muted); font-weight:500; }
.cz-kpi .val { font-size:1.75rem; font-weight:700; color: var(--cz-ink); letter-spacing:-.02em; margin-top:4px; }
.cz-kpi .sub { font-size:.76rem; color: var(--cz-faint); margin-top:2px; }
.cz-hero { border-radius: 18px; padding: 28px 30px; margin-bottom: 22px; color:#fff;
  background: radial-gradient(900px 260px at 90% -30%, rgba(255,255,255,.20), transparent),
              linear-gradient(120deg,#4338ca 0%,#6d28d9 55%,#7c3aed 100%); box-shadow: 0 12px 30px rgba(79,70,229,.25); }
.cz-hero .cz-eyebrow { color: rgba(255,255,255,.75); }
.cz-hero h2 { color:#fff !important; margin:0; padding:0; font-size:1.7rem; font-weight:700; letter-spacing:-.025em; }
.cz-hero p { color: rgba(255,255,255,.86); margin:10px 0 0; max-width: 720px; line-height:1.6; }
.cz-chips { display:flex; flex-wrap:wrap; gap:8px; margin-top:18px; }
.cz-chip { font-size:.75rem; font-weight:500; padding:4px 11px; border-radius:999px; background: rgba(255,255,255,.14);
  border:1px solid rgba(255,255,255,.24); color:#fff; }
.cz-feature { display:flex; gap:12px; align-items:flex-start; }
.cz-ico { flex:0 0 38px; height:38px; border-radius:11px; display:flex; align-items:center; justify-content:center;
  background: var(--cz-accent-soft); color: var(--cz-accent); }
.cz-status { display:grid; grid-template-columns: repeat(auto-fit, minmax(230px,1fr)); gap:10px; }
.cz-stat { display:flex; gap:10px; align-items:flex-start; padding:10px 12px; border:1px solid var(--cz-border);
  border-radius:12px; background: var(--cz-surface); }
.cz-stat .n { font-size:.82rem; font-weight:600; color: var(--cz-ink); }
.cz-stat .m { font-size:.76rem; color: var(--cz-muted); line-height:1.4; word-break: break-word; }
.cz-led { flex:0 0 9px; height:9px; border-radius:50%; margin-top:5px; }
.cz-empty { text-align:center; padding: 46px 20px; border:1.5px dashed #d5d9e4; border-radius: 16px; background:#fbfbfe; margin: 8px 0 16px; }
.cz-empty .ico { color: var(--cz-accent); display:flex; justify-content:center; }
.cz-empty h4 { margin:8px 0 4px; padding:0; } .cz-empty p { color: var(--cz-muted); margin:0; }
.cz-list { background: var(--cz-surface); border:1px solid var(--cz-border); border-radius: var(--cz-radius); padding: 4px 18px; box-shadow: var(--cz-shadow); }
.cz-list-item { display:flex; justify-content:space-between; align-items:center; gap:12px; padding:12px 0; border-bottom:1px solid var(--cz-border); }
.cz-list-item:last-child { border-bottom:none; }
.cz-list-item .t { font-weight:550; color: var(--cz-ink); font-size:.92rem; }
.cz-list-item .s { color: var(--cz-muted); font-size:.8rem; margin-top:2px; }

/* ---------- answer ---------- */
.cz-answer { font-family:'Source Serif 4', Georgia, serif; font-size:1.06rem; line-height:1.72; color:#1e293b; }
.cite { display:inline-block; background: var(--cz-accent-soft); color:#4338ca; border-radius:6px; padding:0 6px;
  font-family:'Inter',sans-serif; font-size:0.72em; font-weight:650; margin:0 1px; vertical-align: 2px; }
.badge { display:inline-flex; align-items:center; gap:5px; border-radius:999px; padding:3px 10px 3px 8px; font-size:0.78em; font-weight:600; }
.badge svg { flex: 0 0 auto; }
.cz-meta { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin: 14px 0 6px; }
.cz-pill { font-size:.76rem; color: var(--cz-muted); background:#f1f5f9; border-radius:999px; padding:3px 10px; font-weight:500; }
.cz-pill b { color: var(--cz-ink); font-weight:650; }
.src-card { border:1px solid var(--cz-border); border-radius:12px; padding:10px 14px; margin-bottom:8px; background:#fcfcfe; }
.src-meta { color: var(--cz-muted); font-size:0.82em; }
.unsupported { background: rgba(239,68,68,.12); border-radius:4px; }
.muted { color: var(--cz-muted); font-size:0.9em; }

/* ---------- Streamlit widgets ---------- */
div.stButton > button, div.stDownloadButton > button, div.stFormSubmitButton > button {
  border-radius: 10px; font-weight: 550; border:1px solid var(--cz-border); box-shadow: 0 1px 2px rgba(15,23,42,.04); }
div.stButton > button[kind="primary"], div.stFormSubmitButton > button[kind="primary"],
button[data-testid="stBaseButton-primary"], button[data-testid="stBaseButton-primaryFormSubmit"] {
  background: linear-gradient(135deg,#4f46e5,#7c3aed) !important; border: none !important; color:#fff !important; }
[data-testid="stMetric"] { background: var(--cz-surface); border:1px solid var(--cz-border); border-radius: 12px; padding: 12px 14px; }
[data-testid="stMetricLabel"] p { color: var(--cz-muted); font-size:.8rem; }
[data-testid="stExpander"] details { border:1px solid var(--cz-border) !important; border-radius: 12px !important; background: var(--cz-surface); }
[data-testid="stExpander"] summary p { font-weight:550; }
.stTabs [data-baseweb="tab-list"] { gap: 4px; border-bottom: 1px solid var(--cz-border); }
.stTabs [data-baseweb="tab"] { padding: 8px 14px; font-weight:550; }
.stTabs [aria-selected="true"] p { color: var(--cz-accent) !important; }
[data-testid="stDataFrame"] { border:1px solid var(--cz-border); border-radius: 12px; overflow:hidden; }
[data-testid="stChatMessage"] { background: var(--cz-surface); border:1px solid var(--cz-border); border-radius: 16px;
  padding: 14px 18px; box-shadow: var(--cz-shadow); margin-bottom: 10px; }
[data-testid="stFileUploaderDropzone"] { border-radius: 14px; background:#fbfbfe; }
[data-testid="stAlert"] { border-radius: 12px; }
</style>
"""


def _md(html_str: str) -> None:
    st.markdown(html_str, unsafe_allow_html=True)


def sidebar(app=None) -> None:
    """Brand, grouped navigation and a compact status card (replaces Streamlit's default page list)."""
    with st.sidebar:
        _md(f'<div class="cz-brand">{LOGO_SVG}<div><b>Citense</b><span>Research copilot</span></div></div>')
        link = getattr(st, "page_link", None)
        for group, items in NAV:
            _md(f'<div class="cz-navlabel">{group}</div>')
            for path, label, icon in items:
                if link is None:
                    continue
                try:
                    link(path, label=label, icon=icon)
                except Exception:  # path not resolvable when a page is run on its own
                    pass
        if app is not None:
            try:
                ok = app.llm.is_extractive or llm_health(app)[0]
                stats = app.db.stats()
                color = "#22c55e" if ok else "#f59e0b"
                model = "Extractive mode" if app.llm.is_extractive else app.settings.llm_model.split("/")[-1]
                state = "Connected" if ok else "Not connected - see Settings"
                _md(f'<div class="cz-sidecard"><span class="cz-dot" style="background:{color}"></span>'
                    f'<b>{html.escape(model)}</b><br>{state}<br>{stats["documents"]} papers · '
                    f'{stats["chunks"]} chunks indexed</div>')
            except Exception:
                pass


def llm_health(app, ttl: float = 60.0) -> tuple[bool, str]:
    """LLM health check cached per session for ``ttl`` seconds (avoids a network call on every rerun)."""
    import time

    key = (app.llm.name, bool(app.settings.llm_api_key), app.settings.llm_base_url)
    cached = st.session_state.get("_llm_health")
    if cached and cached[0] == key and time.time() - cached[1] < ttl:
        return cached[2]
    result = app.llm.health()
    st.session_state["_llm_health"] = (key, time.time(), result)
    return result


def page(title: str, icon: str = "📚", subtitle: str = "", eyebrow: str = "", header: bool = True):
    """Configure the page, inject the design system, draw the sidebar and the page header."""
    st.set_page_config(page_title=f"{title} · Citense", page_icon=icon, layout="wide",
                       initial_sidebar_state="expanded")
    _md(CSS)
    app = None
    try:
        app = get_app()
    except Exception:
        pass
    sidebar(app)
    if header:
        sub = f'<div class="cz-subtitle">{subtitle}</div>' if subtitle else ""
        eb = f'<div class="cz-eyebrow">{html.escape(eyebrow)}</div>' if eyebrow else ""
        _md(f'<div class="cz-header">{eb}<h1 class="cz-title">{html.escape(title)}</h1>{sub}</div>')
    return app


def kpis(items: list[tuple[str, str, str]]) -> None:
    """Row of stat tiles: (label, value, sub-caption)."""
    tiles = "".join(f'<div class="cz-kpi"><div class="lbl">{html.escape(a)}</div><div class="val">{html.escape(str(b))}</div>'
                    f'<div class="sub">{html.escape(c)}</div></div>' for a, b, c in items)
    _md(f'<div class="cz-kpis">{tiles}</div>')


def card(title: str, body: str, icon: str = "") -> None:
    ico = f'<div class="cz-ico">{svg_icon(icon)}</div>' if icon else ""
    _md(f'<div class="cz-card"><div class="cz-feature">{ico}<div><h4>{html.escape(title)}</h4><p>{body}</p></div></div></div>')


def empty_state(title: str, text: str, icon: str = "inbox") -> None:
    _md(f'<div class="cz-empty"><div class="ico">{svg_icon(icon, 40)}</div><h4>{html.escape(title)}</h4><p>{text}</p></div>')


def section(title: str, caption: str = "") -> None:
    cap = f'<div class="cz-subtitle" style="margin-top:2px;font-size:.88rem">{caption}</div>' if caption else ""
    _md(f'<div style="margin:26px 0 12px"><h3 style="margin:0;padding:0">{html.escape(title)}</h3>{cap}</div>')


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
    icon, label, color, bg = STATUS_STYLE.get(status, ("info", status, "#475569", "#f1f5f9"))
    return f'<span class="badge" style="color:{color};background:{bg}">{svg_icon(icon, 14)}{label}</span>'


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
    _md(f'<div class="cz-answer">{render_answer_text(ans)}</div>')
    total_ms = sum(ans.latency_ms.values())
    papers = len({c.doc_id for c in ans.citations})
    pills = [status_badge(ans.status),
             f'<span class="cz-pill" title="Share of answer sentences supported by their cited source">'
             f'Faithfulness <b>{ans.faithfulness:.0%}</b></span>',
             f'<span class="cz-pill">Cited sentences <b>{ans.citation_coverage:.0%}</b></span>',
             f'<span class="cz-pill">{len(ans.citations)} source{"s" * (len(ans.citations) != 1)} · '
             f'{papers} paper{"s" * (papers != 1)}</span>']
    if total_ms:
        pills.append(f'<span class="cz-pill">{total_ms / 1000:.1f}s</span>')
    _md(f'<div class="cz-meta">{"".join(pills)}</div>')
    for w in ans.warnings:
        st.caption(f"⚠️ {w}")
    if ans.removed_sentences and ans.raw_answer:
        with st.expander(f"Fact-checker removed {ans.removed_sentences} unverified sentence(s) · view original draft"):
            st.text(ans.raw_answer)

    if ans.citations:
        with st.expander(f"Sources ({len(ans.citations)})", expanded=False):
            for c in ans.citations:
                loc = f"p.{c.page}" + (f" · {html.escape(c.section)}" if c.section else "")
                st.markdown(
                    f'<div class="src-card"><span class="cite">{c.marker}</span> <b>{html.escape(c.title)}</b>'
                    f' <span class="src-meta">({c.year or "n.d."}) · {loc}</span><br>'
                    f'<span class="muted">{html.escape(c.snippet)}</span></div>', unsafe_allow_html=True)
    if ans.contexts:
        with st.expander("Retrieval & verification details", expanded=False):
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


OPTIONAL_COMPONENTS = {"LangSmith", "RAGAS"}


def health_table(app) -> None:
    """System status as a grid of cards: green = ready, amber = needs attention, grey = optional and off."""
    import time

    cached = st.session_state.get("_health")
    if cached and cached[0] == app.llm.name and time.time() - cached[1] < 60:
        health = cached[2]
    else:
        health = app.health()
        st.session_state["_health"] = (app.llm.name, time.time(), health)
    cells = []
    for name, (ok, msg) in health.items():
        color = "#22c55e" if ok else ("#cbd5e1" if name in OPTIONAL_COMPONENTS else "#f59e0b")
        cells.append(f'<div class="cz-stat"><span class="cz-led" style="background:{color}"></span><div>'
                     f'<div class="n">{html.escape(name)}</div><div class="m">{html.escape(msg)}</div></div></div>')
    _md(f'<div class="cz-status">{"".join(cells)}</div>')
