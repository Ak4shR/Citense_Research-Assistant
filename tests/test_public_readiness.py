"""Deployment readiness: fair-use limits, shared caches, incremental indexing and their UI behaviour."""
from __future__ import annotations

import threading
import time

import pytest

from citense.limits import Guard, JobGate, LimitError, RateLimiter, TTLCache

from .conftest import FakeLLM, make_settings
from .test_ui_smoke import ui_env  # noqa: F401  (fixture)


# ----------------------------------------------------------------------------- building blocks
def test_rate_limiter_sliding_window():
    rl = RateLimiter({"question": (3, 60)})
    for _ in range(3):
        rl.check("alice", "question", now=100)
    with pytest.raises(LimitError, match="limit of 3 questions per hour") as e:
        rl.check("alice", "question", now=110)
    assert 49 <= e.value.retry_after <= 50
    rl.check("bob", "question", now=110)  # other visitors are unaffected
    rl.check("alice", "question", now=161)  # window has moved on
    assert rl.remaining("alice", "question", now=161) == 2 and rl.remaining("bob", "question", now=161) == 2
    rl.check("", "question")  # no visitor id (CLI) = unlimited
    RateLimiter({"question": (0, 60)}).check("x", "question")  # 0 = unlimited


def test_rate_limiter_prunes_idle_visitors():
    rl = RateLimiter({"question": (5, 10)}, max_keys=50)
    for i in range(200):
        rl.check(f"v{i}", "question", now=i)
    assert len(rl._hits) <= 60


