"""Storage backends (SQLite always; Postgres when CITENSE_TEST_DATABASE_URL points at a scratch database) and the
per-visitor model used by the public web app: private temporary uploads, shared read-only library, expiry."""
from __future__ import annotations

import os
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from citense.schemas import Chunk, Document, GroundedAnswer, PaperExtraction, ResultRecord
from citense.store.database import Database, expiry_from_now, is_database_url, redact_url

from .conftest import FakeLLM, make_settings

PG_URL = os.environ.get("CITENSE_TEST_DATABASE_URL", "")


def _wipe_pg(url: str) -> None:
    db = Database(url)
    with db.connect() as con:
        for t in ("qa_history", "artifacts", "extractions", "files", "embeddings", "chunks", "documents"):
            con.execute(f"DELETE FROM {t}")
    db.close()


@pytest.fixture(params=["sqlite", "postgres"])
def db(request, tmp_path):
    if request.param == "sqlite":
        yield Database(tmp_path / "t.db")
        return
    if not PG_URL:
        pytest.skip("set CITENSE_TEST_DATABASE_URL to test the Postgres backend")
    pytest.importorskip("psycopg")
    _wipe_pg(PG_URL)
    d = Database(PG_URL)
    yield d
    d.close()
    _wipe_pg(PG_URL)


def _doc(i: int, **kw) -> Document:
    return Document(doc_id=f"d{i}", title=f"Paper {i}", year=2020 + i, n_pages=3, **kw)


def _chunks(doc_id: str, n: int = 3) -> list[Chunk]:
    return [Chunk(chunk_id=f"{doc_id}-c{j}", doc_id=doc_id, index=j, text=f"text {j} of {doc_id}", page=j + 1)
            for j in range(n)]


def test_documents_chunks_embeddings_roundtrip(db):
    db.upsert_document(_doc(1), full_text="page one\fpage two")
    db.replace_chunks("d1", _chunks("d1"))
    assert db.get_document("d1").title == "Paper 1" and db.get_full_text("d1") == "page one\fpage two"
    assert [c.index for c in db.list_chunks("d1")] == [0, 1, 2]
    assert len(db.chunks_missing_embeddings("m")) == 3
    vecs = np.arange(12, dtype=np.float32).reshape(3, 4)
    db.save_embeddings([c.chunk_id for c in db.list_chunks("d1")], vecs, "m")
    db.save_embeddings(["d1-c0"], vecs[:1] + 100, "m")  # upsert replaces
    ids, mat = db.load_embeddings("m")
    assert ids == ["d1-c0", "d1-c1", "d1-c2"] and mat.shape == (3, 4) and mat[0, 0] == 100
    assert db.chunks_missing_embeddings("m") == []
    # upsert keeps the stored full text when the update has none
    db.upsert_document(_doc(1, tags=["x"]))
    assert db.get_full_text("d1") == "page one\fpage two" and db.get_document("d1").tags == ["x"]


def test_files_extractions_and_cascading_delete(db):
    db.upsert_document(_doc(2))
    db.replace_chunks("d2", _chunks("d2"))
    db.save_embeddings(["d2-c0"], np.ones((1, 4), dtype=np.float32), "m")
    pdf = b"%PDF-1.4 fake bytes \x00\xff"
    db.save_file("d2", "paper.pdf", pdf)
    assert db.get_file("d2") == ("paper.pdf", pdf)
    ex = PaperExtraction(doc_id="d2", title="Paper 2", results=[ResultRecord(method="m", dataset="D", metric="F1",
                                                                             value=81.5, evidence="F1 of 81.5")])
    db.save_extraction(ex)
    db.save_extraction(ex)  # idempotent
    assert db.get_extraction("d2").results[0].value == 81.5
    db.save_artifact("report", "d2", '{"x": 1}', title="Report")
    assert db.delete_document("d2")
    assert db.get_document("d2") is None and db.get_file("d2") is None and db.list_chunks("d2") == []
    assert db.get_extraction("d2") is None and db.get_artifact("report", "d2") is None
    assert db.load_embeddings("m")[0] == []
    assert not db.delete_document("d2")


