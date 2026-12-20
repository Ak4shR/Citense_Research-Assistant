from threading import Event

from citense.llm.clients import LLMError
from citense.rag.query_transform import HYDE_SYSTEM, transform_query


class Independent:
    is_extractive = False
    parallel_queries = True

    def __init__(self):
        self.rewrite = Event()
        self.hyde = Event()

    def generate(self, messages, **kwargs):
        if messages[0].content == HYDE_SYSTEM:
            self.hyde.set()
            assert self.rewrite.wait(1)
            raise LLMError("provider unavailable")
        self.rewrite.set()
        assert self.hyde.wait(1)
        return '{"queries":["experimental evaluation protocol"]}'


def test_query_plans_overlap_and_degrade_independently():
    result = transform_query(Independent(), "How was it tested?")
    assert result.rewrites == ["experimental evaluation protocol"]
    assert not result.hyde_passage
    assert len(result.warnings) == 1


def test_only_ready_primary_workers_ai_opts_in():
    from citense.llm.clients import RouterClient
    client = Independent()
    client.name = "fake"
    assert not RouterClient([("Groq", client)]).parallel_queries
    router = RouterClient([("Cloudflare Workers AI", client)])
    assert router.parallel_queries
    router._penalise(client, LLMError("quota"))
    assert not router.parallel_queries
