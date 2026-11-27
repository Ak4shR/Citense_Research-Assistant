"""Smoke-test every Streamlit page with a fake Streamlit runtime (see fake_streamlit.py).

When the real streamlit package is installed, an extra test also runs each page through
Streamlit's own headless AppTest harness.
"""
from __future__ import annotations

import runpy
import sys
from pathlib import Path

import pytest

from .fake_streamlit import FakeStreamlit, RerunPage, StopPage, make_plotly

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
PAGES = {p.stem: p for p in sorted((APP / "pages").glob("*.py"))}


@pytest.fixture
def ui_env(tmp_path, monkeypatch):
    """Point the app at a fresh offline workspace and install fake streamlit/plotly modules."""
    monkeypatch.setenv("CITENSE_WORKSPACE", str(tmp_path / "ui_ws"))
    monkeypatch.setenv("CITENSE_EMBEDDING_MODEL", "hashing")
    monkeypatch.setenv("CITENSE_RERANKER_MODEL", "lexical")
    monkeypatch.setenv("CITENSE_LLM_PROVIDER", "extractive")
    monkeypatch.setenv("CITENSE_ENV_FILE", str(tmp_path / "test.env"))
    st = FakeStreamlit()
    monkeypatch.setitem(sys.modules, "streamlit", st)
    for name, mod in make_plotly().items():
        monkeypatch.setitem(sys.modules, name, mod)
    monkeypatch.syspath_prepend(str(APP))
    sys.modules.pop("ui", None)

    def run(path: Path, max_reruns: int = 3):
        for _ in range(max_reruns):
            try:
                runpy.run_path(str(path), run_name="__main__")
                return "done"
            except StopPage:
                return "stopped"
            except RerunPage:
                st.pressed.clear()
                continue
        return "rerun-loop"

    yield st, run
    sys.modules.pop("ui", None)


def _app(st):
    import ui  # the fake-cached singleton

    return ui.get_app()


def test_home_empty_then_load_demo(ui_env):
    st, run = ui_env
    assert run(APP / "Home.py") == "done"
    assert any(k == "markdown" and "Your library is empty" in str(v) for k, v in st.rendered)  # empty state
    st.pressed.add("Load demo library")
    assert run(APP / "Home.py") == "done"
    assert _app(st).db.stats()["documents"] == 8
    assert not st.errors


def test_all_pages_render_on_empty_library(ui_env):
    st, run = ui_env
    for name, path in PAGES.items():
        assert run(path) in ("done", "stopped"), name
    assert not st.errors


@pytest.fixture
def seeded(ui_env):
    st, run = ui_env
    app = _app(st)
    app.ingest_samples()
    return st, run, app


def test_library_page_tabs(seeded):
    st, run, app = seeded
    assert run(PAGES["1_Library"]) == "done"
    # paste-text flow
    st.choices.update({"Title": "My pasted study", "Text":
                       "## Results\n" + "Our approach reaches 66.6 F1 on QASPER in every run we tried. " * 4})
    st.pressed.add("Add text")
    assert run(PAGES["1_Library"]) == "done"
    assert any(d.title == "My pasted study" for d in app.documents())
    # delete flow with confirmation
    target = app.documents()[0].doc_id
    st.choices["Select a paper"] = target
    st.pressed.add("Delete paper")
    run(PAGES["1_Library"])
    st.pressed.add("Yes, delete permanently")
    run(PAGES["1_Library"])
    assert app.db.get_document(target) is None
    # re-index
    st.pressed.add("Rebuild search index")
    assert run(PAGES["1_Library"]) == "done"
    assert not st.errors


def test_library_upload_flow(seeded):
    st, run, app = seeded

    class Upload:
        name = "note.md"

        def getvalue(self):
            return b"# Uploaded Note About Retrieval\n\n## Results\nThe uploaded method reaches 55.5 EM on NQ today."

    st.choices["Papers"] = [Upload()]
    st.pressed.add("Add to library")
    assert run(PAGES["1_Library"]) == "done"
    assert any(d.title.startswith("Uploaded Note") for d in app.documents())


def test_ask_page_streaming_and_non_streaming(seeded):
    st, run, app = seeded
    st.chat_value = "How much does cross-encoder reranking improve faithfulness?"
    assert run(PAGES["2_Ask"]) == "done"
    chat = st.session_state["chat"]
    assert len(chat) == 1 and chat[0]["answer"].citations
    assert any(k == "write_stream" for k, _ in st.rendered)
    st.choices["Stream answer"] = False
    st.chat_value = "When is BM25 more robust than dense retrieval?"
    assert run(PAGES["2_Ask"]) == "done"
    assert len(st.session_state["chat"]) == 2
    # history re-render + example buttons + clear
    assert run(PAGES["2_Ask"]) == "done"
    st.pressed.add("Clear chat")
    run(PAGES["2_Ask"])
    assert st.session_state["chat"] == []
    assert not st.errors


def test_compare_page_runs_agents(seeded):
    st, run, app = seeded
    assert run(PAGES["5_Compare"]) == "stopped"  # nothing compared yet -> ready state
    st.pressed.add("Compare papers")
    assert run(PAGES["5_Compare"]) == "done"
    comps = st.session_state["comparisons"]
    comp = next(iter(comps.values()))
    assert len(comp.doc_ids) == 3 and len(comp.cells) == 18
    assert any("cz-matrix" in str(v) for k, v in st.rendered if k == "markdown")
    st.choices["Measure"] = comp.results[0]["metric"] if comp.results else None
    assert run(PAGES["5_Compare"]) == "done"  # re-render from session cache
    assert not st.errors, st.errors


