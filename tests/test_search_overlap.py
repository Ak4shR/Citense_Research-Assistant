from threading import Event

import pytest

from citense.cloud.retriever import SupabaseRetriever
from citense.cloud.supabase import SupabaseError


def test_overlap_keeps_first_query_precedence_and_scope():
    second = Event()

    class DB:
        def rpc(self, name, params):
            assert name == "match_chunks" and params["paper_ids"] == ["a"]
            text = params["query_text"]
            if text == "original":
                assert second.wait(1)
            else:
                second.set()
            return [{"id": "1", "text": text, "paper_id": "a", "score": 1.0}]

    retriever = SupabaseRetriever(DB(), None, lambda ids: {})
    result = retriever.retrieve("original", doc_ids=["a"], extra_queries=["rewrite"])
    assert result.chunks[0].chunk.text == "original"
    assert set(result.timings_ms) >= {"search_1", "search_2", "search"}


def test_failed_rewrite_does_not_silently_change_fusion():
    class DB:
        def rpc(self, name, params):
            if params["query_text"] == "rewrite":
                raise SupabaseError(503, "failed")
            return []

    with pytest.raises(SupabaseError):
        SupabaseRetriever(DB(), None, lambda ids: {}).retrieve(
            "original", doc_ids=["a"], extra_queries=["rewrite"])
