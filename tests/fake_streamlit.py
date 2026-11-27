"""A minimal stand-in for ``streamlit`` (and ``plotly``) used to smoke-test page scripts.

It executes every page top to bottom, returns sensible widget defaults, lets a test
"press" buttons / type chat input, and records what was rendered. It does not check
layout, but it catches NameErrors, wrong arguments to our own code, broken data flow,
and exceptions in callbacks.
"""
from __future__ import annotations

import types
from typing import Any


class StopPage(Exception):
    pass


class RerunPage(Exception):
    pass


class SessionState(dict):
    def __getattr__(self, k):
        try:
            return self[k]
        except KeyError as e:
            raise AttributeError(k) from e

    def __setattr__(self, k, v):
        self[k] = v


class Ctx:
    """Returned by containers (columns, tabs, expander, sidebar...). Proxies widget calls."""

    def __init__(self, st):
        self._st = st

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __getattr__(self, name):
        return getattr(self._st, name)


class Progress:
    def progress(self, *a, **k):
        pass

    def empty(self):
        pass


class FakeStreamlit(types.ModuleType):
    def __init__(self):
        super().__init__("streamlit")
        self.session_state = SessionState()
        self.query_params: dict = {}
        self.pressed: set[str] = set()      # button labels to return True for
        self.chat_value: str | None = None
        self.choices: dict[str, Any] = {}   # widget label -> value override
        self.rendered: list[tuple[str, Any]] = []
        self.errors: list[str] = []
        self.sidebar = Ctx(self)
        self.column_config = types.SimpleNamespace(CheckboxColumn=lambda *a, **k: None,
                                                   NumberColumn=lambda *a, **k: None)
        self._cache: dict = {}

    # ---------------------------------------------------------------- output
    def _out(self, kind, *a, **k):
        self.rendered.append((kind, a[0] if a else None))

    def code(self, body, *a, **k):
        self.rendered.append(("code", body))

    def __getattr__(self, name):  # any other output function (markdown, write, caption, ...)
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a, **k: self._out(name, *a, **k)

    def error(self, *a, **k):
        self.errors.append(str(a[0]) if a else "")
        self._out("error", *a)

    def exception(self, e):
        self.errors.append(repr(e))

    def set_page_config(self, **k):
        pass

    def stop(self):
        raise StopPage()

    def rerun(self):
        raise RerunPage()

    # ---------------------------------------------------------------- caching
    def cache_resource(self, func=None, **kw):
        def deco(f):
            def wrapper(*a, **k):
                key = (f.__qualname__, a, tuple(sorted(k.items())))
                if key not in self._cache:
                    self._cache[key] = f(*a, **k)
                return self._cache[key]
            return wrapper
        return deco(func) if callable(func) else deco

    cache_resource.clear = lambda: None  # type: ignore[attr-defined]
    cache_data = cache_resource

    # ---------------------------------------------------------------- containers
    def columns(self, spec, **k):
        n = spec if isinstance(spec, int) else len(spec)
        return [Ctx(self) for _ in range(n)]

    def tabs(self, labels):
        return [Ctx(self) for _ in labels]

    def expander(self, *a, **k):
        return Ctx(self)

    container = popover = form = chat_message = status = expander

    def empty(self):
        return Ctx(self)

    def spinner(self, *a, **k):
        return Ctx(self)

    def progress(self, *a, **k):
        return Progress()

    # ---------------------------------------------------------------- widgets
    def _choice(self, label, default):
        return self.choices.get(label, default)

    def button(self, label, *a, **k):
        return label in self.pressed and not k.get("disabled", False)

    form_submit_button = button

    def download_button(self, *a, **k):
        return False

    def toggle(self, label, value=False, *a, **k):
        return self._choice(label, value)

    def checkbox(self, label, value=False, *a, **k):
        return self._choice(label, value)

    def selectbox(self, label, options, index=0, format_func=str, **k):
        options = list(options)
        for o in options:
            format_func(o)  # exercise the formatter
        if label in self.choices:
            return self.choices[label]
        return options[index] if options and index is not None else None

    def radio(self, label, options, index=0, **k):
        return self._choice(label, list(options)[index])

    def multiselect(self, label, options, default=None, format_func=str, **k):
        for o in options:
            format_func(o)
        return self._choice(label, list(default or []))

    def slider(self, label, min_value=None, max_value=None, value=None, *a, **k):
        return self._choice(label, value if value is not None else min_value)

    def select_slider(self, label, options=(), value=None, *a, **k):
        return self._choice(label, value if value is not None else list(options)[0])

    def number_input(self, label, min_value=None, max_value=None, value=None, *a, **k):
        return self._choice(label, value if value is not None else min_value)

    def text_input(self, label, value="", *a, **k):
        return self._choice(label, value)

    def text_area(self, label, value="", *a, **k):
        return self._choice(label, value)

    def file_uploader(self, label, *a, **k):
        return self._choice(label, None)

    def chat_input(self, *a, **k):
        v, self.chat_value = self.chat_value, None
        return v

    def feedback(self, *a, **k):
        return None

    def write_stream(self, gen):
        text = "".join(str(x) for x in gen)
        self._out("write_stream", text)
        return text


# ---------------------------------------------------------------- plotly stand-in
class FakeFig:
    def __init__(self, kind, *a, **k):
        self.kind, self.args, self.kwargs = kind, a, k
        self.traces = []

    def __getattr__(self, name):  # update_layout, update_traces, update_xaxes...
        return lambda *a, **k: self

    def add_trace(self, t):
        self.traces.append(t)
        return self


def make_plotly():
    plotly = types.ModuleType("plotly")
    px = types.ModuleType("plotly.express")
    go = types.ModuleType("plotly.graph_objects")
    for fn in ("imshow", "bar", "scatter", "line", "box", "histogram"):
        setattr(px, fn, (lambda kind: lambda *a, **k: FakeFig(kind, *a, **k))(fn))
    go.Scatter = lambda *a, **k: ("Scatter", k)
    go.Heatmap = lambda *a, **k: ("Heatmap", k)
    go.Figure = lambda *a, **k: FakeFig("figure")
    plotly.express, plotly.graph_objects = px, go
    return {"plotly": plotly, "plotly.express": px, "plotly.graph_objects": go}
