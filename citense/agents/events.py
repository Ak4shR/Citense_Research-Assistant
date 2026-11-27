"""Live agent activity: every graph node is wrapped so a UI can draw which agent is working right now.

Events are plain dicts, e.g. ``{"node": "retriever", "status": "running", "round": 2}`` and
``{"node": "retriever", "status": "done", "ms": 812.4, "detail": "round 2: 3 section(s), 18 passages"}``.
A failing callback never breaks a run.
"""
from __future__ import annotations

import time
from typing import Any, Callable, Optional

EventSink = Optional[Callable[[dict], None]]


def emit(sink: EventSink, event: dict) -> None:
    if sink is None:
        return
    try:
        sink(event)
    except Exception:  # a UI callback must never break the agents
        pass


def observed(owner: Any, name: str, fn: Callable[[dict], dict]) -> Callable[[dict], dict]:
    """Wrap a graph node so it reports start / finish / failure to ``owner.on_event`` (looked up at call time)."""

    def node(state: dict) -> dict:
        sink = getattr(owner, "on_event", None)
        t0 = time.perf_counter()
        emit(sink, {"node": name, "status": "running", "round": int(state.get("round", 0) or 0) + (name == "retriever")})
        try:
            out = fn(state)
        except Exception as e:
            emit(sink, {"node": name, "status": "error", "detail": str(e)[:240],
                        "ms": round((time.perf_counter() - t0) * 1000, 1)})
            raise
        steps = out.get("steps") if isinstance(out, dict) else None
        detail = steps[-1].detail if steps else ""
        emit(sink, {"node": name, "status": "done", "detail": detail,
                    "ms": round((time.perf_counter() - t0) * 1000, 1)})
        return out

    node.__name__ = name
    return node