def test_owner_filtering_and_stats(db):
    db.upsert_document(_doc(1))  # shared
    db.upsert_document(_doc(2), owner="alice")
    db.upsert_document(_doc(3), owner="bob")
    for d in ("d1", "d2", "d3"):
        db.replace_chunks(d, _chunks(d, 2))
    assert {d.doc_id for d in db.list_documents()} == {"d1", "d2", "d3"}
    assert {d.doc_id for d in db.list_documents(["", "alice"])} == {"d1", "d2"}
    assert db.list_documents([]) == []
    assert db.document_owner("d2") == "alice" and db.document_owner("nope") is None
    assert db.stats(["", "alice"]) == {"documents": 2, "chunks": 4, "extractions": 0, "questions": 0}
    assert db.count_documents(["bob"]) == 1 and db.count_chunks(["bob"]) == 2


def test_history_is_per_owner(db):
    a = GroundedAnswer(question="q1?", answer="a", status="ok", faithfulness=1.0)
    id1 = db.log_answer(a, owner="alice")
    id2 = db.log_answer(a.model_copy(update={"question": "q2?"}), owner="bob")
    assert id2 > id1
    db.rate_answer(id1, 1)
    alice = db.list_history(owners=["alice"])
    assert [h["question"] for h in alice] == ["q1?"] and alice[0]["rating"] == 1
    assert len(db.list_history()) == 2 and len(db.list_history(limit=1)) == 1


def test_artifacts_list_and_expiry(db):
    db.save_artifact("review", "k1", "# one", owner="alice", title="One")
    db.save_artifact("review", "k2", "# two", owner="", title="Two")
    db.save_artifact("review", "k1", "# one v2", owner="alice", title="One")  # upsert
    assert db.get_artifact("review", "k1") == "# one v2"
    assert {a["key"] for a in db.list_artifacts("review", ["", "alice"])} == {"k1", "k2"}
    assert {a["key"] for a in db.list_artifacts("review", ["bob"])} == set()
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec="seconds")
    db.save_artifact("review", "old", "#", owner="bob", expires_at=past)
    db.upsert_document(_doc(4), owner="bob", expires_at=past)
    db.upsert_document(_doc(5), owner="bob", expires_at=expiry_from_now(5))
    db.save_artifact("report", "d4", "{}", owner="bob")
    assert db.purge_expired() == ["d4"]
    assert db.get_document("d4") is None and db.get_artifact("report", "d4") is None
    assert db.get_artifact("review", "old") is None and db.get_document("d5") is not None
    assert db.delete_artifact("review", "k2") and not db.delete_artifact("review", "k2")


