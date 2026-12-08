"""Database-level tests for the Citense v2 schema: row-level security, hybrid search and quotas.

Runs against a Postgres with pgvector that has `supabase_stub.sql` + the migrations applied
(set CITENSE_TEST_PG_DSN, e.g. "host=/tmp port=5434 dbname=citense user=postgres"). CI creates one.
"""
from __future__ import annotations

import os
import uuid
from contextlib import contextmanager

import pytest

psycopg = pytest.importorskip("psycopg")
DSN = os.environ.get("CITENSE_TEST_PG_DSN", "")
pytestmark = pytest.mark.skipif(not DSN, reason="set CITENSE_TEST_PG_DSN to run database tests")

ALICE, BOB = str(uuid.uuid4()), str(uuid.uuid4())


def vec(*hot: int) -> str:
    v = [0.0] * 768
    for i in hot:
        v[i] = 1.0
    return "[" + ",".join(map(str, v)) + "]"


@pytest.fixture(scope="module")
def admin():
    con = psycopg.connect(DSN, autocommit=True)
    for uid, email in ((ALICE, "alice@example.com"), (BOB, "bob@example.com")):
        con.execute("insert into auth.users (id, email) values (%s, %s)", (uid, email))
    yield con
    con.execute("delete from public.projects where owner in (%s, %s) or (owner is null and name = 'Demo test')",
                (ALICE, BOB))
    con.execute("delete from auth.users where id in (%s, %s)", (ALICE, BOB))
    con.close()


@contextmanager
def as_user(uid: str | None):
    """A transaction running as the `authenticated` (or `anon`) role with auth.uid() = uid, like PostgREST."""
    con = psycopg.connect(DSN)
    try:
        con.execute("set role " + ("authenticated" if uid else "anon"))
        con.execute("select set_config('request.jwt.claim.sub', %s, true)", (uid or "",))
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


@pytest.fixture(scope="module")
def data(admin):
    with as_user(ALICE) as con:
        pa = con.execute("insert into projects (name) values ('Alice research') returning id").fetchone()[0]
        paper = con.execute("insert into papers (project_id, title, status) values (%s, 'Alice private paper', "
                            "'ready') returning id", (pa,)).fetchone()[0]
        con.execute("insert into chunks (id, paper_id, owner, idx, page, section, text, embedding) values "
                    "(%s, %s, %s, 0, 3, 'Method', 'We fine-tune a cross-encoder reranker on scientific claims.', %s)",
                    (f"{paper}:0", paper, ALICE, vec(1)))
    demo_p = admin.execute("insert into projects (owner, name, is_public) values (null, 'Demo test', true) "
                           "returning id").fetchone()[0]
    demo = admin.execute("insert into papers (owner, project_id, title, is_public, status) values "
                         "(null, %s, 'Public demo paper', true, 'ready') returning id", (demo_p,)).fetchone()[0]
    admin.execute("insert into chunks (id, paper_id, owner, idx, page, text, embedding) values "
                  "(%s, %s, null, 0, 1, 'Dense retrieval with BM25 fusion improves recall on open-domain QA.', %s)",
                  (f"{demo}:0", demo, vec(2)))
    return {"alice_project": pa, "alice_paper": paper, "demo_project": demo_p, "demo_paper": demo}


def test_people_only_see_their_own_papers_plus_the_demo(data):
    with as_user(BOB) as con:
        titles = {r[0] for r in con.execute("select title from papers")}
        assert "Alice private paper" not in titles and "Public demo paper" in titles
        assert con.execute("select count(*) from chunks where paper_id = %s", (data["alice_paper"],)).fetchone()[0] == 0
    with as_user(ALICE) as con:
        assert {"Alice private paper", "Public demo paper"} <= {r[0] for r in con.execute("select title from papers")}
    with as_user(None) as con:  # signed out: demo library only
        assert {r[0] for r in con.execute("select title from papers")} == {"Public demo paper"}


def test_nobody_can_write_into_someone_elses_project_or_the_demo(data):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with as_user(BOB) as con:
            con.execute("insert into papers (project_id, title) values (%s, 'sneaky')", (data["alice_project"],))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with as_user(BOB) as con:
            con.execute("insert into papers (project_id, title) values (%s, 'sneaky')", (data["demo_project"],))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with as_user(BOB) as con:  # cannot mark own project public to publish into the demo library
            con.execute("insert into projects (name, is_public) values ('mine', true)")
    with as_user(BOB) as con:  # updates/deletes on others' rows silently affect nothing
        assert con.execute("update papers set title = 'x' where id = %s", (data["alice_paper"],)).rowcount == 0
        assert con.execute("delete from papers where id = %s", (data["demo_paper"],)).rowcount == 0


