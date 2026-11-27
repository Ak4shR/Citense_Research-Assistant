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
    st.pressed.add("Load Demo Library")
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
    st.pressed.add("Add Text")
    assert run(PAGES["1_Library"]) == "done"
    assert any(d.title == "My pasted study" for d in app.documents())
    # delete flow with confirmation
    target = app.documents()[0].doc_id
    st.choices["Select a Paper"] = target
    st.pressed.add("Delete Paper")
    run(PAGES["1_Library"])
    st.pressed.add("Yes, Delete Permanently")
    run(PAGES["1_Library"])
    assert app.db.get_document(target) is None
    # re-index
    st.pressed.add("Rebuild Search Index")
    assert run(PAGES["1_Library"]) == "done"
    assert not st.errors


def test_library_upload_flow(seeded):
    st, run, app = seeded

    class Upload:
        name = "note.md"

        def getvalue(self):
            return b"# Uploaded Note About Retrieval\n\n## Results\nThe uploaded method reaches 55.5 EM on NQ today."

    st.choices["Papers"] = [Upload()]
    st.pressed.add("Add to Library")
    assert run(PAGES["1_Library"]) == "done"
    assert any(d.title.startswith("Uploaded Note") for d in app.documents())


def test_ask_page_streaming_and_non_streaming(seeded):
    st, run, app = seeded
    st.chat_value = "How much does cross-encoder reranking improve faithfulness?"
    assert run(PAGES["2_Ask"]) == "done"
    chat = st.session_state["chat"]
    assert len(chat) == 1 and chat[0]["answer"].citations
    assert any(k == "write_stream" for k, _ in st.rendered)
    st.choices["Stream Answer"] = False
    st.chat_value = "When is BM25 more robust than dense retrieval?"
    assert run(PAGES["2_Ask"]) == "done"
    assert len(st.session_state["chat"]) == 2
    # history re-render + example buttons + clear
    assert run(PAGES["2_Ask"]) == "done"
    st.pressed.add("Clear Chat")
    run(PAGES["2_Ask"])
    assert st.session_state["chat"] == []
    assert not st.errors


def test_compare_page_runs_agents(seeded):
    st, run, app = seeded
    assert run(PAGES["5_Compare"]) == "stopped"  # nothing compared yet -> ready state
    st.pressed.add("Compare Papers")
    assert run(PAGES["5_Compare"]) == "done"
    comps = st.session_state["comparisons"]
    comp = next(iter(comps.values()))
    assert len(comp.doc_ids) == 3 and len(comp.cells) == 18
    assert any("cz-matrix" in str(v) for k, v in st.rendered if k == "markdown")
    assert any("cz-legend" in str(v) for k, v in st.rendered if k == "markdown")
    assert any("cz-flow" in str(v) for k, v in st.rendered if k == "markdown"), "live agent view is drawn"
    st.choices["Only Rows Where Papers Differ in Coverage"] = True
    assert run(PAGES["5_Compare"]) == "done"  # re-render from session cache
    assert not st.errors, st.errors


def test_paper_report_page_generates_and_caches(seeded):
    st, run, app = seeded
    assert run(PAGES["8_Paper_report"]) == "stopped"  # no report yet
    st.pressed.add("Generate Report")
    assert run(PAGES["8_Paper_report"]) == "done"
    doc_id = st.session_state["report_doc"]
    assert app.cached_report(doc_id) is not None
    assert any("cz-paperhead" in str(v) for k, v in st.rendered if k == "markdown")
    st.rendered.clear()
    assert run(PAGES["8_Paper_report"]) == "done"  # opens from cache without regenerating
    assert any("Regenerate Report" in str(v) or k == "markdown" for k, v in st.rendered)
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
    st.choices.update({"Sources per Answer": 4, "Answer Length": "Detailed",
                       "When Evidence Is Weak": "Strong Evidence Only",
                       "Remove Unverified Statements": False})
    st.pressed.add("Save Preferences")
    assert run(PAGES["7_Settings"]) == "done"
    view = _app(st)
    assert view.settings.top_k == 4 and view.settings.max_tokens == 1600
    assert view.settings.min_rerank_score == 0.2 and view.settings.strict_mode is False
    import ui

    base = ui.base_app()
    assert base.settings.top_k != 4, "one person's preferences must not change the app for everyone"
    assert not base.settings.settings_file.exists(), "session preferences are not written to disk"
    import os

    assert not os.path.exists(os.environ["CITENSE_ENV_FILE"])  # preferences never touch credentials/.env
    rendered = " ".join(str(v) for _, v in st.rendered)
    assert str(base.settings.workspace) not in rendered, "never show server paths"
    st.pressed.add("Clear My Question History")
    assert run(PAGES["7_Settings"]) == "done"
    assert not st.errors, st.errors


