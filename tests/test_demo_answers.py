from citense.cloud.demo_answers import ANSWERS, prepared_answer
from citense.cloud.service import DEMO_ARXIV, DEMO_PROJECT
from tests.test_cloud_api import sse, world  # noqa: F401


def seed(world):
    admin = world.rt.admin
    project = admin.insert("projects", {"name": DEMO_PROJECT, "is_public": True})[0]["id"]
    rows = {}
    for ref in DEMO_ARXIV:
        pages = [""] * 12
        for sources in ANSWERS.values():
            for source, number, evidence, _ in sources:
                if source == ref:
                    pages[number - 1] = evidence
        paper = admin.insert("papers", {"project_id": project, "title": ref, "arxiv_id": ref,
            "pages": pages, "is_public": True, "status": "ready"})[0]
        rows[paper["id"]] = paper
    return project, rows


def test_prepared_questions_are_checked_and_saved(world):
    project, rows = seed(world)
    for question, sources in ANSWERS.items():
        events = sse(world.client.post("/v1/ask", headers=world.h(),
            json={"question": question, "project_id": project}))
        answer = next(data for kind, data in events if kind == "answer")
        assert answer["model"] == "Reviewed demo"
        assert len(answer["citations"]) == len(answer["sentences"]) == len(sources)
        assert all(s["supported"] for s in answer["sentences"])
        assert [v for k, v in events if k == "token"] == [answer["answer"]]
        assert world.me.select("messages", "id", [("content", "eq", answer["answer"])])
    assert world.models.embed_calls == 0


def test_prepared_answers_reject_mixed_scope_and_missing_evidence(world):
    _, rows = seed(world)
    q = next(iter(ANSWERS))
    assert prepared_answer(q, rows, world.me)
    first = next(iter(rows))
    assert not prepared_answer(q, {**rows, first: dict(rows[first], owner="visitor")}, world.me)
    assert not prepared_answer(q, {first: rows[first]}, world.me)
    for pid in rows:
        world.rt.admin.update("papers", {"pages": []}, [("id", "eq", pid)])
    assert not prepared_answer(q, rows, world.me)