def test_legacy_sqlite_database_is_migrated(tmp_path):
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE documents (doc_id TEXT PRIMARY KEY, title TEXT NOT NULL, authors TEXT DEFAULT '[]', year INTEGER,
            source TEXT, url TEXT, abstract TEXT, n_pages INTEGER DEFAULT 0, n_chunks INTEGER DEFAULT 0, added_at TEXT,
            tags TEXT DEFAULT '[]', file_path TEXT, full_text TEXT);
        CREATE TABLE qa_history (id INTEGER PRIMARY KEY AUTOINCREMENT, question TEXT NOT NULL, answer TEXT NOT NULL,
            status TEXT, faithfulness REAL, rating INTEGER, created_at TEXT);
        INSERT INTO documents (doc_id, title, file_path) VALUES ('old1', 'Old paper', NULL);
    """)
    pdf = tmp_path / "old1.pdf"
    pdf.write_bytes(b"%PDF old")
    con.execute("UPDATE documents SET file_path=? WHERE doc_id='old1'", (str(pdf),))
    con.commit()
    con.close()
    db = Database(path)
    assert db.document_owner("old1") == "" and [d.doc_id for d in db.list_documents([""])] == ["old1"]
    assert db.get_file("old1") == ("old1.pdf", b"%PDF old")  # legacy on-disk copy still served
    db.log_answer(GroundedAnswer(question="q?", answer="a"), owner="x")
    assert db.list_history(owners=["x"])[0]["question"] == "q?"


def test_url_helpers(tmp_path):
    assert is_database_url("postgresql://u:p@h/db") and is_database_url("postgres://h/db")
    assert not is_database_url("/tmp/x.db") and not is_database_url(None)
    assert redact_url("postgresql://user:s3cret@db.example.com:5432/x") == "postgresql://user:***@db.example.com:5432/x"
    assert "s3cret" not in redact_url("postgresql://user:s3cret@h/x")
    assert expiry_from_now(0) is None and expiry_from_now(1) > datetime.now(timezone.utc).isoformat()
    assert Database(f"sqlite:///{tmp_path}/a.db").location == "SQLite" and (tmp_path / "a.db").exists()


def test_postgres_without_driver_gives_clear_error(monkeypatch):
    import builtins

    real = builtins.__import__

    def no_psycopg(name, *a, **k):
        if name == "psycopg":
            raise ImportError("no psycopg")
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_psycopg)
    with pytest.raises(RuntimeError, match="psycopg"):
        Database("postgresql://u:p@localhost:1/db")


# ----------------------------------------------------------------------------- visitors (public web app)
@pytest.fixture
def shared_app(tmp_path):
    from citense.service import Citense

    extra = {}
    if PG_URL and os.environ.get("CITENSE_TEST_APP_ON_POSTGRES"):
        pytest.importorskip("psycopg")
        _wipe_pg(PG_URL)
        extra["database_url"] = PG_URL
    app = Citense(make_settings(tmp_path / "ws", upload_ttl_hours=24, **extra))
    app.ingest_samples()
    yield app
    app.db.close()


NOTE = "## Results\nThe private method reaches 91.7 accuracy on the Zeta benchmark in every single run. " * 3


def test_visitors_have_private_libraries(shared_app):
    alice, bob = shared_app.for_session("alice-session-0001"), shared_app.for_session("bob-session-00001")
    shared = shared_app.documents()
    n_shared = len(shared)
    doc, new = alice.ingest_text(NOTE, title="Alice private note")
    assert new and shared_app.db.document_owner(doc.doc_id) == "alice-session-0001"
    assert len(alice.documents()) == n_shared + 1 and len(bob.documents()) == n_shared
    assert [d.title for d in alice.my_documents()] == ["Alice private note"] and bob.my_documents() == []
    # bob can neither search, report on, download nor delete alice's paper
    ans = bob.ask("What accuracy does the private method reach on Zeta?", doc_ids=[doc.doc_id])
    assert "91.7" not in ans.answer
    assert "91.7" in alice.ask("What accuracy does the private method reach on Zeta?").answer
    with pytest.raises(KeyError):
        bob.paper_report(doc.doc_id)
    assert bob.get_file(doc.doc_id) is None
    assert not bob.delete_document(doc.doc_id) and shared_app.db.get_document(doc.doc_id) is not None
    # nobody can delete the shared library from a visitor view
    shared_id = shared[0].doc_id
    assert not alice.can_modify(shared_id) and not alice.delete_document(shared_id)
    assert alice.delete_document(doc.doc_id) and len(alice.documents()) == n_shared


def test_same_paper_uploaded_by_two_visitors_stays_private(shared_app):
    alice, bob = shared_app.for_session("alice-session-0001"), shared_app.for_session("bob-session-00001")
    a, new_a = alice.ingest_text(NOTE, title="Same paper")
    b, new_b = bob.ingest_text(NOTE, title="Same paper")
    assert new_a and new_b and a.doc_id != b.doc_id
    assert {d.doc_id for d in alice.my_documents()} == {a.doc_id}
    # uploading something already in the shared library just points at the shared copy
    # The admin listing also contains both private uploads, in no guaranteed order.
    text = "Shared control paper for duplicate detection. " * 10
    sample, created = shared_app.ingest_text(text, title="Public control")
    assert created and not alice.can_modify(sample.doc_id)
    again, new = alice.ingest_text(text, title=sample.title)
    assert (again.doc_id, new) == (sample.doc_id, False)
    assert [d.doc_id for d in alice.documents() if d.title == sample.title] == [sample.doc_id]
    assert {d.doc_id for d in alice.my_documents()} == {a.doc_id}
    assert {d.doc_id for d in bob.my_documents()} == {b.doc_id}


def test_uploads_expire_and_leave_the_index(shared_app):
    alice = shared_app.for_session("alice-session-0001")
    doc, _ = alice.ingest_text(NOTE, title="Short-lived")
    alice.paper_report(doc.doc_id)
    assert shared_app.db.get_artifact("report", doc.doc_id)
    review = alice.literature_review("private method accuracy", max_sections=2, max_rounds=1)
    assert review.sections and alice.list_reviews() and not shared_app.for_session("bob-session-00001").list_reviews()
    future = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(timespec="seconds")
    assert shared_app.db.purge_expired(now=future) == [doc.doc_id]
    shared_app.retriever.refresh()
    assert shared_app.db.get_artifact("report", doc.doc_id) is None and alice.list_reviews() == []
    assert all(c.doc_id != doc.doc_id for c in shared_app.retriever.chunks)
    assert len(alice.documents()) == len(shared_app.documents())


def test_shared_library_never_expires(shared_app):
    future = (datetime.now(timezone.utc) + timedelta(days=3650)).isoformat(timespec="seconds")
    n = len(shared_app.documents())
    assert shared_app.db.purge_expired(now=future) == [] and len(shared_app.documents()) == n


def test_preferences_are_per_visitor(shared_app):
    alice = shared_app.for_session("alice-session-0001", {"top_k": 3, "strict_mode": True, "llm_api_key": "x"})
    bob = shared_app.for_session("bob-session-00001")
    assert alice.settings.top_k == 3 and alice.pipeline.settings.top_k == 3
    assert bob.settings.top_k == shared_app.settings.top_k != 3
    assert alice.settings.llm_api_key == shared_app.settings.llm_api_key, "only answer preferences can be changed"
    assert alice.db is shared_app.db and alice.retriever is shared_app.retriever, "models and index are shared"
    with pytest.raises(Exception):
        shared_app.for_session("alice-session-0001", {"top_k": 999})
    with pytest.raises(ValueError):
        shared_app.for_session("")


def test_visitor_history_and_stats_are_scoped(shared_app):
    alice, bob = shared_app.for_session("alice-session-0001"), shared_app.for_session("bob-session-00001")
    alice.ask("Does reranking improve faithfulness?")
    assert len(alice.history()) == 1 and bob.history() == []
    alice.ingest_text(NOTE, title="Alice note")
    assert alice.stats()["documents"] == bob.stats()["documents"] + 1


def test_scope_helper_never_widens_access(shared_app):
    alice = shared_app.for_session("alice-session-0001")
    assert alice._scope(None) == alice.visible_doc_ids()
    assert alice._scope(["not-a-doc"]) == ["__none__"]
    assert shared_app._scope(None) is None and shared_app._scope(["x"]) == ["x"]


def test_comparison_only_uses_visible_papers(shared_app):
    alice, bob = shared_app.for_session("alice-session-0001"), shared_app.for_session("bob-session-00001")
    doc, _ = alice.ingest_text(NOTE, title="Alice compare note")
    shared_ids = [d.doc_id for d in shared_app.documents() if d.doc_id != doc.doc_id][:2]
    comp = bob.compare_papers(shared_ids + [doc.doc_id])
    assert doc.doc_id not in comp.doc_ids and len(comp.doc_ids) == 2


def test_cloud_database_settings_use_a_scratch_workspace(monkeypatch, tmp_path):
    from citense.config import load_settings

    monkeypatch.delenv("CITENSE_WORKSPACE", raising=False)
    s = load_settings(database_url="postgresql://u:p@h/db")
    assert "citense-cache" in str(s.workspace)
    saved = s.model_dump(mode="json", exclude={"workspace", "llm_api_key", "groq_api_key", "gemini_api_key",
                                                "database_url"})
    assert "database_url" not in saved


def test_concurrent_visitors_share_one_index_safely(shared_app):
    """Uploads (index rebuilds) and questions from several visitors at once must not corrupt results."""
    from concurrent.futures import ThreadPoolExecutor

    views = [shared_app.for_session(f"visitor-{i:02d}-{uuid.uuid4().hex[:8]}") for i in range(4)]

    def work(i):
        v = views[i]
        v.ingest_text(NOTE.replace("Zeta", f"Zeta{i}"), title=f"Note {i}")
        return v.ask(f"What accuracy does the private method reach on the Zeta{i} benchmark?")

    with ThreadPoolExecutor(4) as pool:
        answers = list(pool.map(work, range(4)))
    assert all(a.status != "error" for a in answers)
    assert all("91.7" in a.answer for a in answers)


def test_fake_llm_report_for_visitor_is_saved_with_owner(tmp_path):
    from citense.service import Citense

    app = Citense(make_settings(tmp_path / "w"), llm=FakeLLM())
    v = app.for_session("carol-session-001")
    doc, _ = v.ingest_text(NOTE, title="Carol note")
    v.paper_report(doc.doc_id)
    rows = app.db.list_artifacts("report", ["carol-session-001"])
    assert [r["key"] for r in rows] == [doc.doc_id] and v.report_count() == 1
