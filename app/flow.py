"""Agent-flow view: a live network diagram of the agents working on a request.

Pure HTML/SVG generation (no Streamlit import), so it is unit-tested directly. ``LiveFlow`` in ui.py feeds it the
events emitted by ``citense.agents.events`` and redraws one placeholder as each agent starts and finishes.
"""
from __future__ import annotations

import html
from dataclasses import dataclass, field
from typing import Optional

# node id -> (title, what it does)
ROLES = {
    "planner": ("Planner", "Plans what to find"),
    "extractor": ("Extractor", "Methods, data, results"),
    "retriever": ("Retriever", "Searches each question"),
    "writer": ("Writer", "Drafts cited sections"),
    "analyst": ("Analyst", "Answers every aspect"),
    "fact_checker": ("Fact-checker", "Checks every statement"),
    "synthesizer": ("Synthesizer", "Agreements and gaps"),
    "composer": ("Composer", "Assembles the result"),
    "query": ("Query planner", "Rewrites the question"),
    "search": ("Hybrid search", "Semantic + keyword"),
    "rerank": ("Reranker", "Ranks the passages"),
    "verify": ("Fact-checker", "Checks every claim"),
}


@dataclass(frozen=True)
class FlowSpec:
    key: str
    title: str
    nodes: tuple[str, ...]
    loop: Optional[tuple[str, str, str]] = None  # (from, to, label): conditional edge drawn as an arc


FLOWS = {
    "report": FlowSpec("report", "Paper report agents",
                       ("planner", "extractor", "retriever", "writer", "fact_checker", "composer"),
                       ("fact_checker", "retriever", "re-research weak sections")),
    "compare": FlowSpec("compare", "Comparison agents",
                        ("planner", "extractor", "retriever", "analyst", "fact_checker", "synthesizer", "composer"),
                        ("fact_checker", "retriever", "re-research unverified cells")),
    "review": FlowSpec("review", "Literature review agents",
                       ("planner", "retriever", "writer", "fact_checker", "composer"),
                       ("fact_checker", "retriever", "re-research weak sections")),
    "ask": FlowSpec("ask", "Answer pipeline", ("query", "search", "rerank", "writer", "verify")),
}

STATUS_COLORS = {"waiting": "#5f6b86", "running": "#8b7cff", "done": "#4ade80", "error": "#f87171",
                 "skipped": "#3b4459"}


@dataclass
class NodeState:
    status: str = "waiting"
    ms: float = 0.0
    runs: int = 0
    detail: str = ""


@dataclass
class FlowState:
    spec: FlowSpec
    nodes: dict[str, NodeState] = field(default_factory=dict)
    log: list[dict] = field(default_factory=list)
    retries: int = 0

    def __post_init__(self):
        for n in self.spec.nodes:
            self.nodes.setdefault(n, NodeState())

    def apply(self, event: dict) -> "FlowState":
        node, status = event.get("node"), event.get("status")
        if node not in self.nodes or status not in STATUS_COLORS:
            return self
        st = self.nodes[node]
        if status == "running":
            st.runs += 1
            if self.spec.loop and node == self.spec.loop[1] and st.runs > 1:
                self.retries += 1
                for later in self.spec.nodes[self.spec.nodes.index(node) + 1:]:
                    if self.nodes[later].status == "done":
                        self.nodes[later].status = "waiting"
        else:
            st.ms += float(event.get("ms") or 0.0)
            st.detail = str(event.get("detail") or st.detail)
        st.status = status
        self.log.append(dict(event))
        return self

    @property
    def total_ms(self) -> float:
        return sum(n.ms for n in self.nodes.values())

    @property
    def active(self) -> Optional[str]:
        return next((n for n, s in self.nodes.items() if s.status == "running"), None)


_AGENT_TO_NODE = {"planner": "planner", "extractor": "extractor", "retriever": "retriever", "writer": "writer",
                  "analyst": "analyst", "fact-checker": "fact_checker", "fact checker": "fact_checker",
                  "synthesizer": "synthesizer", "composer": "composer"}


def flow_from_steps(kind: str, steps) -> FlowState:
    """Rebuild a finished run's network (with timings and retries) from its recorded agent steps."""
    fs = FlowState(FLOWS[kind])
    for s in steps or []:
        agent = getattr(s, "agent", None) if not isinstance(s, dict) else s.get("agent")
        node = _AGENT_TO_NODE.get(str(agent or "").strip().lower())
        if node not in fs.nodes:
            continue
        detail = s.get("detail", "") if isinstance(s, dict) else getattr(s, "detail", "")
        ms = s.get("ms", 0.0) if isinstance(s, dict) else getattr(s, "ms", 0.0)
        fs.apply({"node": node, "status": "running"})
        fs.apply({"node": node, "status": "done", "ms": ms, "detail": detail})
    return fs