def test_hybrid_search_respects_privacy_and_fuses_both_signals(data):
    ids = [data["alice_paper"], data["demo_paper"]]
    with as_user(ALICE) as con:
        rows = con.execute("select id, paper_id, dense_rank, keyword_rank, score from match_chunks(%s, %s, %s, 5)",
                           (vec(1), "cross-encoder reranker", ids)).fetchall()
        assert rows[0][0] == f"{data['alice_paper']}:0" and rows[0][2] == 1 and rows[0][3] == 1
        assert len(rows) == 2, "the demo chunk still appears through the vector side"
    with as_user(BOB) as con:  # Bob passes Alice's paper id but RLS hides it
        rows = con.execute("select paper_id from match_chunks(%s, %s, %s, 5)",
                           (vec(1), "cross-encoder reranker", ids)).fetchall()
        assert {str(r[0]) for r in rows} == {str(data["demo_paper"])}
    with as_user(ALICE) as con:  # keyword-only search (no embedding) and empty queries both work
        kw = con.execute("select id from match_chunks(null, %s, %s, 5)", ("BM25 recall", ids)).fetchall()
        assert kw == [(f"{data['demo_paper']}:0",)]
        assert con.execute("select count(*) from match_chunks(null, '', %s, 5)", (ids,)).fetchone()[0] == 0


def test_quota_counts_per_person_and_resets(data):
    with as_user(ALICE) as con:
        got = [con.execute("select consume_quota('question', 3, 3600)").fetchone()[0] for _ in range(5)]
        assert got == [True, True, True, False, False]
        assert con.execute("select consume_quota('question', 3, 0)").fetchone()[0] is True  # zero-length window
    with as_user(BOB) as con:
        assert con.execute("select consume_quota('question', 3, 3600)").fetchone()[0] is True
    with as_user(None) as con:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            con.execute("select consume_quota('question', 3, 3600)")


def test_deleting_a_project_removes_everything_under_it(admin, data):
    with as_user(ALICE) as con:
        p = con.execute("insert into projects (name) values ('temp') returning id").fetchone()[0]
        paper = con.execute("insert into papers (project_id, title) values (%s, 't') returning id", (p,)).fetchone()[0]
        con.execute("insert into chunks (id, paper_id, owner, idx, text) values (%s, %s, %s, 0, 'x')",
                    (f"{paper}:0", paper, ALICE))
        con.execute("insert into reports (paper_id, data) values (%s, '{}')", (paper,))
        con.execute("delete from projects where id = %s", (p,))
    assert admin.execute("select count(*) from chunks where paper_id = %s", (paper,)).fetchone()[0] == 0
    assert admin.execute("select count(*) from reports where paper_id = %s", (paper,)).fetchone()[0] == 0


def test_reports_unique_per_owner_and_shared_reports_are_read_only(admin, data):
    with as_user(ALICE) as con:
        con.execute("insert into reports (paper_id, data) values (%s, '{\"v\": 1}')", (data["demo_paper"],))
        con.execute("insert into reports (paper_id, data) values (%s, '{\"v\": 2}') on conflict (paper_id, owner) "
                    "do update set data = excluded.data", (data["demo_paper"],))
    admin.execute("insert into reports (paper_id, owner, data) values (%s, null, '{\"shared\": true}')",
                  (data["demo_paper"],))
    with as_user(BOB) as con:
        rows = con.execute("select owner, data from reports where paper_id = %s", (data["demo_paper"],)).fetchall()
        assert rows == [(None, {"shared": True})], "Bob sees the shared report, not Alice's"
        assert con.execute("update reports set data = '{}' where owner is null").rowcount == 0


def test_usage_can_only_be_recorded_for_yourself(data):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with as_user(BOB) as con:
            con.execute("insert into usage_events (owner, kind) values (%s, 'question')", (ALICE,))
    with as_user(BOB) as con:
        assert all(r[0] == uuid.UUID(BOB) for r in con.execute("select owner from usage_events"))


def test_extractions_can_only_be_written_for_your_own_papers(data):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with as_user(BOB) as con:
            con.execute("insert into extractions (paper_id, owner, data) values (%s, %s, '{}')",
                        (data["alice_paper"], BOB))


def test_paper_similarity_respects_privacy(data, admin):
    with as_user(ALICE) as con:
        con.execute("insert into chunks (id, paper_id, owner, idx, page, text, embedding) values "
                    "(%s, %s, %s, 1, 4, 'A second passage about rerankers.', %s)",
                    (f"{data['alice_paper']}:1", data["alice_paper"], ALICE, vec(1, 2)))
        rows = con.execute("select a, b, similarity from paper_similarity(%s::uuid[])",
                           ([data["alice_paper"], data["demo_paper"]],)).fetchall()
        sims = {(str(a), str(b)): s for a, b, s in rows}
        assert abs(sims[(str(data["alice_paper"]), str(data["alice_paper"]))] - 1.0) < 1e-6
        assert 0.0 < sims[(str(data["alice_paper"]), str(data["demo_paper"]))] < 1.0
    with as_user(BOB) as con:  # Bob can't see Alice's chunks, so her paper has no centroid for him
        rows = con.execute("select a from paper_similarity(%s::uuid[])",
                           ([data["alice_paper"], data["demo_paper"]],)).fetchall()
        assert {str(r[0]) for r in rows} == {str(data["demo_paper"])}
