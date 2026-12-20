"""Serial application timings on the bundled fakes. No target URL or live credentials."""
import logging
import math
import statistics
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient

from api.index import app, set_runtime
from citense.cloud.service import DEMO_ARXIV
from tests.test_cloud_api import World, PDFS, result


def measure(folder: Path, n: int = 20) -> None:
    world = World(folder)
    uploaded = world.upload(PDFS[0])
    admin = world.rt.admin
    demo = admin.insert("projects", {"name": "Demo", "is_public": True})[0]["id"]
    ids = [admin.insert("papers", {"project_id": demo, "is_public": True, "status": "ready",
                                   "arxiv_id": ref})[0]["id"] for ref in DEMO_ARXIV]
    times = {key: [] for key in ("overview", "report", "compare", "ask", "first_status")}

    async def observed(scope, receive, send):
        async def forward(message):
            if (scope.get("path") == "/v1/ask" and b"event: status" in message.get("body", b"")
                    and len(times["first_status"]) == len(times["ask"])):
                times["first_status"].append((time.perf_counter() - start) * 1000)
            await send(message)
        await app(scope, receive, forward)

    headers = world.h()
    try:
        with TestClient(observed) as client:
            for _ in range(n):
                for key, method, path, body in (
                    ("overview", "GET", f"/v1/projects/{demo}/overview", None),
                    ("report", "GET", f"/v1/papers/{ids[0]}/report", None),
                    ("compare", "POST", "/v1/compare", {"paper_ids": ids}),
                    ("ask", "POST", "/v1/ask", {"paper_ids": [uploaded["id"]], "question": "How does retrieval work?"}),
                ):
                    start = time.perf_counter()
                    response = client.request(method, path, headers=headers, json=body)
                    times[key].append((time.perf_counter() - start) * 1000)
                    response.raise_for_status()
                    if key == "report":
                        assert response.json()["doc_id"] == ids[0]
                    if key == "compare":
                        assert len(result(response)["doc_ids"]) == 5
                    if key == "ask":
                        assert "event: answer" in response.text
        print("endpoint samples p50_ms p95_ms")
        for key, values in times.items():
            assert len(values) == n
            print(key, n, round(statistics.median(values), 2), round(sorted(values)[math.ceil(.95 * n) - 1], 2))
    finally:
        set_runtime(None)


if __name__ == "__main__":
    logging.disable(logging.INFO)
    with tempfile.TemporaryDirectory() as folder:
        measure(Path(folder))