def ask_flow_state(latency_ms: dict[str, float], status: str = "ok", n_queries: int = 1, n_sources: int = 0,
                   n_checked: int = 0, used_llm: bool = True) -> FlowState:
    """Reconstruct the answer pipeline from an answer's per-stage timings (shown after a question is answered)."""
    fs = FlowState(FLOWS["ask"])
    lat = latency_ms or {}

    def done(node: str, ms: float, detail: str, ran: bool = True):
        fs.nodes[node] = NodeState("done" if ran else "skipped", round(ms, 1), int(ran), detail)

    q_ms = lat.get("condense", 0.0) + lat.get("query_transform", 0.0)
    done("query", q_ms, f"{n_queries} search quer{'y' if n_queries == 1 else 'ies'}" if q_ms else "used as asked",
         ran=True)
    s_ms = sum(v for k, v in lat.items() if k in ("retrieve_dense", "retrieve_bm25", "retrieve_fusion"))
    done("search", s_ms, f"{n_sources} passage{'s' * (n_sources != 1)} kept")
    done("rerank", lat.get("retrieve_rerank", 0.0), "cross-encoder" if "retrieve_rerank" in lat else "not used",
         ran="retrieve_rerank" in lat)
    gen = lat.get("generate", 0.0)
    done("writer", gen, "LLM draft" if used_llm else "quoted evidence", ran=status != "insufficient_evidence")
    done("verify", lat.get("verify", 0.0), f"{n_checked} statement{'s' * (n_checked != 1)} checked",
         ran=status != "insufficient_evidence")
    return fs


# ----------------------------------------------------------------------------- rendering
NODE_W, NODE_H, GAP, PAD_X, TOP = 150, 78, 40, 16, 58


def _fmt_ms(ms: float) -> str:
    if ms <= 0:
        return ""
    return f"{ms:.0f} ms" if ms < 1000 else f"{ms / 1000:.1f} s"


def _clip(text: str, n: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 1] + "…"


def render_flow(fs: FlowState, compact: bool = False) -> str:
    """HTML block: SVG network of the agents (with the retry loop) and, unless compact, an activity log."""
    nodes = fs.spec.nodes
    width = PAD_X * 2 + len(nodes) * NODE_W + (len(nodes) - 1) * GAP
    height = TOP + NODE_H + 26
    xs = {n: PAD_X + i * (NODE_W + GAP) for i, n in enumerate(nodes)}
    parts = [f'<svg class="cz-flow-svg" viewBox="0 0 {width} {height}" role="img" '
             f'aria-label="{html.escape(fs.spec.title)}: live agent activity" preserveAspectRatio="xMidYMid meet">',
             '<defs><marker id="czArrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
             'orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#5f6b86"/></marker>'
             '<marker id="czArrowOn" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
             'orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#8b7cff"/></marker></defs>']
    cy = TOP + NODE_H / 2
    # edges
    for a, b in zip(nodes, nodes[1:]):
        on = fs.nodes[b].status == "running" and fs.nodes[a].status == "done"
        cls = "cz-edge on" if on else ("cz-edge done" if fs.nodes[b].status in ("done", "running") else "cz-edge")
        x1, x2 = xs[a] + NODE_W, xs[b]
        parts.append(f'<line class="{cls}" x1="{x1 + 2}" y1="{cy}" x2="{x2 - 3}" y2="{cy}" '
                     f'marker-end="url(#{"czArrowOn" if on else "czArrow"})"/>')
    # conditional loop
    if fs.spec.loop:
        a, b, label = fs.spec.loop
        xa, xb = xs[a] + NODE_W / 2, xs[b] + NODE_W / 2
        on = fs.retries > 0 and fs.nodes[b].status == "running"
        cls = "cz-edge loop on" if on else ("cz-edge loop done" if fs.retries else "cz-edge loop")
        parts.append(f'<path class="{cls}" d="M{xa} {TOP - 2} C {xa} {TOP - 44}, {xb} {TOP - 44}, {xb} {TOP - 4}" '
                     f'fill="none" marker-end="url(#{"czArrowOn" if on else "czArrow"})"/>')
        tag = f"{label} · {fs.retries}×" if fs.retries else label
        parts.append(f'<text class="cz-flow-loop" x="{(xa + xb) / 2}" y="{TOP - 40}" text-anchor="middle">'
                     f'{html.escape(tag)}</text>')
    # nodes
    for i, n in enumerate(nodes):
        st = fs.nodes[n]
        title, role = ROLES.get(n, (n.replace("_", " ").title(), ""))
        x, color = xs[n], STATUS_COLORS[st.status]
        status_txt = {"waiting": "Waiting", "running": "Working…", "skipped": "Skipped",
                      "error": "Failed"}.get(st.status, _fmt_ms(st.ms) or "Done")
        if st.status == "done" and st.runs > 1:
            status_txt += f" · {st.runs} runs"
        parts.append(
            f'<g class="cz-node {st.status}" style="--c:{color}">'
            f'<title>{html.escape(title)}: {html.escape(role)}{" - " + html.escape(st.detail) if st.detail else ""}</title>'
            f'<rect x="{x}" y="{TOP}" width="{NODE_W}" height="{NODE_H}" rx="14"/>'
            f'<circle cx="{x + 18}" cy="{TOP + 20}" r="9"/>'
            f'<text class="n" x="{x + 18}" y="{TOP + 24}" text-anchor="middle">{i + 1}</text>'
            f'<text class="t" x="{x + 34}" y="{TOP + 25}">{html.escape(_clip(title, 15))}</text>'
            f'<text class="r" x="{x + 12}" y="{TOP + 46}">{html.escape(_clip(role, 24))}</text>'
            f'<text class="s" x="{x + 12}" y="{TOP + 66}">{html.escape(status_txt)}</text></g>')
    parts.append("</svg>")
    done = sum(s.status == "done" for s in fs.nodes.values())
    active = fs.active
    head = (f'<div class="cz-flow-head"><b>{html.escape(fs.spec.title)}</b>'
            f'<span>{"Now: " + html.escape(ROLES.get(active, (active,))[0]) if active else f"{done}/{len(nodes)} steps complete"}'
            f'{" · " + _fmt_ms(fs.total_ms) if fs.total_ms else ""}</span></div>')
    log_html = ""
    if not compact and fs.log:
        rows = []
        for ev in fs.log[-8:]:
            if ev.get("status") == "running":
                continue
            name = ROLES.get(ev["node"], (ev["node"],))[0]
            rows.append(f'<div class="cz-flow-row {html.escape(ev.get("status", ""))}"><b>{html.escape(name)}</b>'
                        f'<span>{html.escape(_clip(ev.get("detail", ""), 110))}</span>'
                        f'<em>{_fmt_ms(float(ev.get("ms") or 0))}</em></div>')
        if rows:
            log_html = '<div class="cz-flow-log">' + "".join(rows) + "</div>"
    return f'<div class="cz-flow">{head}<div class="cz-flow-scroll">{"".join(parts)}</div>{log_html}</div>'


