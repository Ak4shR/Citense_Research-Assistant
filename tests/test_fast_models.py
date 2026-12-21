from unittest.mock import Mock

from citense.cloud.service import CloudRuntime
from citense.cloud.judge import JudgedNLI
from citense.config import Settings
from citense.llm.clients import Message, OpenAICompatibleClient
from citense.observability.calls import collect, role
from citense.schemas import Chunk, RetrievedChunk
from tests.conftest import FakeLLM
from tests.test_llm_clients import FakeResp, _sse


def test_compact_judge_requires_complete_unambiguous_rows():
    contexts = [RetrievedChunk(chunk=Chunk(chunk_id="a", doc_id="p", index=0, text="A"), title="A")]
    judge = JudgedNLI(FakeLLM(['{"v":[[1],[],null]}', '{"v":[[true]]}', '{"v":[[1]]}']))
    assert judge._judge(["A", "B", "C"], contexts)
    assert [judge.verdict(q, "A") for q in "ABC"] == ["supported", "unsupported", "contradicted"]
    assert not judge._judge(["A"], contexts)
    assert not judge._judge(["A", "B"], contexts)


def test_model_roles_and_quota_fallback(monkeypatch):
    runtime = CloudRuntime.__new__(CloudRuntime)
    runtime.settings = Settings(groq_api_key="fixture", llm_api_key="fixture",
                               llm_base_url="https://api.cloudflare.com/client/v4/accounts/demo/ai/v1")
    runtime.admin = Mock()
    runtime.admin.rpc.return_value = True
    monkeypatch.setenv("CITENSE_GROQ_ZDR", "1")
    router = runtime._build_llm()
    models = []

    def post(self, payload, stream=False):
        models.append(self.model)
        if "gpt-oss" in self.model:
            assert payload["reasoning_effort"] == "low"
        return FakeResp(lines=_sse({"choices": [{"delta": {"content": "ok"}}]},
                                   {"x_groq": {"usage": {"completion_tokens": 2}}}))

    monkeypatch.setattr(OpenAICompatibleClient, "_post", post)
    record = {}
    messages = [Message("user", "sample")]
    with collect(record):
        for name in ("route", "rewrite", "judge"):
            with role(name):
                assert router.generate(messages, max_tokens=32) == "ok"
        assert list(router.stream(messages)) == ["ok"]
        runtime.admin.rpc.return_value = False
        assert list(router.stream(messages)) == ["ok"]
    small, large = "openai/gpt-oss-20b", "openai/gpt-oss-120b"
    assert models == [small, small, large, small, runtime.settings.llm_model]
    assert [item["role"] for item in record["calls"][:4]] == ["route", "rewrite", "judge", "writer"]
    assert all("ttft_ms" in item and item["tokens_s"] > 0 for item in record["calls"][:4])
    assert record["calls"][-1]["fallback"]

    import json
    from scripts.ask_percentiles import summarize
    report = dict(record, status=200, route="/v1/ask", stages_ms={"verify": 3})
    rows = list(summarize([json.dumps(report)]))
    assert any(key == "judge.openai/gpt-oss-120b.ttft_ms" for key, *_ in rows)
    assert any(key == "writer.openai/gpt-oss-20b.tokens_s" for key, *_ in rows)
    assert runtime.admin.rpc.call_count == 5


def test_budget_fails_closed_on_storage_error():
    import pytest
    from citense.cloud.fast_models import PacedGroq
    from citense.cloud.supabase import SupabaseError
    from citense.llm.clients import LLMError

    admin = Mock()
    admin.rpc.side_effect = SupabaseError(503, "offline")
    client = PacedGroq("20b", "https://api.groq.com", "fixture", admin)
    with pytest.raises(LLMError, match="capacity"):
        list(client.stream([Message("user", "sample")]))
