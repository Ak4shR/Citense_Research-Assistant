"""Shared fixtures. Tests never download models or call real LLMs: they use the offline
hashing embedder, the lexical reranker and scripted fake LLMs."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Iterator, Optional

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from citense.config import load_settings  # noqa: E402
from citense.llm.clients import LLMError, Message  # noqa: E402

SAMPLE_PAPERS = ROOT / "data" / "sample" / "papers"
SAMPLE_PDFS = ROOT / "data" / "sample" / "pdfs"


class FakeLLM:
    """Scripted LLM: returns queued replies (or a function of the messages)."""

    is_extractive = False

    def __init__(self, replies=None, fn=None, fail: bool = False):
        self.replies = list(replies or [])
        self.fn = fn
        self.fail = fail
        self.calls: list[list[Message]] = []
        self.name = "fake-llm"

    def _next(self, messages):
        self.calls.append(messages)
        if self.fail:
            raise LLMError("fake failure")
        if self.fn:
            return self.fn(messages)
        return self.replies.pop(0) if self.replies else "The provided sources do not contain enough information to answer this question."

    def generate(self, messages, *, temperature=0.1, max_tokens=900, json_schema=None) -> str:
        return self._next(messages)

    def stream(self, messages, *, temperature=0.1, max_tokens=900) -> Iterator[str]:
        text = self._next(messages)
        for i in range(0, len(text), 7):
            yield text[i:i + 7]

    def health(self):
        return True, "fake"


def make_settings(tmp: Path, **kw):
    base = dict(embedding_model="hashing", reranker_model="lexical", llm_provider="extractive",
                enable_tracing=True, nli_model="lexical", use_query_rewriting=False, use_hyde=False,
                strict_mode=False, use_langchain=False, min_rerank_score=0.0)
    base.update(kw)
    return load_settings(tmp, **base)


_CONFIG_ENV = ("CITENSE_DATABASE_URL", "DATABASE_URL", "CITENSE_PUBLIC", "CITENSE_DEMO_MODE", "CITENSE_AUTOLOAD_DEMO",
               "CITENSE_LLM_API_KEY", "CITENSE_LLM_ACCOUNT_ID", "CITENSE_GROQ_API_KEY", "CITENSE_GEMINI_API_KEY",
               "GROQ_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID",
               "OPENROUTER_API_KEY", "OPENAI_API_KEY", "CITENSE_API_KEY", "CITENSE_UPLOAD_TTL_HOURS")


@pytest.fixture(autouse=True)
def _isolated_config(monkeypatch):
    """Tests never pick up a developer's .env credentials, a cloud database or public-mode flags."""
    for name in _CONFIG_ENV:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def settings(tmp_path):
    return make_settings(tmp_path / "ws")


@pytest.fixture
def make_app(tmp_path):
    from citense.service import Citense

    def _make(llm: Optional[object] = None, samples: bool = True, **kw):
        s = make_settings(tmp_path / f"ws{len(list(tmp_path.iterdir()))}", **kw)
        app = Citense(s, llm=llm)
        if samples:
            app.ingest_samples()
        return app

    return _make


@pytest.fixture(scope="module")
def sample_app(tmp_path_factory):
    """A Citense instance with the 8 demo papers ingested (shared within a test module)."""
    from citense.service import Citense

    s = make_settings(tmp_path_factory.mktemp("sample_ws"))
    app = Citense(s)
    app.ingest_samples()
    return app


@pytest.fixture
def doc_ids(sample_app):
    return {d.title.split(":")[0].split(" ")[0]: d.doc_id for d in sample_app.documents()}
