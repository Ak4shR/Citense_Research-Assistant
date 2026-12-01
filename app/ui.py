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
from flow import FLOW_CSS, FLOWS, FlowState, render_flow  # noqa: E402

# Validated categorical palette for dark surfaces (CVD-safe, fixed order; papers keep their colour everywhere).
PALETTE = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"]
SEQUENTIAL = ["#0e1a33", "#13305e", "#1b4a8c", "#2370cd", "#338ced", "#6aabf1", "#b6d5f8"]

STATUS_STYLE = {
    "ok": ("verified", "Verified", "#4ade80", "rgba(34,197,94,.12)"),
    "low_confidence": ("warning", "Low confidence", "#fbbf24", "rgba(251,191,36,.12)"),
    "insufficient_evidence": ("search_off", "Not enough evidence", "#94a3b8", "rgba(148,163,184,.12)"),
    "error": ("error", "Error", "#f87171", "rgba(248,113,113,.12)"),
}

# Navigation: (script path relative to Home.py, label, material icon).
REPO_URL = "https://github.com/Ak4shR/Citense_Research-Assistant"

NAV = [
    ("Workspace", [("Home.py", "Overview", ":material/space_dashboard:"),
                   ("pages/1_Library.py", "Library", ":material/library_books:")]),
    ("Analyse", [("pages/8_Paper_report.py", "Paper Reports", ":material/summarize:"),
                 ("pages/5_Compare.py", "Compare Papers", ":material/compare:")]),
    ("Research", [("pages/2_Ask.py", "Ask Your Library", ":material/forum:"),
                  ("pages/3_Review.py", "Literature Review", ":material/auto_stories:"),
                  ("pages/4_Insights.py", "Themes & Trends", ":material/insights:")]),
    ("More", [("pages/7_Settings.py", "Settings", ":material/tune:"),
              ("pages/9_About.py", "About & Privacy", ":material/info:")]),
]

LOGO_PATH = ROOT / "app" / "assets" / "logo.svg"
FAVICON_PATH = ROOT / "app" / "assets" / "favicon.png"


def _logo_svg(size: int = 32) -> str:
    try:
        svg = LOGO_PATH.read_text(encoding="utf-8")
        svg = re.sub(r'width="\d+" height="\d+"', f'width="{size}" height="{size}"', svg, count=1)
        return re.sub(r"<!--.*?-->", "", svg, flags=re.S)
    except OSError:
        return ""


# Inline SVG icons (Lucide, ISC licence) - no icon font needed, so they render even offline.
_ICON_PATHS = {
    "forum": '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    "auto_stories": '<path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/>',
    "insights": '<polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/>',
    "compare_arrows": '<path d="M8 3 4 7l4 4"/><path d="M4 7h16"/><path d="m16 21 4-4-4-4"/><path d="M20 17H4"/>',
    "report": '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M7 15v2"/><path d="M12 11v6"/><path d="M17 7v10"/>',
    "shield": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/>',
    "code": '<polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/>',
    "lock": '<rect width="18" height="11" x="3" y="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    "library_add": '<path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/><path d="M12 7v6"/><path d="M9 10h6"/>',
    "inbox": '<polyline points="22 12 16 12 14 15 10 15 8 12 2 12"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/>',
    "verified": '<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>',
    "warning": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
    "search_off": '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/><path d="m13.5 8.5-5 5"/><path d="m8.5 8.5 5 5"/>',
    "error": '<circle cx="12" cy="12" r="10"/><path d="m15 9-6 6"/><path d="m9 9 6 6"/>',
    "info": '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
    "target": '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/>',
    "sparkles": '<path d="M12 3l1.9 5.8L20 11l-6.1 2.2L12 19l-1.9-5.8L4 11l6.1-2.2z"/>',
    "layers": '<path d="m12 2 10 5-10 5L2 7z"/><path d="m2 17 10 5 10-5"/><path d="m2 12 10 5 10-5"/>',
    "database": '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14a9 3 0 0 0 18 0V5"/><path d="M3 12a9 3 0 0 0 18 0"/>',
    "chart": '<path d="M3 3v18h18"/><rect x="7" y="12" width="3" height="5"/><rect x="12" y="8" width="3" height="9"/><rect x="17" y="5" width="3" height="12"/>',
    "alert": '<path d="M12 9v4"/><path d="M12 17h.01"/><circle cx="12" cy="12" r="10"/>',
    "tag": '<path d="M20.59 13.41 13.42 20.58a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z"/><circle cx="7" cy="7" r="1.5"/>',
}


def svg_icon(name: str, size: int = 20) -> str:
    path = _ICON_PATHS.get(name, _ICON_PATHS["info"])
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{path}</svg>')


CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=Source+Serif+4:opsz,wght@8..60,400;8..60,600&display=swap');
:root {
  --cz-bg:#070a13; --cz-ink:#eef1fa; --cz-text:#cfd5e6; --cz-muted:#8f9bb6; --cz-faint:#5f6b86;
  --cz-glass:rgba(255,255,255,.035); --cz-glass-2:rgba(255,255,255,.06); --cz-border:rgba(148,163,184,.14);
  --cz-border-2:rgba(148,163,184,.24); --cz-accent:#8b7cff; --cz-accent-2:#22d3ee; --cz-radius:16px;
  --cz-shadow:0 1px 0 rgba(255,255,255,.04) inset, 0 12px 40px -18px rgba(0,0,0,.65);
  --cz-grad:linear-gradient(135deg,#7c5cff 0%,#4f7dff 55%,#19c6e6 100%);
}
html, body, .stApp, button, input, textarea, select { font-family:'Inter', system-ui, -apple-system, sans-serif; }
.stApp { background: var(--cz-bg); color: var(--cz-text); }
/* aurora background + faint grid, fixed behind everything */
.stApp::before { content:""; position:fixed; inset:-20%; z-index:0; pointer-events:none;
  background:
    radial-gradient(38% 32% at 18% 12%, rgba(124,92,255,.22), transparent 70%),
    radial-gradient(34% 30% at 85% 8%, rgba(25,198,230,.16), transparent 70%),
    radial-gradient(40% 36% at 70% 92%, rgba(79,125,255,.14), transparent 70%);
  filter: blur(10px); animation: czAurora 24s ease-in-out infinite alternate; }
.stApp::after { content:""; position:fixed; inset:0; z-index:0; pointer-events:none; opacity:.35;
  background-image: linear-gradient(rgba(148,163,184,.05) 1px, transparent 1px),
                    linear-gradient(90deg, rgba(148,163,184,.05) 1px, transparent 1px);
  background-size: 44px 44px; mask-image: radial-gradient(ellipse at 50% 0%, #000 30%, transparent 75%); }
@keyframes czAurora { 0% { transform: translate3d(0,0,0) scale(1); } 100% { transform: translate3d(-3%,2%,0) scale(1.08); } }
@keyframes czUp { from { opacity:0; transform: translateY(10px); } to { opacity:1; transform:none; } }
@keyframes czShine { from { background-position: 200% 0; } to { background-position: -200% 0; } }
[data-testid="stAppViewContainer"], [data-testid="stMain"], [data-testid="stHeader"] { background: transparent !important; position: relative; z-index: 1; }
#MainMenu, footer, [data-testid="stToolbar"], [data-testid="stDecoration"], [data-testid="stStatusWidget"] { visibility:hidden; height:0; }
.block-container { padding-top: 2rem; padding-bottom: 4rem; max-width: 1280px; }
h1, h2, h3, h4, h5 { color: var(--cz-ink) !important; letter-spacing: -0.02em; }
h3 { font-size: 1.1rem !important; font-weight: 650 !important; }
p, li, label, .stMarkdown { color: var(--cz-text); }
a { color: #a99bff; }
hr { border-color: var(--cz-border) !important; }

/* ---------- sidebar ---------- */
[data-testid="stSidebar"] { background: rgba(8,11,22,.72) !important; backdrop-filter: blur(18px);
  border-right: 1px solid var(--cz-border); }
[data-testid="stSidebar"] * { color: #c9d1e6; }
[data-testid="stSidebarNav"] { display:none; }
.cz-brand { display:flex; align-items:center; gap:11px; padding: 2px 6px 14px; }
.cz-brand b { font-size:1.22rem; font-weight:800; letter-spacing:-.03em;
  background: linear-gradient(90deg,#ffffff,#cfc7ff 60%,#8be9fb); -webkit-background-clip:text; background-clip:text; color:transparent !important; }
.cz-brand span { display:block; font-size:.72rem; color:#7f8aa6 !important; margin-top:-1px; }
.cz-navlabel { font-size:.66rem; text-transform:uppercase; letter-spacing:.12em; color:#5f6b86 !important; font-weight:700; margin: 16px 8px 5px; }
[data-testid="stSidebar"] [data-testid="stPageLink-NavLink"] { border-radius:10px; padding: 6px 10px; margin: 1px 0;
  transition: background .2s, transform .2s; }
[data-testid="stSidebar"] [data-testid="stPageLink-NavLink"]:hover { background: rgba(139,124,255,.10); transform: translateX(2px); }
[data-testid="stSidebar"] [data-testid="stPageLink-NavLink"] p { color:#dfe4f3 !important; font-weight:500; font-size:.92rem; }
[data-testid="stSidebar"] [data-testid="stPageLink-NavLink"] [data-testid="stIconMaterial"] { color:#9d90ff !important; }
[data-testid="stSidebar"] [data-testid="stPageLink-NavLink"][aria-current="page"],
[data-testid="stSidebar"] [data-testid="stPageLink"] a[aria-current="page"] {
  background: linear-gradient(90deg, rgba(124,92,255,.28), rgba(79,125,255,.10)) !important;
  box-shadow: inset 2px 0 0 #8b7cff; }
.cz-sidecard { margin-top: 22px; padding: 12px 14px; border-radius: 14px; background: var(--cz-glass);
  border: 1px solid var(--cz-border); font-size:.8rem; line-height:1.6; }
.cz-sidecard b { color:#f1f4fb !important; font-weight:650; }
.cz-dot { display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:7px; vertical-align:1px; box-shadow:0 0 10px currentColor; }

/* ---------- headers ---------- */
.cz-header { margin: 0 0 22px; animation: czUp .5s ease both; }
.cz-eyebrow { font-size:.72rem; font-weight:700; text-transform:uppercase; letter-spacing:.14em; color:#9d90ff; margin-bottom:8px; }
.cz-title { font-size: 2.05rem !important; font-weight: 800 !important; letter-spacing:-.035em; line-height:1.12 !important;
  margin:0 !important; padding:0 !important; background: linear-gradient(92deg,#ffffff 0%,#dcd6ff 55%,#9be9fb 100%);
  -webkit-background-clip:text; background-clip:text; color:transparent !important; }
.cz-subtitle { color: var(--cz-muted); font-size: .98rem; margin-top: 10px; max-width: 820px; line-height:1.6; }
.cz-grad-text { background: var(--cz-grad); -webkit-background-clip:text; background-clip:text; color:transparent; }

/* ---------- glass cards ---------- */
.cz-card, .cz-kpi, .cz-list, .cz-panel { background: var(--cz-glass); border:1px solid var(--cz-border);
  border-radius: var(--cz-radius); box-shadow: var(--cz-shadow); backdrop-filter: blur(14px);
  animation: czUp .55s ease both; transition: border-color .25s, transform .25s, box-shadow .25s; }
.cz-card { padding: 18px 20px; min-height: 116px; margin-bottom: 14px; position: relative; overflow: hidden; }
.cz-card:hover, .cz-kpi:hover, .cz-panel:hover { border-color: rgba(139,124,255,.38); transform: translateY(-2px);
  box-shadow: 0 0 0 1px rgba(139,124,255,.10), 0 18px 50px -20px rgba(124,92,255,.45); }
.cz-card::after { content:""; position:absolute; inset:0 0 auto 0; height:1px;
  background: linear-gradient(90deg, transparent, rgba(255,255,255,.18), transparent); }
.cz-card h4 { margin:0 0 6px; font-size:1rem; font-weight:650; padding:0; color: var(--cz-ink); }
.cz-card p { margin:0; color: var(--cz-muted); font-size:.89rem; line-height:1.6; }
.cz-panel { padding: 18px 22px; margin-bottom: 14px; }
.cz-panel h4 { margin: 0 0 10px; padding: 0; font-size: .82rem; text-transform: uppercase; letter-spacing: .1em;
  color: #a99bff !important; display:flex; align-items:center; gap:8px; }
.cz-panel .body { color: var(--cz-text); font-size: .93rem; line-height: 1.65; }
.cz-panel .body ul { margin: 0; padding-left: 18px; } .cz-panel .body li { margin: 3px 0; }
.cz-panel.muted .body { color: var(--cz-faint); font-style: italic; }
.cz-panel.tldr { background: linear-gradient(135deg, rgba(124,92,255,.14), rgba(25,198,230,.06)); border-color: rgba(139,124,255,.30); }
.cz-panel.tldr .body { font-family:'Source Serif 4', Georgia, serif; font-size: 1.08rem; color: #eef0fa; }
.cz-kpis { display:grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 14px; margin: 4px 0 22px; }
.cz-kpi { padding: 16px 18px; }
.cz-kpi:nth-child(2) { animation-delay: .05s; } .cz-kpi:nth-child(3) { animation-delay: .1s; } .cz-kpi:nth-child(4) { animation-delay: .15s; }
.cz-kpi .lbl { font-size:.78rem; color: var(--cz-muted); font-weight:500; }
.cz-kpi .val { font-size:1.8rem; font-weight:800; letter-spacing:-.03em; margin-top:4px;
  background: linear-gradient(90deg,#fff,#cfc7ff); -webkit-background-clip:text; background-clip:text; color:transparent; }
.cz-kpi .sub { font-size:.74rem; color: var(--cz-faint); margin-top:2px; }
.cz-hero { position:relative; overflow:hidden; border-radius: 22px; padding: 34px 34px 30px; margin-bottom: 24px;
  background: linear-gradient(135deg, rgba(124,92,255,.20), rgba(79,125,255,.10) 50%, rgba(25,198,230,.10));
  border: 1px solid rgba(139,124,255,.30); box-shadow: 0 30px 80px -40px rgba(124,92,255,.6); animation: czUp .5s ease both; }
.cz-hero::before { content:""; position:absolute; right:-80px; top:-120px; width:420px; height:420px; border-radius:50%;
  background: radial-gradient(circle, rgba(139,124,255,.35), transparent 65%); filter: blur(8px); }
.cz-hero .logo { position:absolute; right:34px; top:30px; opacity:.95; filter: drop-shadow(0 12px 30px rgba(124,92,255,.55)); }
.cz-hero h2 { margin:0; padding:0; font-size:2.25rem; font-weight:800; letter-spacing:-.04em; line-height:1.1; max-width: 720px;
  background: linear-gradient(92deg,#fff 0%,#e2ddff 50%,#9be9fb 100%); -webkit-background-clip:text; background-clip:text; color:transparent !important; }
.cz-hero p { color: #c3cae0; margin:14px 0 0; max-width: 680px; line-height:1.65; font-size: 1.02rem; }
.cz-feature { display:flex; gap:13px; align-items:flex-start; }
.cz-ico { flex:0 0 40px; height:40px; border-radius:12px; display:flex; align-items:center; justify-content:center;
  color:#fff; background: var(--cz-grad); box-shadow: 0 8px 22px -8px rgba(124,92,255,.7); }
.cz-chips { display:flex; flex-wrap:wrap; gap:7px; margin-top: 10px; }
.cz-chip { font-size:.75rem; font-weight:550; padding:4px 10px; border-radius:999px; background: rgba(139,124,255,.12);
  border:1px solid rgba(139,124,255,.28); color:#d9d3ff; }
.cz-chip.cyan { background: rgba(34,211,238,.10); border-color: rgba(34,211,238,.28); color:#a5f0fb; }
.cz-status { display:grid; grid-template-columns: repeat(auto-fit, minmax(230px,1fr)); gap:10px; }
.cz-stat { display:flex; gap:10px; align-items:flex-start; padding:10px 12px; border:1px solid var(--cz-border); border-radius:12px; background: var(--cz-glass); }
.cz-stat .n { font-size:.82rem; font-weight:600; color: var(--cz-ink); } .cz-stat .m { font-size:.76rem; color: var(--cz-muted); line-height:1.4; }
.cz-led { flex:0 0 9px; height:9px; border-radius:50%; margin-top:5px; }
.cz-empty { text-align:center; padding: 48px 20px; border:1.5px dashed rgba(139,124,255,.30); border-radius: 18px;
  background: rgba(139,124,255,.04); margin: 8px 0 16px; animation: czUp .5s ease both; }
.cz-empty .ico { color: #9d90ff; display:flex; justify-content:center; }
.cz-empty h4 { margin:10px 0 4px; padding:0; } .cz-empty p { color: var(--cz-muted); margin:0; }
.cz-list { padding: 4px 18px; }
.cz-list-item { display:flex; justify-content:space-between; align-items:center; gap:12px; padding:12px 0; border-bottom:1px solid var(--cz-border); }
.cz-list-item:last-child { border-bottom:none; }
.cz-list-item .t { font-weight:600; color: var(--cz-ink); font-size:.92rem; } .cz-list-item .s { color: var(--cz-muted); font-size:.8rem; margin-top:2px; }
.cz-step { flex:0 0 30px; height:30px; border-radius:10px; display:flex; align-items:center; justify-content:center;
  font-weight:800; color:#fff; background: var(--cz-grad); }

/* ---------- paper headers & comparison matrix ---------- */
.cz-paperhead { padding: 22px 24px; }
.cz-paperhead .ttl { font-size: 1.45rem; font-weight: 800; letter-spacing: -.03em; color: var(--cz-ink); line-height: 1.25; }
.cz-paperhead .meta { color: var(--cz-muted); font-size: .88rem; margin-top: 6px; }
.cz-pcard { padding: 14px 16px; border-left: 3px solid var(--pc, #8b7cff); }
.cz-pcard .nm { font-weight: 750; color: var(--cz-ink); font-size: .95rem; } .cz-pcard .tt { color: var(--cz-muted); font-size: .8rem; margin-top: 3px; line-height: 1.4; }
.cz-matrix-wrap { overflow-x: auto; border-radius: 16px; border: 1px solid var(--cz-border); background: var(--cz-glass);
  backdrop-filter: blur(14px); animation: czUp .55s ease both; }
table.cz-matrix { border-collapse: separate; border-spacing: 0; width: 100%; min-width: 760px; font-size: .86rem; }
.cz-matrix th, .cz-matrix td { padding: 12px 14px; vertical-align: top; border-bottom: 1px solid var(--cz-border); text-align: left; }
.cz-matrix thead th { position: sticky; top: 0; background: rgba(13,17,32,.92); color: var(--cz-ink); font-weight: 700; font-size: .84rem; }
.cz-matrix thead th span.sw { display:inline-block; width:9px; height:9px; border-radius:3px; margin-right:7px; vertical-align: 0; }
.cz-matrix tbody th { width: 150px; color: #b9b0ff; font-weight: 700; font-size: .8rem; text-transform: uppercase; letter-spacing: .06em;
  background: rgba(139,124,255,.05); }
.cz-matrix td { color: var(--cz-text); line-height: 1.55; }
.cz-matrix td.nr { color: var(--cz-faint); font-style: italic; }
.cz-matrix tbody tr:hover td, .cz-matrix tbody tr:hover th { background: rgba(139,124,255,.06); }
.cz-matrix tbody tr:last-child td, .cz-matrix tbody tr:last-child th { border-bottom: none; }

/* ---------- answer ---------- */
.cz-answer { font-family:'Source Serif 4', Georgia, serif; font-size:1.06rem; line-height:1.75; color:#e6e9f5; }
.cite { display:inline-block; background: rgba(139,124,255,.18); color:#cfc7ff; border:1px solid rgba(139,124,255,.35);
  border-radius:6px; padding:0 5px; font-family:'Inter',sans-serif; font-size:0.68em; font-weight:700; margin:0 1px; vertical-align: 2px; cursor: help; }
.badge { display:inline-flex; align-items:center; gap:5px; border-radius:999px; padding:3px 10px 3px 8px; font-size:0.78em; font-weight:650; }
.badge svg { flex: 0 0 auto; }
.cz-meta { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin: 14px 0 6px; }
.cz-pill { font-size:.76rem; color: var(--cz-muted); background: rgba(148,163,184,.08); border:1px solid var(--cz-border);
  border-radius:999px; padding:3px 10px; font-weight:500; }
.cz-pill b { color: var(--cz-ink); font-weight:700; }
.src-card { border:1px solid var(--cz-border); border-radius:12px; padding:10px 14px; margin-bottom:8px; background: var(--cz-glass); }
.src-meta { color: var(--cz-muted); font-size:0.82em; }
.unsupported { background: rgba(248,113,113,.16); border-radius:4px; }
.muted { color: var(--cz-muted); font-size:0.9em; }

/* ---------- Streamlit widgets (dark glass) ---------- */
div.stButton > button, div.stDownloadButton > button, div.stFormSubmitButton > button {
  border-radius: 11px; font-weight: 600; border:1px solid var(--cz-border-2) !important; background: var(--cz-glass-2) !important;
  color: var(--cz-ink) !important; transition: all .2s; }
div.stButton > button:hover, div.stDownloadButton > button:hover { border-color: rgba(139,124,255,.55) !important; transform: translateY(-1px); }
div.stButton > button[kind="primary"], div.stFormSubmitButton > button[kind="primary"],
button[data-testid="stBaseButton-primary"], button[data-testid="stBaseButton-primaryFormSubmit"] {
  background: linear-gradient(110deg,#7c5cff 0%,#5b6dff 40%,#19c6e6 50%,#5b6dff 60%,#7c5cff 100%) !important;
  background-size: 250% 100% !important; border: none !important; color:#fff !important;
  box-shadow: 0 10px 30px -12px rgba(124,92,255,.8); }
div.stButton > button[kind="primary"]:hover, button[data-testid="stBaseButton-primary"]:hover { animation: czShine 1.6s linear infinite; }
[data-testid="stMetric"] { background: var(--cz-glass); border:1px solid var(--cz-border); border-radius: 14px; padding: 12px 14px; }
[data-testid="stMetricLabel"] p { color: var(--cz-muted); font-size:.8rem; }
[data-testid="stMetricValue"] { color: var(--cz-ink); }
[data-testid="stExpander"] details { border:1px solid var(--cz-border) !important; border-radius: 14px !important; background: var(--cz-glass) !important; }
[data-testid="stExpander"] summary p { font-weight:600; color: var(--cz-ink); }
.stTabs [data-baseweb="tab-list"] { gap: 6px; border-bottom: 1px solid var(--cz-border); }
.stTabs [data-baseweb="tab"] { padding: 9px 14px; font-weight:600; border-radius: 10px 10px 0 0; }
.stTabs [aria-selected="true"] p { color: #b9b0ff !important; }
.stTabs [data-baseweb="tab-highlight"] { background: var(--cz-grad) !important; height: 2px; }
[data-testid="stDataFrame"] { border:1px solid var(--cz-border); border-radius: 14px; overflow:hidden; }
[data-testid="stChatMessage"] { background: var(--cz-glass); border:1px solid var(--cz-border); border-radius: 18px;
  padding: 14px 18px; box-shadow: var(--cz-shadow); margin-bottom: 10px; backdrop-filter: blur(14px); }
[data-testid="stChatInput"] { background: transparent; }
[data-testid="stChatInput"] > div { border-radius: 16px !important; border: 1px solid rgba(139,124,255,.35) !important;
  background: rgba(13,17,32,.85) !important; box-shadow: 0 0 0 4px rgba(124,92,255,.08); }
[data-testid="stFileUploaderDropzone"] { border-radius: 16px; background: rgba(139,124,255,.05) !important; border: 1.5px dashed rgba(139,124,255,.35) !important; }
[data-baseweb="input"], [data-baseweb="select"] > div, [data-baseweb="textarea"] { background: rgba(255,255,255,.04) !important;
  border-color: var(--cz-border-2) !important; border-radius: 11px !important; }
[data-baseweb="tag"] { background: rgba(139,124,255,.22) !important; border-radius: 8px !important; }
[data-testid="stAlert"] { border-radius: 14px; background: rgba(139,124,255,.08) !important; border: 1px solid rgba(139,124,255,.25); }
[data-testid="stProgress"] > div > div > div > div { background: var(--cz-grad) !important; }
code { color: #c4b8ff !important; background: rgba(139,124,255,.12) !important; }
</style>
"""


COMPARE_CSS = """
/* ---------- sidebar footer ---------- */
.cz-sidefoot { margin-top:14px; font-size:.74rem; color:var(--cz-faint); padding:0 4px; }
.cz-sidefoot a { color:var(--cz-muted) !important; text-decoration:none; }
.cz-sidefoot a:hover { color:var(--cz-ink) !important; }
/* ---------- comparison dashboard ---------- */
.cz-legend { display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:10px; margin:6px 0 18px; }
.cz-legend .it { border:1px solid var(--cz-border); border-radius:14px; padding:12px 14px; background:var(--cz-glass);
  position:relative; overflow:hidden; }
.cz-legend .it::before { content:""; position:absolute; inset:0 auto 0 0; width:3px; background:var(--pc); }
.cz-legend .nm { color:var(--cz-ink); font-weight:700; font-size:.92rem; display:flex; align-items:center; gap:8px; }
.cz-legend .sub { color:var(--cz-muted); font-size:.76rem; margin-top:4px; line-height:1.35; }
.cz-dots { display:flex; gap:4px; margin-top:8px; }
.cz-dots i { width:8px; height:8px; border-radius:50%; background:#2a3247; display:inline-block; }
.cz-dots i.on { background:#4ade80; }
.cz-take { counter-reset:take; list-style:none; margin:0; padding:0; }
.cz-take li { counter-increment:take; display:grid; grid-template-columns:28px 1fr; gap:10px; padding:10px 0;
  border-bottom:1px solid var(--cz-border); color:var(--cz-text); font-size:.92rem; line-height:1.5; }
.cz-take li:last-child { border-bottom:none; }
.cz-take li span.ic { width:26px; height:26px; border-radius:8px; display:grid; place-items:center;
  background:rgba(139,124,255,.12); color:#b9b0ff; }
.cz-take li b { color:var(--cz-ink); }
.cz-board { border:1px solid var(--cz-border); border-radius:14px; background:var(--cz-glass); padding:14px 16px;
  margin-bottom:12px; }
.cz-board .hd { display:flex; justify-content:space-between; align-items:baseline; gap:10px; margin-bottom:8px; }
.cz-board .hd b { color:var(--cz-ink); font-size:.95rem; }
.cz-board .hd span { color:var(--cz-muted); font-size:.76rem; }
.cz-board .row { display:grid; grid-template-columns:22px minmax(110px,1.1fr) 2.2fr 70px 70px; gap:10px;
  align-items:center; padding:6px 0; font-size:.84rem; border-top:1px solid rgba(148,163,184,.08); }
.cz-board .rk { color:var(--cz-muted); font-variant-numeric:tabular-nums; text-align:center; }
.cz-board .row.lead .rk { color:#fbbf24; font-weight:800; }
.cz-board .who { color:var(--cz-ink); font-weight:600; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.cz-board .who small { display:block; color:var(--cz-muted); font-weight:400; font-size:.72rem; }
.cz-board .bar { height:8px; border-radius:6px; background:rgba(148,163,184,.10); overflow:hidden; }
.cz-board .bar i { display:block; height:100%; border-radius:6px; background:var(--pc); }
.cz-board .val { color:var(--cz-ink); font-weight:700; text-align:right; font-variant-numeric:tabular-nums; }
.cz-board .gap { color:var(--cz-muted); text-align:right; font-variant-numeric:tabular-nums; font-size:.78rem; }
.cz-h2h { border-collapse:separate; border-spacing:4px; font-size:.82rem; }
.cz-h2h th { color:var(--cz-muted); font-weight:600; padding:4px 8px; text-align:center; }
.cz-h2h th.r { text-align:right; color:var(--cz-ink); }
.cz-h2h td { min-width:72px; text-align:center; padding:8px 6px; border-radius:8px; color:var(--cz-ink);
  font-variant-numeric:tabular-nums; border:1px solid var(--cz-border); }
.cz-h2h td.self { background:transparent; border-style:dashed; color:var(--cz-faint); }
.cz-set h5 { color:var(--cz-muted) !important; font-size:.72rem !important; text-transform:uppercase;
  letter-spacing:.08em; margin:10px 0 6px !important; }
.cz-timeline { position:relative; padding:18px 6px 6px; }
.cz-seg { display:inline-flex; gap:4px; padding:3px; border:1px solid var(--cz-border); border-radius:10px; }
"""
CSS = CSS.replace("</style>", FLOW_CSS + COMPARE_CSS + "</style>") if "</style>" in CSS else CSS


def _md(html_str: str) -> None:
    st.markdown(html_str, unsafe_allow_html=True)


def sidebar(app=None) -> None:
    """Brand, grouped navigation and a compact status card (replaces Streamlit's default page list)."""
    with st.sidebar:
        _md(f'<div class="cz-brand">{_logo_svg(34)}<div><b>Citense</b><span>Research Assistant</span></div></div>')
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
                stats = app.stats() if hasattr(app, "stats") else app.db.stats()
                connected = getattr(app, "ai_connected", not app.llm.is_extractive)
                color = "#4ade80" if connected else "#fbbf24"
                state = "AI Assistant ready" if connected else "Quote mode (AI not connected)"
                n = stats["documents"]
                mine = ""
                if getattr(app, "is_session", False):
                    own = len(app.my_documents())
                    mine = f'<br><span class="muted">{own} uploaded by you · kept {_ttl_text(app)}</span>' if own else ""
                _md(f'<div class="cz-sidecard"><b>{n} paper{"s" * (n != 1)}</b> in your library{mine}<br>'
                    f'<span class="cz-dot" style="background:{color};color:{color}"></span>{state}</div>')
            except Exception:
                pass
        from citense import __version__

        _md(f'<div class="cz-sidefoot">Citense v{__version__} · '
            f'<a href="{REPO_URL}" target="_blank" rel="noopener">Source code</a></div>')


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
    page_icon = str(FAVICON_PATH) if FAVICON_PATH.exists() else icon
    st.set_page_config(page_title=f"{title} · Citense", page_icon=page_icon, layout="wide",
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
    _md(f'<div style="margin:28px 0 12px"><h3 style="margin:0;padding:0">{html.escape(title)}</h3>{cap}</div>')


def demo_mode() -> bool:
    """Public deployments: maintenance actions (re-index, clear everything) are hidden from visitors."""
    return public_mode()


def chips(items, cls: str = "") -> str:
    return '<div class="cz-chips">' + "".join(f'<span class="cz-chip {cls}">{html.escape(str(i))}</span>'
                                              for i in items) + "</div>"


def cited_html(text: str, citations=None) -> str:
    """Escape text, render '- ' lines as a list and [n] markers as chips (tooltip: page and section)."""
    tips = {c.marker: f"p.{c.page}" + (f" · {c.section}" if c.section else "") for c in (citations or [])}
    esc = html.escape(text.strip())
    esc = re.sub(r"\[(\d+)\]", lambda m: f'<span class="cite" title="{html.escape(tips.get(int(m.group(1)), ""))}">'
                                         f'{m.group(1)}</span>', esc)
    lines = [ln.strip() for ln in esc.splitlines() if ln.strip()]
    if lines and all(ln.startswith(("- ", "* ", "• ")) for ln in lines):
        return "<ul>" + "".join(f"<li>{ln[2:].strip()}</li>" for ln in lines) + "</ul>"
    return "<br>".join(lines)


def panel(title: str, body_html: str, icon: str = "", cls: str = "") -> None:
    ico = svg_icon(icon, 15) if icon else ""
    _md(f'<div class="cz-panel {cls}"><h4>{ico}{html.escape(title)}</h4><div class="body">{body_html}</div></div>')


def _secrets_to_env() -> list[str]:
    """On hosts that use Streamlit secrets (e.g. Streamlit Community Cloud), expose them as env variables.

    Forgiving about how they were typed: lower-case names, stray spaces or quotes, and keys placed under a
    [section] header (e.g. [citense] or [general]) all work. Returns the names that were set (never values)."""
    import os

    def norm(v):
        return str(v).strip().strip('"').strip("'").strip() if isinstance(v, str) else str(v)

    found: list[str] = []
    try:
        items = dict(st.secrets).items()
    except Exception:  # no secrets configured
        return found
    flat: list[tuple[str, object]] = []
    for k, v in items:
        if isinstance(v, (str, int, float, bool)):
            flat.append((k, v))
        elif hasattr(v, "items"):
            flat.extend((k2, v2) for k2, v2 in dict(v).items() if isinstance(v2, (str, int, float, bool)))
    for k, v in flat:
        name, value = str(k).strip().upper().replace("-", "_").replace(" ", "_"), norm(v)
        if value and name and not os.environ.get(name):
            os.environ[name] = value
            found.append(name)
    return found


def _flag(name: str) -> bool:
    import os

    return os.environ.get(name, "").lower() in {"1", "true", "yes"}


def public_mode() -> bool:
    """Hosted for everyone (CITENSE_PUBLIC=1): each visitor gets a private, temporary library and their own
    preferences on top of the shared demo library. Locally, everything is one personal library."""
    return _flag("CITENSE_PUBLIC") or _flag("CITENSE_DEMO_MODE")


@st.cache_resource(show_spinner="Loading Citense…")
def base_app():
    """The shared application (models, index, database), loaded once per server process."""
    from citense.service import Citense

    _secrets_to_env()
    app = Citense(load_settings())
    if (_flag("CITENSE_AUTOLOAD_DEMO") or public_mode()) and not app.db.count_documents([""]):
        app.ingest_samples()  # hosted demo: start with the sample library
    return app


def session_id() -> str:
    """A random id for this visitor, kept in the URL (?w=...) so a page reload keeps their library."""
    import secrets

    sid = st.session_state.get("_sid")
    qp = getattr(st, "query_params", None)
    if not sid and qp is not None:
        try:
            cand = qp.get("w", "")
            if isinstance(cand, list):
                cand = cand[0] if cand else ""
            if isinstance(cand, str) and re.fullmatch(r"[A-Za-z0-9_-]{16,64}", cand):
                sid = cand
        except Exception:
            sid = ""
    if not sid:
        sid = secrets.token_urlsafe(18)
    st.session_state["_sid"] = sid
    if qp is not None:
        try:
            if qp.get("w") != sid:
                qp["w"] = sid
        except Exception:
            pass
    return sid


def get_app():
    """The app as this visitor sees it: their preferences, and in public mode their own temporary library."""
    app = base_app()
    prefs = st.session_state.get("prefs") or {}
    key = (id(app), public_mode(), tuple(sorted(prefs.items())))
    cached = st.session_state.get("_view")
    if cached is not None and cached[0] == key:
        return cached[1]
    view = app.for_session(session_id(), prefs) if public_mode() else app.with_preferences(prefs)
    st.session_state["_view"] = (key, view)
    return view


def _ttl_text(app) -> str:
    hours = app.settings.upload_ttl_hours
    if not hours:
        return "until you delete them"
    return f"for {hours:.0f} hours" if hours < 48 else f"for {hours / 24:.0f} days"


class LiveFlow:
    """Draws the agent network into one placeholder and redraws it on every agent event."""

    def __init__(self, kind: str, enabled: bool = True):
        self.state = FlowState(FLOWS[kind])
        self.enabled = enabled
        self.slot = st.empty() if enabled else None
        self.draw()

    def draw(self) -> None:
        if self.slot is not None:
            self.slot.markdown(render_flow(self.state), unsafe_allow_html=True)

    def __call__(self, event: dict) -> None:
        self.state.apply(event)
        self.draw()

    @property
    def sink(self):
        return self if self.enabled else None


def flow_toggle(key: str) -> bool:
    """User switch for the live agent view (default from Settings)."""
    default = bool((st.session_state.get("ui_prefs") or {}).get("show_flow", True))
    return bool(st.toggle("Show Agent Activity", value=default, key=f"flow_{key}",
                          help="Watch each agent work in real time as a live network diagram."))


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
        font=dict(size=13, color="#cfd5e6", family="Inter, sans-serif"),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, font=dict(color="#cfd5e6")),
        title_font=dict(color="#eef1fa", size=15),
        hoverlabel=dict(font_size=12, bgcolor="#141a2e", bordercolor="#2b3350", font_color="#eef1fa"),
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
    )
    fig.update_xaxes(showgrid=False, linecolor="rgba(148,163,184,.25)", tickfont=dict(color="#8f9bb6"),
                     title_font=dict(color="#8f9bb6"))
    fig.update_yaxes(gridcolor="rgba(148,163,184,.10)", zeroline=False, tickfont=dict(color="#8f9bb6"),
                     title_font=dict(color="#8f9bb6"))
    return fig


def color_map(values) -> dict:
    """Stable entity->colour mapping (sorted names, fixed order; >8 entities fold to grey)."""
    names = list(dict.fromkeys(str(v) for v in values)) if not isinstance(values, (set, frozenset)) else sorted(values)
    return {n: (PALETTE[i] if i < len(PALETTE) else "#64748b") for i, n in enumerate(names)}


def status_badge(status: str) -> str:
    icon, label, color, bg = STATUS_STYLE.get(status, ("info", status, "#94a3b8", "rgba(148,163,184,.12)"))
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


def evidence_by_paper(ans: GroundedAnswer) -> list[dict]:
    """Which papers an answer leans on: [{title, year, statements, pages}] sorted by statements citing them."""
    by_marker = {c.marker: c for c in ans.citations}
    papers: dict[str, dict] = {}
    for c in ans.citations:
        p = papers.setdefault(c.doc_id, {"title": c.title, "year": c.year, "statements": 0, "pages": set()})
        p["pages"].add(c.page)
    for sent in ans.sentences:
        for doc in {by_marker[m].doc_id for m in sent.markers if m in by_marker}:
            papers[doc]["statements"] += 1
    out = [{**p, "pages": sorted(x for x in p["pages"] if x)} for p in papers.values()]
    return sorted(out, key=lambda p: -p["statements"])


def render_answer(ans: GroundedAnswer, key: str, show_feedback: bool = True, qa_id: int | None = None,
                  show_flow: bool = False) -> None:
    _md(f'<div class="cz-answer">{render_answer_text(ans)}</div>')
    total_ms = sum(ans.latency_ms.values())
    papers = len({c.doc_id for c in ans.citations})
    pills = [status_badge(ans.status)]
    answered = ans.status not in ("insufficient_evidence", "error") and bool(ans.sentences)
    if answered:  # verification scores mean nothing for a refusal or an error
        pills += [f'<span class="cz-pill" title="Share of answer sentences supported by their cited source">'
                  f'Faithfulness <b>{ans.faithfulness:.0%}</b></span>',
                  f'<span class="cz-pill" title="Share of answer sentences that cite a source">'
                  f'Cited Sentences <b>{ans.citation_coverage:.0%}</b></span>']
    if ans.citations:
        pills.append(f'<span class="cz-pill">{len(ans.citations)} Source{"s" * (len(ans.citations) != 1)} · '
                     f'{papers} Paper{"s" * (papers != 1)}</span>')
    if total_ms:
        pills.append(f'<span class="cz-pill">{total_ms / 1000:.1f}s</span>')
    _md(f'<div class="cz-meta">{"".join(pills)}</div>')
    for w in ans.warnings:
        st.caption(f"⚠️ {w}")
    if ans.removed_sentences and ans.raw_answer:
        with st.expander(f"Fact-checker removed {ans.removed_sentences} unverified sentence(s) · view original draft"):
            st.text(ans.raw_answer)

    papers = evidence_by_paper(ans) if ans.citations else []
    if len(papers) > 1:
        top = max(p["statements"] for p in papers) or 1
        rows = "".join(
            f'<div class="row" style="--pc:{PALETTE[i % len(PALETTE)]}"><div class="rk">{i + 1}</div>'
            f'<div class="who">{html.escape(p["title"][:70])}<small>{p["year"] or "n.d."} · '
            f'p.{", ".join(map(str, p["pages"][:4]))}</small></div>'
            f'<div class="bar"><i style="width:{14 + 86 * p["statements"] / top:.0f}%"></i></div>'
            f'<div class="val">{p["statements"]}</div><div class="gap">statement{"s" * (p["statements"] != 1)}</div></div>'
            for i, p in enumerate(papers))
        with st.expander(f"Evidence by Paper ({len(papers)} papers)", expanded=False):
            _md(f'<div class="cz-board"><div class="hd"><b>How much of the answer each paper supports</b>'
                f'<span>statements citing it</span></div>{rows}</div>')
    if show_flow:
        from flow import ask_flow_state

        fs = ask_flow_state(ans.latency_ms, ans.status, n_queries=len(ans.search_queries) or 1,
                            n_sources=len(ans.contexts) or len(ans.citations), n_checked=len(ans.sentences),
                            used_llm=not ans.model.startswith("extractive"))
        with st.expander("Agent Activity", expanded=False):
            _md(render_flow(fs, compact=True))
    if ans.citations:
        with st.expander(f"Sources ({len(ans.citations)})", expanded=False):
            for c in ans.citations:
                loc = f"p.{c.page}" + (f" · {html.escape(c.section)}" if c.section else "")
                st.markdown(
                    f'<div class="src-card"><span class="cite">{c.marker}</span> <b>{html.escape(c.title)}</b>'
                    f' <span class="src-meta">({c.year or "n.d."}) · {loc}</span><br>'
                    f'<span class="muted">{html.escape(c.snippet)}</span></div>', unsafe_allow_html=True)
    if ans.sentences:
        with st.expander("How This Answer Was Checked", expanded=False):
            import pandas as pd

            st.caption("Each statement was compared with the passage it cites. Statements that could not be "
                       "verified are removed or highlighted.")
            st.dataframe(pd.DataFrame([{
                "Statement": s.sentence[:160], "Source": ", ".join(f"[{m}]" for m in s.markers) or "—",
                "Verified": bool(s.supported),
                "Note": "Supported by the source" if s.supported else (s.reason or "Not supported").capitalize(),
                "Matching evidence": s.evidence[:220]} for s in ans.sentences]),
                hide_index=True, **stretch(st.dataframe))
            if len(ans.search_queries) > 1:
                st.caption("Also searched for: " + " · ".join(ans.search_queries[1:]))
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
        color = "#4ade80" if ok else ("#475569" if name in OPTIONAL_COMPONENTS else "#fbbf24")
        cells.append(f'<div class="cz-stat"><span class="cz-led" style="background:{color}"></span><div>'
                     f'<div class="n">{html.escape(name)}</div><div class="m">{html.escape(msg)}</div></div></div>')
    _md(f'<div class="cz-status">{"".join(cells)}</div>')