def test_paper_report_page_generates_and_caches(seeded):
    st, run, app = seeded
    assert run(PAGES["8_Paper_report"]) == "stopped"  # no report yet
    st.pressed.add("Generate report")
    assert run(PAGES["8_Paper_report"]) == "done"
    doc_id = st.session_state["report_doc"]
    assert app.cached_report(doc_id) is not None
    assert any("cz-paperhead" in str(v) for k, v in st.rendered if k == "markdown")
    st.rendered.clear()
    assert run(PAGES["8_Paper_report"]) == "done"  # opens from cache without regenerating
    assert any("Regenerate report" in str(v) or k == "markdown" for k, v in st.rendered)
    assert not st.errors, st.errors


def test_evaluate_page_flows(seeded):
    st, run, app = seeded
    st.pressed.add("Load sample set")
    assert run(PAGES["6_Evaluate"]) == "done"
    assert len(st.session_state["eval_set"]) == 16
    st.pressed.update({"Run retrieval evaluation", "Run answer evaluation"})
    assert run(PAGES["6_Evaluate"]) == "done"
    summary, per_q, k = st.session_state["ret_eval"]
    assert len(summary) == 4
    s, df = st.session_state["ans_eval"]
    assert s["faithfulness"] > 0.9
    st.choices["Source"] = "Generate from my library"
    st.pressed.add("Generate")
    assert run(PAGES["6_Evaluate"]) == "done"
    assert st.session_state["eval_set"][0].qid.startswith("syn-")
    assert not st.errors


def test_settings_page_save(seeded):
    st, run, app = seeded
    assert run(PAGES["7_Settings"]) == "done"
    assert any(k == "code" and v == "citense configure" for k, v in st.rendered)  # not connected -> how to fix
    st.choices.update({"Sources per answer": 4, "Answer length": "Detailed",
                       "When evidence is weak": "Only answer with strong evidence",
                       "Remove statements that can't be verified": False})
    st.pressed.add("Save preferences")
    assert run(PAGES["7_Settings"]) == "done"
    assert app.settings.top_k == 4 and app.settings.max_tokens == 1600
    assert app.settings.min_rerank_score == 0.2 and app.settings.strict_mode is False
    import os

    assert not os.path.exists(os.environ["CITENSE_ENV_FILE"])  # preferences never touch credentials/.env
    st.pressed.add("Clear question history")
    assert run(PAGES["7_Settings"]) == "done"
    assert not st.errors, st.errors


def test_review_page_runs_agents(seeded):
    st, run, app = seeded
    assert run(PAGES["3_Review"]) == "done"
    st.choices["Review topic"] = "hybrid retrieval and reranking"
    st.pressed.add("Write review")
    assert run(PAGES["3_Review"]) == "done"
    review = st.session_state["last_review"]
    assert review.sections and review.report_markdown.startswith("# Literature review")
    assert app.list_reviews(), "review should be saved to the workspace"
    st.choices["Review topic"] = "x"  # too short -> friendly error, no crash
    st.pressed.add("Write review")
    run(PAGES["3_Review"])
    assert any("longer" in e or "topic" in e for e in st.errors)


def test_insights_page(seeded):
    st, run, app = seeded
    assert run(PAGES["4_Insights"]) == "done"
    ins = st.session_state["insights"]
    assert ins.topics and not ins.clusters.empty
    st.choices["Number of themes (0 = automatic)"] = 3
    assert run(PAGES["4_Insights"]) == "done"
    assert len(st.session_state["insights"].topics) == 3
    assert not st.errors


def test_pages_with_real_streamlit_apptest(tmp_path, monkeypatch):
    """Runs only where streamlit is installed (e.g. after setup.bat)."""
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("CITENSE_WORKSPACE", str(tmp_path / "real_ws"))
    monkeypatch.setenv("CITENSE_EMBEDDING_MODEL", "hashing")
    monkeypatch.setenv("CITENSE_RERANKER_MODEL", "lexical")
    monkeypatch.setenv("CITENSE_LLM_PROVIDER", "extractive")
    monkeypatch.chdir(APP)
    monkeypatch.syspath_prepend(str(APP))
    at = AppTest.from_file(str(APP / "Home.py"), default_timeout=120).run()
    assert not at.exception
    at.button[0].click().run()  # load demo library
    assert not at.exception
    for path in PAGES.values():
        page = AppTest.from_file(str(path), default_timeout=120).run()
        assert not page.exception, f"{path.name}: {page.exception}"


def test_demo_mode_hides_destructive_actions(seeded, monkeypatch):
    st, run, app = seeded
    monkeypatch.setenv("CITENSE_DEMO_MODE", "1")
    st.choices["Paper"] = app.documents()[0].doc_id
    st.pressed.update({"Delete paper", "Rebuild search index", "Clear question history"})
    n = len(app.documents())
    assert run(PAGES["1_Library"]) == "done"
    assert run(PAGES["7_Settings"]) == "done"
    assert len(app.documents()) == n and "confirm_delete" not in st.session_state
    assert not st.errors, st.errors
