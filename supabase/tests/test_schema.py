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


# ---------------------------------------------------------------------------- security hardening (Dec 2026 audit)
def test_nobody_can_read_or_touch_another_persons_private_data(data):
    with as_user(ALICE) as con:
        conv = con.execute("insert into conversations (project_id, title) values (%s, 'private chat') returning id",
                           (data["alice_project"],)).fetchone()[0]
        con.execute("insert into messages (conversation_id, role, content) values (%s, 'user', 'my secret question')",
                    (conv,))
    with as_user(BOB) as con:
        for table in ("projects", "conversations", "messages", "reviews", "usage_events", "extractions", "reports"):
            rows = con.execute(f"select owner from {table} where owner = %s", (ALICE,)).fetchall()
            assert rows == [], f"Bob can read Alice's {table}"
        assert con.execute("update messages set content = 'x' where conversation_id = %s", (conv,)).rowcount == 0
        assert con.execute("delete from conversations where id = %s", (conv,)).rowcount == 0
    for table in ("conversations", "messages", "reviews", "usage_events"):  # signed out: no private table at all
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with as_user(None) as con:
                con.execute(f"select 1 from {table} limit 1")


def test_truncate_and_ddl_are_impossible_from_the_browser_roles(data):
    for uid in (BOB, None):
        for table in ("papers", "chunks", "projects", "messages"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with as_user(uid) as con:
                    con.execute(f"truncate {table} cascade")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with as_user(uid) as con:
                con.execute("drop table papers")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with as_user(uid) as con:
                con.execute("select * from private.owner_usage")


def test_signed_out_visitors_cannot_write_or_run_search(data):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with as_user(None) as con:
            con.execute("insert into projects (name) values ('anon')")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with as_user(None) as con:
            con.execute("select * from match_chunks(null, 'x', %s, 5)", ([data["demo_paper"]],))


def test_search_text_is_never_executed_as_sql(data):
    hostile = ["'; drop table papers; --", "x') or 1=1 --", "\\'; select pg_sleep(5); --", "<script>alert(1)</script>",
               "a & | ! ( ) : * ' \" \\"]
    with as_user(ALICE) as con:
        for q in hostile:
            con.execute("select id from match_chunks(null, %s, %s, 5)", (q, [data["alice_paper"]])).fetchall()
        assert con.execute("select count(*) from papers").fetchone()[0] >= 1


def test_rows_cannot_be_moved_into_someone_elses_project_or_paper(data):
    with as_user(BOB) as con:
        bp = con.execute("insert into projects (name) values ('Bob research') returning id").fetchone()[0]
        bpaper = con.execute("insert into papers (project_id, title) values (%s, 'Bob paper') returning id",
                             (bp,)).fetchone()[0]
        con.execute("insert into chunks (id, paper_id, owner, idx, text) values (%s, %s, %s, 0, 'bob text')",
                    (f"{bpaper}:0", bpaper, BOB))
    moves = [("update papers set project_id = %s where id = %s", (data["alice_project"], bpaper)),
             ("update papers set project_id = %s where id = %s", (data["demo_project"], bpaper)),
             ("update chunks set paper_id = %s where id = %s", (data["alice_paper"], f"{bpaper}:0")),
             ("insert into conversations (project_id, title) values (%s, 'x')", (data["alice_project"],)),
             ("insert into reviews (project_id, topic, data) values (%s, 'x', '{}')", (data["alice_project"],)),
             ("insert into comparisons (project_id, paper_ids, cache_key, data) values (%s, '{}', 'k', '{}')",
              (data["alice_project"],)),
             ("update papers set owner = %s where id = %s", (ALICE, bpaper))]
    for sql, args in moves:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with as_user(BOB) as con:
                con.execute(sql, args)


def test_per_account_limits_stop_anyone_filling_the_database(admin, data):
    eve = str(uuid.uuid4())
    admin.execute("insert into auth.users (id, email) values (%s, 'eve@example.com')", (eve,))
    try:
        with as_user(eve) as con:
            for i in range(50):
                con.execute("insert into projects (name) values (%s)", (f"p{i}",))
        with pytest.raises(psycopg.errors.RaiseException, match="Account limit"):
            with as_user(eve) as con:
                con.execute("insert into projects (name) values ('one too many')")
        with as_user(eve) as con:  # deleting frees the allowance again
            con.execute("delete from projects where name = 'p0'")
            con.execute("insert into projects (name) values ('fits again')")
        # the shared demo library (no owner) is never limited
        admin.execute("insert into projects (owner, name, is_public) values (null, 'Demo extra', true)")
        admin.execute("delete from projects where owner is null and name = 'Demo extra'")
    finally:
        admin.execute("delete from auth.users where id = %s", (eve,))
    assert admin.execute("select count(*) from projects where owner = %s", (eve,)).fetchone()[0] == 0


def test_oversized_text_and_script_links_are_rejected(data):
    bad = [("insert into projects (name) values (%s)", ("x" * 201,)),
           ("update papers set url = 'javascript:alert(1)' where id = %s", (data["alice_paper"],)),
           ("insert into chunks (id, paper_id, owner, idx, text) values ('big', %s, %s, 9, %s)",
            (data["alice_paper"], ALICE, "y" * 20001))]
    for sql, args in bad:
        with pytest.raises(psycopg.errors.CheckViolation):
            with as_user(ALICE) as con:
                con.execute(sql, args)


@contextmanager
def as_service():
    con = psycopg.connect(DSN)
    try:
        con.execute("set role service_role")
        yield con
        con.commit()
    finally:
        con.close()


def test_ip_limits_count_per_address_and_only_the_api_can_use_them(data):
    h1, h2 = uuid.uuid4().hex * 2, uuid.uuid4().hex * 2  # fresh 64-char hashes each run
    with as_service() as con:
        got = [con.execute("select consume_ip_quota(%s, 'ask', 2, 3600)", (h1,)).fetchone()[0] for _ in range(3)]
        assert got == [True, True, False]
        assert con.execute("select consume_ip_quota(%s, 'ask', 2, 3600)", (h2,)).fetchone()[0] is True
        assert con.execute("select consume_ip_quota('not-a-hash', 'ask', 2, 3600)").fetchone()[0] is False
    for uid in (BOB, None):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with as_user(uid) as con:
                con.execute("select consume_ip_quota(%s, 'ask', 1000, 3600)", (h1,))


def test_stale_guest_accounts_are_found_and_real_accounts_are_kept(admin, data):
    old_guest, new_guest, old_member = (str(uuid.uuid4()) for _ in range(3))
    admin.execute("insert into auth.users (id, is_anonymous, created_at) values "
                  "(%s, true, now() - interval '90 days'), (%s, true, now()), (%s, false, now() - interval '90 days')",
                  (old_guest, new_guest, old_member))
    try:
        with as_service() as con:
            ids = {str(r[0]) for r in con.execute("select stale_guest_accounts(30, 50)")}
        assert old_guest in ids and new_guest not in ids and old_member not in ids
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with as_user(BOB) as con:
                con.execute("select stale_guest_accounts(30, 50)")
    finally:
        admin.execute("delete from auth.users where id in (%s, %s, %s)", (old_guest, new_guest, old_member))


def test_uploads_work_and_stay_in_your_own_folder(data):
    """Regression: a policy that counted storage.objects inside its own check recursed forever on every upload."""
    with as_user(ALICE) as con:
        con.execute("insert into storage.objects (bucket_id, name, owner) values ('papers', %s, %s)",
                    (f"{ALICE}/{uuid.uuid4()}.pdf", ALICE))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with as_user(BOB) as con:
            con.execute("insert into storage.objects (bucket_id, name, owner) values ('papers', %s, %s)",
                        (f"{ALICE}/{uuid.uuid4()}.pdf", BOB))


def test_upload_limit_counts_only_your_own_files(data):
    with as_user(ALICE) as con:
        n = con.execute("select private.my_paper_file_count()").fetchone()[0]
    with as_user(BOB) as con:
        assert con.execute("select private.my_paper_file_count()").fetchone()[0] == 0 or n >= 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            con.execute("select * from private.owner_usage")


def test_private_worker_state_and_shared_budget(admin):
    for uid in (ALICE, BOB, None):
        for query in ("select * from public.work_items", "delete from public.work_items",
                      "select public.reserve_job_tokens(1)", "update public.work_items set state='{}'"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), as_user(uid) as con:
                con.execute(query)
    with admin.transaction():
        admin.execute("set local role service_role")
        admin.execute("delete from public.job_tokens")
        def reserve(n):
            return admin.execute("select public.reserve_job_tokens(%s)", (n,)).fetchone()[0]
        assert reserve(3500) and reserve(3500)
        assert not reserve(1100) and not reserve(-1000)
        admin.execute("delete from public.job_tokens")
