"""Lightweight tracing: every question becomes a tree of timed spans
(retrieve -> rerank -> generate -> guardrails) written to ``workspace/traces/*.jsonl``.

If the ``langsmith`` package is installed and ``LANGSMITH_TRACING=true`` plus
``LANGSMITH_API_KEY`` are set, the same spans are mirrored to LangSmith so you can inspect
runs in the LangSmith web UI. Tracing failures never break the app.
"""
from __future__ import annotations

import contextvars
import json
import logging
import os
import time
import uuid
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

log = logging.getLogger(__name__)

_current: contextvars.ContextVar[Optional["Span"]] = contextvars.ContextVar("citense_span", default=None)


def langsmith_enabled() -> bool:
    flag = os.environ.get("LANGSMITH_TRACING", os.environ.get("LANGCHAIN_TRACING_V2", "")).lower()
    if flag not in ("1", "true", "yes"):
        return False
    if not (os.environ.get("LANGSMITH_API_KEY") or os.environ.get("LANGCHAIN_API_KEY")):
        return False
    try:
        import langsmith  # noqa: F401
    except ImportError:
        return False
    return True


def _safe(obj: Any, limit: int = 4000) -> Any:
    """Make inputs/outputs JSON-serialisable and bounded in size."""
    try:
        if hasattr(obj, "model_dump"):
            obj = obj.model_dump(mode="json")
        s = json.dumps(obj, default=str)
        if len(s) > limit:
            return {"_truncated": s[:limit]}
        return json.loads(s)
    except Exception:
        return str(obj)[:limit]


@dataclass
class Span:
    name: str
    run_type: str = "chain"
    inputs: Any = None
    outputs: Any = None
    error: Optional[str] = None
    span_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    start: float = field(default_factory=time.perf_counter)
    duration_ms: float = 0.0
    children: list["Span"] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name, "run_type": self.run_type, "span_id": self.span_id,
            "duration_ms": round(self.duration_ms, 2), "inputs": _safe(self.inputs),
            "outputs": _safe(self.outputs), "error": self.error, "metadata": _safe(self.metadata),
            "children": [c.to_dict() for c in self.children],
        }


class Tracer:
    def __init__(self, trace_dir: Path | str, enabled: bool = True, project: str = "citense"):
        self.trace_dir = Path(trace_dir)
        self.enabled = enabled
        self.project = project
        self.use_langsmith = enabled and langsmith_enabled()

    @contextmanager
    def span(self, name: str, run_type: str = "chain", inputs: Any = None, **metadata: Any) -> Iterator[Span]:
        sp = Span(name=name, run_type=run_type, inputs=inputs, metadata=metadata)
        parent = _current.get()
        if parent is not None:
            parent.children.append(sp)
        token = _current.set(sp)
        with ExitStack() as stack:
            ls_run = None
            if self.use_langsmith:
                try:
                    import langsmith

                    ls_run = stack.enter_context(langsmith.trace(
                        name=name, run_type=run_type, inputs=_safe(inputs) if isinstance(_safe(inputs), dict)
                        else {"input": _safe(inputs)}, project_name=self.project, metadata=metadata))
                except Exception as e:  # pragma: no cover - network/SDK specific
                    log.debug("LangSmith tracing disabled: %s", e)
                    self.use_langsmith = False
            try:
                yield sp
            except Exception as e:
                sp.error = f"{type(e).__name__}: {e}"
                raise
            finally:
                sp.duration_ms = (time.perf_counter() - sp.start) * 1000
                _current.reset(token)
                if ls_run is not None:
                    try:
                        out = _safe(sp.outputs)
                        ls_run.end(outputs=out if isinstance(out, dict) else {"output": out}, error=sp.error)
                    except Exception:  # pragma: no cover
                        pass
                if parent is None and self.enabled:
                    self._write(sp)

    def _write(self, root: Span) -> None:
        try:
            self.trace_dir.mkdir(parents=True, exist_ok=True)
            day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            rec = {"trace_id": root.span_id, "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                   **root.to_dict()}
            with open(self.trace_dir / f"{day}.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(rec) + "\n")
        except Exception as e:  # pragma: no cover
            log.warning("Could not write trace: %s", e)

    def list_traces(self, limit: int = 50) -> list[dict[str, Any]]:
        if not self.trace_dir.exists():
            return []
        out: list[dict[str, Any]] = []
        for f in sorted(self.trace_dir.glob("*.jsonl"), reverse=True):
            lines = f.read_text(encoding="utf-8").splitlines()
            for line in reversed(lines):
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
                if len(out) >= limit:
                    return out
        return out


def current_span() -> Optional[Span]:
    return _current.get()