FLOW_CSS = """
.cz-flow { border:1px solid var(--cz-border); border-radius:16px; padding:14px 16px 10px; margin:6px 0 16px;
  background:linear-gradient(180deg, rgba(139,124,255,.06), rgba(255,255,255,.015)); }
.cz-flow-head { display:flex; justify-content:space-between; align-items:baseline; gap:12px; margin-bottom:4px; }
.cz-flow-head b { color:var(--cz-ink); font-size:.9rem; letter-spacing:-.01em; }
.cz-flow-head span { color:var(--cz-muted); font-size:.8rem; font-variant-numeric:tabular-nums; }
.cz-flow-scroll { overflow-x:auto; }
.cz-flow-svg { width:100%; min-width:640px; height:auto; display:block; }
.cz-flow-svg text { font-family:Inter, system-ui, sans-serif; }
.cz-edge { stroke:#3b4459; stroke-width:2; }
.cz-edge.done { stroke:#4c5a78; }
.cz-edge.on { stroke:#8b7cff; stroke-dasharray:6 6; animation:czFlowDash .8s linear infinite; }
.cz-edge.loop { stroke-dasharray:4 5; }
.cz-flow-loop { fill:#8f9bb6; font-size:11px; }
@keyframes czFlowDash { to { stroke-dashoffset:-24; } }
.cz-node rect { fill:rgba(15,20,35,.92); stroke:var(--c); stroke-width:1.5; }
.cz-node circle { fill:var(--c); opacity:.9; }
.cz-node .n { fill:#070a13; font-size:10px; font-weight:700; }
.cz-node .t { fill:#eef1fa; font-size:13px; font-weight:650; }
.cz-node .r { fill:#8f9bb6; font-size:10.5px; }
.cz-node .s { fill:var(--c); font-size:11px; font-weight:600; font-variant-numeric:tabular-nums; }
.cz-node.waiting rect, .cz-node.skipped rect { stroke-dasharray:3 4; }
.cz-node.skipped { opacity:.55; }
.cz-node.running rect { stroke-width:2.5; filter:drop-shadow(0 0 10px rgba(139,124,255,.55));
  animation:czPulse 1.4s ease-in-out infinite; }
@keyframes czPulse { 50% { filter:drop-shadow(0 0 2px rgba(139,124,255,.15)); } }
.cz-flow-log { margin-top:8px; border-top:1px solid var(--cz-border); padding-top:6px; }
.cz-flow-row { display:grid; grid-template-columns:120px 1fr 70px; gap:10px; font-size:.8rem; padding:3px 0;
  color:var(--cz-text); }
.cz-flow-row b { color:var(--cz-ink); font-weight:600; }
.cz-flow-row em { color:var(--cz-muted); font-style:normal; text-align:right; font-variant-numeric:tabular-nums; }
.cz-flow-row.error b { color:#f87171; }
@media (prefers-reduced-motion: reduce) { .cz-edge.on, .cz-node.running rect { animation:none; } }
"""