def test_review_page_runs_agents(seeded):
    st, run, app = seeded
    assert run(PAGES["3_Review"]) == "done"
    st.choices["Review Topic"] = "hybrid retrieval and reranking"
    st.pressed.add("Write Review")
    assert run(PAGES["3_Review"]) == "done"
    review = st.session_state["last_review"]
    assert review.sections and review.report_markdown.startswith("# Literature review")
    assert app.list_reviews(), "review should be saved in the database"
    assert app.get_review(app.list_reviews()[0]["key"]).startswith("# Literature review")
    st.choices["Review Topic"] = "x"  # too short -> friendly error, no crash
    st.pressed.add("Write Review")
    run(PAGES["3_Review"])
    assert any("longer" in e or "topic" in e for e in st.errors)


def test_insights_page(seeded):
    st, run, app = seeded
    assert run(PAGES["4_Insights"]) == "done"
    ins = st.session_state["insights"]
    assert ins.topics and not ins.clusters.empty
    st.choices["Number of Themes (0 = Automatic)"] = 3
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
    st.pressed.update({"Delete Paper", "Rebuild Search Index"})
    n = len(app.documents())
    assert run(PAGES["1_Library"]) == "done"
    assert run(PAGES["7_Settings"]) == "done"
    assert len(app.documents()) == n and "confirm_delete" not in st.session_state
    assert not st.errors, st.errors


# ----------------------------------------------------------------------------- public (hosted) mode
@pytest.fixture
def public_env(ui_env, monkeypatch):
    monkeypatch.setenv("CITENSE_PUBLIC", "1")
    st, run = ui_env
    return st, run


def test_public_mode_gives_each_visitor_a_private_library(public_env):
    st, run = public_env
    assert run(APP / "Home.py") == "done"
    import ui

    base = ui.base_app()
    assert base.db.count_documents([""]) == 8, "the shared demo library is loaded automatically"
    view = _app(st)
    assert view.is_session and st.query_params["w"] == st.session_state["_sid"]

    class Upload:
        name = "mine.md"

        def getvalue(self):
            return b"# My Private Upload\n\n## Results\nOur private model reaches 42.4 BLEU on WMT in all runs."

    st.choices["Papers"] = [Upload()]
    st.pressed.add("Add to Library")
    assert run(PAGES["1_Library"]) == "done"
    mine = view.my_documents()
    assert [d.title for d in mine] == ["My Private Upload"]
    assert base.db.document_owner(mine[0].doc_id) == st.session_state["_sid"]
    # a second visitor (new session, no ?w=) does not see it
    st.session_state.clear()
    st.query_params.clear()
    other = _app(st)
    assert other.owner != view.owner and all(d.title != "My Private Upload" for d in other.documents())
    # coming back with the bookmarked address restores the library
    st.session_state.clear()
    st.query_params["w"] = view.owner
    assert [d.title for d in _app(st).my_documents()] == ["My Private Upload"]
    assert not st.errors, st.errors


def test_public_mode_hides_server_details_and_maintenance(public_env):
    st, run = public_env
    import ui

    for p in PAGES.values():
        assert run(p) in ("done", "stopped"), p.name
    text = " ".join(str(v) for _, v in st.rendered)
    base = ui.base_app()
    assert str(base.settings.workspace) not in text and "citense.db" not in text
    assert "citense configure" not in text, "visitors can't run CLI commands on the server"
    assert "Rebuild Search Index" not in text
    assert any("only when Citense runs on your own machine" in str(v) for _, v in st.rendered)  # Evaluate gated
    assert not st.errors, st.errors


def test_public_mode_rejects_bad_session_ids(public_env):
    st, run = public_env
    st.query_params["w"] = "../../etc/passwd"
    view = _app(st)
    assert view.owner != "../../etc/passwd" and len(view.owner) >= 16


def test_upload_limit_in_public_mode(public_env, monkeypatch):
    st, run = public_env
    run(APP / "Home.py")
    page_globals = {}
    view = _app(st)
    for i in range(15):
        view.ingest_text(f"## Results\nModel {i} reaches {i}.5 accuracy on bench{i} in all of our runs. " * 3,
                         title=f"Note {i}")

    class Upload:
        name = "one-too-many.md"

        def getvalue(self):
            return b"# One Too Many\n\n## Results\nThis should be rejected by the per-visitor limit today."

    st.choices["Papers"] = [Upload()]
    st.pressed.add("Add to Library")
    assert run(PAGES["1_Library"]) == "done"
    assert any("limit" in e for e in st.errors) and len(view.my_documents()) == 15
    assert page_globals == {}


def test_agent_activity_toggle_off_draws_no_flow(seeded):
    st, run, app = seeded
    st.choices["Show Agent Activity"] = False
    st.pressed.add("Generate Report")
    assert run(PAGES["8_Paper_report"]) == "done"
    live = [v for k, v in st.rendered if k == "markdown" and "cz-flow" in str(v) and "Working" in str(v)]
    assert not live
