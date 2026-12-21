import os
from concurrent.futures import ThreadPoolExecutor

import pytest

psycopg = pytest.importorskip("psycopg")
DSN = os.getenv("CITENSE_TEST_PG_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="requires disposable schema")


def test_capacity_privileges_and_boundaries():
    for role in ("anon", "authenticated"):
        for query in ("select public.reserve_groq_call('20b',1)", "select * from public.groq_capacity",
                      "delete from public.groq_capacity", "insert into public.groq_capacity(model,amount) values('20b',1)"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), psycopg.connect(DSN) as c:
                c.execute("set role " + role)
                c.execute(query)
    with psycopg.connect(DSN) as c:
        c.execute("set role service_role")
        c.execute("delete from public.groq_capacity")

        def reserve(n, bucket="20b"):
            return c.execute("select public.reserve_groq_call(%s,%s)", (bucket, n)).fetchone()[0]

        assert not reserve(1, "unknown") and not reserve(-1) and not reserve(8001)
        assert reserve(8000) and not reserve(1) and reserve(1, "120b")
        c.execute("delete from public.groq_capacity")
        for count, size in [(100, 1), (25, 8000)]:
            c.execute("insert into public.groq_capacity select '20b',now()-interval '2 hours',%s "
                      "from generate_series(1,%s)", (size, count))
            assert not reserve(1)
            c.execute("delete from public.groq_capacity")
        c.execute("insert into public.groq_capacity values ('20b',now()-interval '25 hours',8000)")
        assert reserve(8000)
        c.execute("delete from public.groq_capacity")


def test_concurrent_capacity():
    def reserve(_):
        with psycopg.connect(DSN) as c:
            c.execute("set role service_role")
            return c.execute("select public.reserve_groq_call('20b',1)").fetchone()[0]

    with psycopg.connect(DSN, autocommit=True) as c:
        c.execute("delete from public.groq_capacity")
        with ThreadPoolExecutor(max_workers=6) as pool:
            assert sum(pool.map(reserve, range(15))) == 10
        c.execute("delete from public.groq_capacity")
