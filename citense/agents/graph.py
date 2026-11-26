"""Graph runtime for the agents: LangGraph when installed, a compatible built-in fallback otherwise.

The agents are written against LangGraph's ``StateGraph`` API (nodes that return partial
state updates, plain and conditional edges, ``START``/``END``). If ``langgraph`` is installed
it is used directly. If not, :class:`MiniStateGraph` implements the same subset so the app,
CLI and tests still run - and the graph definition doesn't change.
"""
from __future__ import annotations

from typing import Any, Callable, Optional

try:  # optional dependency
    from langgraph.graph import END, START, StateGraph  # type: ignore

    HAS_LANGGRAPH = True
except Exception:  # pragma: no cover - depends on environment
    HAS_LANGGRAPH = False
    START = "__start__"
    END = "__end__"
    StateGraph = None  # type: ignore


class GraphRecursionError(RuntimeError):
    pass


class _Compiled:
    def __init__(self, nodes, edges, conditional, entry):
        self.nodes, self.edges, self.conditional, self.entry = nodes, edges, conditional, entry

    def invoke(self, state: dict, config: Optional[dict] = None) -> dict:
        limit = int((config or {}).get("recursion_limit", 25))
        state = dict(state)
        current = self.entry
        steps = 0
        while current != END:
            steps += 1
            if steps > limit:
                raise GraphRecursionError(f"Recursion limit of {limit} reached without hitting END")
            update = self.nodes[current](state) or {}
            if not isinstance(update, dict):
                raise TypeError(f"Node '{current}' must return a dict, got {type(update).__name__}")
            state.update(update)
            if current in self.conditional:
                router, mapping = self.conditional[current]
                choice = router(state)
                current = mapping.get(choice, choice) if mapping else choice
            else:
                current = self.edges.get(current, END)
            if current != END and current not in self.nodes:
                raise KeyError(f"Unknown node '{current}'")
        return state


class MiniStateGraph:
    """Minimal subset of ``langgraph.graph.StateGraph`` (overwrite-merge semantics)."""

    def __init__(self, state_schema: Any = None):
        self.nodes: dict[str, Callable[[dict], dict]] = {}
        self.edges: dict[str, str] = {}
        self.conditional: dict[str, tuple[Callable[[dict], str], Optional[dict]]] = {}
        self.entry: Optional[str] = None

    def add_node(self, name: str, fn: Callable[[dict], dict]) -> None:
        if name in self.nodes:
            raise ValueError(f"Node '{name}' already exists")
        self.nodes[name] = fn

    def add_edge(self, src: str, dst: str) -> None:
        if src == START:
            self.entry = dst
        else:
            self.edges[src] = dst

    def add_conditional_edges(self, src: str, router: Callable[[dict], str], mapping: Optional[dict] = None) -> None:
        self.conditional[src] = (router, mapping)

    def set_entry_point(self, name: str) -> None:
        self.entry = name

    def compile(self) -> _Compiled:
        if not self.entry:
            raise ValueError("Graph has no entry point")
        return _Compiled(self.nodes, self.edges, self.conditional, self.entry)


def new_graph(state_schema: Any, prefer_langgraph: bool = True):
    """Return a LangGraph StateGraph when available (and preferred), else the built-in one."""
    if prefer_langgraph and HAS_LANGGRAPH:
        return StateGraph(state_schema), "langgraph"
    return MiniStateGraph(state_schema), "builtin"