def test_job_gate_caps_concurrency_and_rejects_when_full():
    gate = JobGate(2, wait_s=0.2)
    peak, active, lock = [0], [0], threading.Lock()
    errors = []

    def job():
        try:
            with gate.slot():
                with lock:
                    active[0] += 1
                    peak[0] = max(peak[0], active[0])
                time.sleep(0.4)
                with lock:
                    active[0] -= 1
        except LimitError as e:
            errors.append(e)

    threads = [threading.Thread(target=job) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak[0] == 2 and len(errors) == 3 and gate.rejected == 3 and gate.running == 0
    assert "busy" in str(errors[0])


def test_ttl_cache_lru_and_expiry():
    c = TTLCache(max_items=2, ttl_s=60)
    c.put("a", 1)
    c.put("b", 2)
    assert c.get("a") == 1
    c.put("c", 3)  # evicts the least recently used ("b")
    assert c.get("b") is None and c.get("c") == 3 and len(c) == 2
    c.ttl_s = -1
    c.put("d", 4)
    assert c.get("d") is None
    assert c.hits == 2 and c.misses >= 2


# ----------------------------------------------------------------------------- service behaviour
@pytest.fixture
def app(tmp_path):
    from citense.service import Citense

    a = Citense(make_settings(tmp_path / "ws"), llm=FakeLLM())
    a.ingest_samples()
    return a


def test_visitors_are_rate_limited_but_local_use_is_not(app):
    app.guard.rates = RateLimiter({"question": (2, 3600), "job": (1, 3600), "import": (1, 3600)})
    v = app.for_session("visitor-aaaa-0001")
    v.ask("What is HyRAG?", log_history=False)
    v.ask("What is reranking?", log_history=False)
    with pytest.raises(LimitError):
        v.ask("Third question?")
    with pytest.raises(LimitError):
        list(v.ask_stream("Fourth question?"))
    doc = app.documents()[0].doc_id
    v.paper_report(doc)
    with pytest.raises(LimitError):
        v.paper_report(app.documents()[1].doc_id)
    assert v.paper_report(doc).sections, "opening an existing report is free"
    for _ in range(4):  # the CLI / a personal local copy is never limited
        app.ask("What is HyRAG?", log_history=False)
    app.with_preferences({"top_k": 3}).ask("What is HyRAG?", log_history=False)


def test_identical_questions_on_the_shared_library_reuse_one_answer(app):
    llm = app.llm
    a, b = app.for_session("visitor-aaaa-0001"), app.for_session("visitor-bbbb-0002")
    first = a.ask("Does cross-encoder reranking improve faithfulness?")
    calls = len(llm.calls)
    second = b.ask("  does CROSS-encoder reranking improve   faithfulness? ")
    assert len(llm.calls) == calls, "second visitor got the cached answer"
    assert second.answer == first.answer
    streamed = list(b.ask_stream("Does cross-encoder reranking improve faithfulness?"))
    assert streamed[-1].answer == first.answer and len(llm.calls) == calls
    assert len(b.history()) == 2 and len(a.history()) == 1, "history is still per visitor"
    # different preferences, a conversation, or private uploads are never shared
    c = app.for_session("visitor-cccc-0003", {"top_k": 3})
    c.ask("Does cross-encoder reranking improve faithfulness?")
    assert len(llm.calls) > calls
    calls = len(llm.calls)
    b.ask("Does cross-encoder reranking improve faithfulness?", history=[("Hi", "Hello")])
    assert len(llm.calls) > calls
    b.ingest_text("## Results\nOur private reranker reaches 99.1 faithfulness in every run we did. " * 3, title="Mine")
    calls = len(llm.calls)
    b.ask("Does cross-encoder reranking improve faithfulness?")
    assert len(llm.calls) > calls, "scope now includes a private paper: no sharing"


def test_comparisons_of_shared_papers_are_saved_and_reused(app):
    ids = [d.doc_id for d in app.documents()[:2]]
    v1, v2 = app.for_session("visitor-aaaa-0001"), app.for_session("visitor-bbbb-0002")
    first = v1.compare_papers(ids)
    calls = len(app.llm.calls)
    again = v2.compare_papers(list(reversed(ids)))
    assert len(app.llm.calls) == calls and again.summary == first.summary
    fresh = v2.compare_papers(ids, refresh=True)
    assert len(app.llm.calls) > calls and set(fresh.doc_ids) == set(ids)
    mine, _ = v1.ingest_text("## Results\nPrivate result of 12.5 accuracy measured on our benchmark set. " * 3,
                             title="Private")
    assert v1._comparison_key([ids[0], mine.doc_id]) is None, "never cache comparisons with private papers"


def test_incremental_index_sync_matches_a_full_rebuild(app):
    v = app.for_session("visitor-aaaa-0001")
    docs = [v.ingest_text(f"## Results\nMethod {i} reaches {i}1.5 accuracy on benchmark {i} in every run. " * 4,
                          title=f"Paper {i}")[0] for i in range(3)]
    v.delete_document(docs[1].doc_id)
    inc = sorted(c.chunk_id for c in app.retriever.chunks)
    inc_vecs = {c.chunk_id: app.retriever._vecs[i].copy() for i, c in enumerate(app.retriever.chunks)}
    app.retriever.refresh()
    full = sorted(c.chunk_id for c in app.retriever.chunks)
    assert inc == full
    for i, c in enumerate(app.retriever.chunks):
        assert (inc_vecs[c.chunk_id] == app.retriever._vecs[i]).all()
    hits = app.retriever.retrieve("Method 2 accuracy on benchmark 2", doc_ids=v.visible_doc_ids())
    assert any(h.chunk.doc_id == docs[2].doc_id for h in hits.chunks)
    assert all(h.chunk.doc_id != docs[1].doc_id for h in hits.chunks), "deleted paper left the index"
    assert app.retriever.sync() == {"added": 0, "removed": 0, "full": False}


def test_guard_stats():
    g = Guard()
    assert set(g.stats()) >= {"jobs_running", "questions_waiting", "answer_cache"}


# ----------------------------------------------------------------------------- UI
def test_ui_add_by_link_and_about_page(ui_env, monkeypatch):
    from .test_ui_smoke import APP, PAGES, _app

    st, run = ui_env
    monkeypatch.setenv("CITENSE_PUBLIC", "1")
    assert run(APP / "Home.py") == "done"
    view = _app(st)
    seen = {}

    def fake_import(text, limit=10, progress=None):
        seen["text"] = text
        return [{"ref": "1706.03762", "status": "added", "title": "Attention Is All You Need", "doc_id": "x",
                 "error": ""}, {"ref": "9999.99999", "status": "not_found", "title": "", "doc_id": "",
                                "error": "No arXiv paper with this id"}]

    monkeypatch.setattr(type(view), "import_arxiv_links", lambda self, *a, **k: fake_import(*a, **k))
    st.choices["arXiv Links or IDs"] = "https://arxiv.org/abs/1706.03762\narXiv:9999.99999"
    st.pressed.add("Add Papers")
    assert run(PAGES["1_Library"]) == "done"
    assert "1706.03762" in seen["text"]
    assert any("No arXiv paper with this id" in e for e in st.errors)

    st.errors.clear()
    assert run(PAGES["9_About"]) == "done"
    text = " ".join(str(v) for _, v in st.rendered)
    assert "deleted automatically" in text and "questions and run up to" in text
    assert "Source code" in text and not st.errors


def test_ui_rate_limit_shows_a_friendly_message(ui_env, monkeypatch):
    from .test_ui_smoke import APP, PAGES, _app

    st, run = ui_env
    monkeypatch.setenv("CITENSE_PUBLIC", "1")
    run(APP / "Home.py")
    view = _app(st)
    view.guard.rates = RateLimiter({"question": (0, 3600), "job": (1, 3600), "import": (1, 3600)})
    view.guard.rates.check(view.owner, "question")

    def limited(*a, **k):
        raise LimitError("You've reached the limit of 40 questions per hour on this public demo.", 60)

    monkeypatch.setattr(type(view), "ask_stream", limited)
    st.chat_value = "What is HyRAG?"
    st.choices["Stream Answer"] = True
    assert run(PAGES["2_Ask"]) in ("done", "stopped")
    assert not st.errors, st.errors
    assert any("limit of 40 questions" in str(v) for k, v in st.rendered if k == "warning")


def test_concurrent_requests_for_one_report_run_it_once(app):
    """Twenty visitors opening the same new report at the same moment must trigger one agent run, not twenty."""
    from concurrent.futures import ThreadPoolExecutor

    from citense.agents import paper_intel

    runs = []
    real = paper_intel.PaperReportAgents.run

    def counted(self, doc_id):
        runs.append(doc_id)
        time.sleep(0.3)
        return real(self, doc_id)

    paper_intel.PaperReportAgents.run = counted
    try:
        doc = app.documents()[0].doc_id
        views = [app.for_session(f"visitor-{i:04d}-xxxxxxxx") for i in range(20)]
        with ThreadPoolExecutor(20) as pool:
            reports = list(pool.map(lambda v: v.paper_report(doc), views))
    finally:
        paper_intel.PaperReportAgents.run = real
    assert runs == [doc] and len({r.title for r in reports}) == 1
    assert len(app.guard.flight) == 0, "no leaked locks"


def test_loadtest_script_runs_clean(tmp_path):
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parent.parent / "scripts" / "loadtest.py"
    spec = importlib.util.spec_from_file_location("loadtest", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = tmp_path / "r.json"
    code = mod.main(["--users", "8", "--duration", "3", "--llm-latency", "0.05", "--think", "0.01", "0.05",
                     "--json", str(out)])
    import json

    report = json.loads(out.read_text())
    assert code == 0 and report["errors"] == 0 and report["throughput_per_s"] > 0
    assert set(report["actions"]) >= {"ask", "browse"}


def test_job_gate_rejects_overflow_immediately():
    gate = JobGate(1, wait_s=5, max_waiting=1)
    started = threading.Event()
    release = threading.Event()

    def holder():
        with gate.slot():
            started.set()
            release.wait(2)

    def waiter():
        try:
            with gate.slot():
                pass
        except LimitError:
            pass

    t1 = threading.Thread(target=holder)
    t1.start()
    started.wait(1)
    t2 = threading.Thread(target=waiter)
    t2.start()
    time.sleep(0.1)
    t0 = time.perf_counter()
    with pytest.raises(LimitError, match="very busy"):
        with gate.slot():
            pass
    assert time.perf_counter() - t0 < 0.5, "overflow is told immediately instead of waiting"
    release.set()
    t1.join()
    t2.join()


def test_half_written_upload_is_not_indexed_until_complete(app):
    """Regression: another visitor's index update must not mark a paper that is still being written as indexed."""
    from citense.schemas import Chunk, Document

    app.retriever.embed_missing = lambda *a, **k: 0  # pretend the other upload hasn't embedded its chunks yet
    app.db.upsert_document(Document(doc_id="half", title="Half written"), owner="v1")
    assert app.retriever.sync()["added"] == 0
    app.db.replace_chunks("half", [Chunk(chunk_id="half:0", doc_id="half", index=0, text="zeta method results " * 5)])
    assert app.retriever.sync()["added"] == 0, "chunks without vectors are not indexed yet"
    del app.retriever.embed_missing  # back to the real method
    assert app.retriever.sync()["added"] == 1
    assert any(c.doc_id == "half" for c in app.retriever.chunks)


def test_many_simultaneous_uploads_all_become_searchable(app):
    from concurrent.futures import ThreadPoolExecutor

    views = [app.for_session(f"uploader-{i:03d}-xxxxxxxx") for i in range(8)]

    def upload(i):
        v = views[i]
        return [v.ingest_text(f"## Results\\nUploader {i} model {j} reaches {i}{j}.5 accuracy on bench {i}{j}. " * 4,
                              title=f"U{i}-{j}")[0].doc_id for j in range(3)]

    with ThreadPoolExecutor(8) as pool:
        ids = [d for batch in pool.map(upload, range(8)) for d in batch]
    indexed = {c.doc_id for c in app.retriever.chunks}
    assert set(ids) <= indexed, set(ids) - indexed
    import numpy as np

    assert not np.any(np.all(app.retriever._vecs == 0, axis=1)), "no zero vectors in the index"


def test_saved_results_are_redone_after_upgrades_or_when_ai_is_connected(app):
    doc = app.documents()[0].doc_id
    first = app.paper_report(doc)
    calls = len(app.llm.calls)
    assert app.paper_report(doc).created_at == first.created_at and len(app.llm.calls) == calls
    app.RESULTS_VERSION = "999"  # a newer Citense
    assert app.cached_report(doc) is None
    app.paper_report(doc)
    assert len(app.llm.calls) > calls
    from citense.llm.clients import ExtractiveClient

    app.llm = ExtractiveClient()  # a different AI setup (e.g. key removed) never reuses AI-written copies
    assert app.cached_report(doc) is None


def test_streamlit_secrets_are_read_forgivingly(ui_env, monkeypatch):
    import ui

    for k in ("CITENSE_LLM_API_KEY", "CITENSE_LLM_ACCOUNT_ID", "CITENSE_PUBLIC", "CITENSE_DATABASE_URL",
              "CITENSE_GROQ_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    ui.st.secrets = {"citense_llm_api_key": "  tok  ", "CITENSE_PUBLIC": 1, "empty": "",
                     "citense": {"CITENSE_LLM_ACCOUNT_ID": '"acc123"', "citense-groq-api-key": "g"},
                     "CITENSE_DATABASE_URL": "postgresql://u:p@h/db"}
    found = ui._secrets_to_env()
    import os

    assert os.environ["CITENSE_LLM_API_KEY"] == "tok" and os.environ["CITENSE_LLM_ACCOUNT_ID"] == "acc123"
    assert os.environ["CITENSE_PUBLIC"] == "1" and os.environ["CITENSE_GROQ_API_KEY"] == "g"
    assert "EMPTY" not in found and set(found) >= {"CITENSE_LLM_API_KEY", "CITENSE_DATABASE_URL"}
    for k in found:
        os.environ.pop(k, None)
