"""Serial, offline sensitivity experiment. Injected delays are not provider estimates."""
import math
import statistics
import tempfile
from pathlib import Path
from time import perf_counter, sleep

from api.index import set_runtime
from citense.cloud.judge import JUDGE_SYSTEM
from citense.cloud.routing import ROUTER
from citense.rag.query_transform import HYDE_SYSTEM
from tests.test_cloud_api import PDFS, World


class Scripted:
    name = "script"
    is_extractive = False
    parallel_queries = True

    def generate(self, messages, **kwargs):
        system = messages[0].content
        sleep(.025)
        if system.startswith(ROUTER):
            return '{"route":"paper"}'
        if system == HYDE_SYSTEM:
            return "Hybrid retrieval combines keyword and semantic search to identify evidence from the corpus for answering questions."
        if system == JUDGE_SYSTEM:
            return '{"claims":[{"claim":1,"verdict":"supported","passages":[1]}]}'
        return '{"queries":["retrieval systems","dense retrieval","hybrid search"]}'

    def stream(self, messages, **kwargs):
        sleep(.015)
        yield "Hybrid retrieval"
        sleep(.025)
        yield " combines dense and sparse retrieval [1]."


def run(folder, n=20):
    world = World(folder, llm=Scripted())
    world.rt.config.llm_judge = True
    world.rt.settings.use_hyde = world.rt.settings.use_query_rewriting = True
    pid = world.upload(PDFS[1])["id"]
    svc = world.rt.session(world.token, {"id": world.uid})
    search = svc.retriever._search

    def delayed(*args):
        sleep(.015)
        return search(*args)

    svc.retriever._search = delayed
    samples = []
    for _ in range(n):
        start = perf_counter()
        row = {}
        for e in svc.ask_stream("How does hybrid retrieval work?", paper_ids=[pid]):
            if e["event"] == "token":
                row.setdefault("checked", (perf_counter() - start) * 1000)
            if e["event"] == "answer":
                row.update(e["data"]["latency_ms"])
                row["total"] = (perf_counter() - start) * 1000
                assert e["data"]["citations"], e["data"]["status"]
        assert "checked" in row and "total" in row
        samples.append(row)
    for key in sorted(samples[0]):
        series = sorted(r[key] for r in samples)
        print(key, n, round(statistics.median(series), 2), round(series[math.ceil(.95 * n) - 1], 2))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        try:
            run(Path(folder))
        finally:
            set_runtime(None)
