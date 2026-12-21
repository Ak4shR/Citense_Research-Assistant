import json
from pathlib import Path

from tests.test_cloud_api import PDFS, sse, world  # noqa: F401


def test_location_preserves_runtime():
    config = json.loads((Path(__file__).parents[1] / "vercel.json").read_text())
    assert config["regions"] == ["fra1"]
    assert config["functions"]["api/index.py"]["maxDuration"] == 300


def test_project_ask_fetches_ready_paper_metadata_in_one_read(world):
    ready = world.upload(PDFS[0])
    world.me.insert("papers", {"title": "Still processing", "owner": world.uid,
                               "project_id": world.project, "status": "processing"})
    world.db.calls.clear()
    events = sse(world.client.post("/v1/ask", headers=world.h(),
                                  json={"project_id": world.project, "question": "How does retrieval work?"}))
    answer = next(data for name, data in events if name == "answer")
    assert {c["doc_id"] for c in answer["contexts"]} == {ready["id"]}
    reads = [table for op, table in world.db.calls if op == "select" and table in ("papers", "projects")]
    assert reads == ["projects"]
