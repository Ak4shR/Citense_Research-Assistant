"""Tests for query rewriting, HyDE, multi-query retrieval, claim verification and strict mode."""
from __future__ import annotations

import json
import sys
import types

import numpy as np
import pytest

from citense.rag.guardrails import check_answer
from citense.rag.pipeline import RAGPipeline
from citense.rag.prompts import INSUFFICIENT
from citense.rag.query_transform import keyword_query, transform_query
from citense.rag.verification import (
    CrossEncoderNLI,
    LexicalNLI,
    best_evidence,
    build_nli,
    numbers_in,
    unsupported_numbers,
    verify_quotes,
)
from citense.retrieval.retriever import RetrievalConfig
from citense.schemas import Chunk, RetrievedChunk

from .conftest import FakeLLM


def ctx(text, i=0):
    return RetrievedChunk(chunk=Chunk(chunk_id=f"d{i}:{i}", doc_id=f"d{i}", index=0, text=text, page=1,
                                      section="Results"), title=f"Paper {i}", year=2023)


CONTEXTS = [
    ctx("HyRAG reaches 45.8 EM on Natural Questions, compared with 41.5 EM for DPR. It needs no extra training.", 0),
    ctx("Cross-encoder reranking raises answer faithfulness from 72.4 to 81.5 at about 120 ms latency.", 1),
]


# ------------------------------------------------------------------ query transformation
def test_rewrites_are_cleaned_and_deduplicated():
    llm = FakeLLM([json.dumps({"queries": ["cross-encoder reranking faithfulness", "Does reranking help?",
                                           "cross-encoder reranking faithfulness", "x", 42,
                                           "reranker grounding RAG answers"]}),
                   "Reranking candidate passages with a cross-encoder improves the faithfulness of generated "
                   "answers because irrelevant passages are pushed out of the prompt context window."])
    tq = transform_query(llm, "Does reranking help?", n_rewrites=3)
    assert tq.rewrites == ["cross-encoder reranking faithfulness", "reranker grounding RAG answers"]
    assert tq.hyde_passage.startswith("Reranking candidate passages")
    assert not tq.warnings


def test_transform_degrades_gracefully():
    tq = transform_query(FakeLLM(fail=True), "Does reranking help faithfulness?")
    assert tq.rewrites == [] and tq.hyde_passage == "" and len(tq.warnings) == 2
    tq2 = transform_query(FakeLLM(["not json at all", "too short"]), "Does reranking help faithfulness?")
    assert tq2.rewrites == [] and tq2.hyde_passage == ""
    ex = transform_query(type("E", (), {"is_extractive": True, "name": "x"})(), "Does reranking help faithfulness?")
    assert ex.rewrites == [keyword_query("Does reranking help faithfulness?")]


def test_extra_queries_and_hyde_improve_recall(sample_app):
    cfg = RetrievalConfig(top_k=3, use_reranker=False)
    vague = "how sure can we be that the assistant's sources back what it says?"
    base = {r.title for r in sample_app.retriever.retrieve(vague, cfg).chunks}
    boosted = sample_app.retriever.retrieve(
        vague, cfg, extra_queries=["citation precision lexical support metric"],
        hyde_passages=["Citation precision measures the share of citations whose source supports the claim."])
    titles = [r.title for r in boosted.chunks]
    assert any(t.startswith("CiteCheck") for t in titles)
    assert boosted.chunks[0].fused_score is not None
    assert base != set(titles) or any(t.startswith("CiteCheck") for t in base)


# ------------------------------------------------------------------ verification helpers
def test_best_evidence_and_numbers():
    ev, score = best_evidence("Reranking raises faithfulness to 81.5", CONTEXTS[1].chunk.text)
    assert "81.5" in ev and score > 0.6
    assert numbers_in("We saw 45.8 EM in 2023 on 3 datasets [2]") == {"45.8"}
    assert unsupported_numbers("HyRAG reaches 45.8 EM", [CONTEXTS[1].chunk.text]) == ["45.8"]
    assert unsupported_numbers("HyRAG reaches 45.8 EM", [CONTEXTS[0].chunk.text]) == []


def test_quote_verification():
    sources = [c.chunk.text for c in CONTEXTS]
    assert verify_quotes('The paper says "raises answer faithfulness from 72.4 to 81.5" [2].', sources) == []
    assert verify_quotes('It claims "reranking doubles accuracy on every benchmark" [2].', sources)


def test_lexical_nli_contradiction():
    nli = LexicalNLI()
    ent, con = nli.score("HyRAG needs extra training data to work well.", "HyRAG does not need extra training data.")
    assert con >= 0.5
    ent2, con2 = nli.score(CONTEXTS[0].chunk.text, "HyRAG reaches 45.8 EM on Natural Questions.")
    assert ent2 > 0.8 and con2 == 0


def test_cross_encoder_nli_label_mapping(monkeypatch):
    class FakeCE:
        def __init__(self, name, max_length=512):
            self.model = types.SimpleNamespace(config=types.SimpleNamespace(
                id2label={0: "contradiction", 1: "entailment", 2: "neutral"}))

        def predict(self, pairs, show_progress_bar=False):
            premise, hyp = pairs[0]
            return np.array([[4.0, -2.0, 0.0]]) if "not" in hyp else np.array([[-2.0, 5.0, 0.0]])

    monkeypatch.setitem(sys.modules, "sentence_transformers", types.SimpleNamespace(CrossEncoder=FakeCE))
    nli = build_nli("cross-encoder/nli-deberta-v3-xsmall")
    assert isinstance(nli, CrossEncoderNLI)
    ent, con = nli.score("A works.", "A works well.")
    assert ent > 0.9 and con < 0.05
    ent, con = nli.score("A works.", "A does not work.")
    assert con > 0.9
    assert build_nli("none") is None and build_nli("lexical").name == "lexical"


# ------------------------------------------------------------------ check_answer with new layers
def test_number_must_be_in_the_cited_source_not_just_any_source():
    rep = check_answer("Reranking raises faithfulness to 45.8 [2].", CONTEXTS)
    s = rep.sentences[0]
    assert not s.supported and not s.numbers_ok and "45.8" in s.reason


def test_contradiction_is_rejected():
    rep = check_answer("HyRAG does not reach 45.8 EM on Natural Questions [1].", CONTEXTS, nli=LexicalNLI())
    assert not rep.sentences[0].supported
    assert "contradict" in rep.sentences[0].reason


def test_strict_mode_removes_unverified_sentences():
    ans = ("HyRAG reaches 45.8 EM on Natural Questions [1]. Reranking triples GPU memory usage on all hardware "
           "[2]. Reranking raises faithfulness from 72.4 to 81.5 [2].")
    rep = check_answer(ans, CONTEXTS, strict=True)
    assert rep.removed == 1
    assert "GPU memory" not in rep.answer and "45.8" in rep.answer and "81.5" in rep.answer
    assert rep.raw_answer == ans
    assert any("Strict mode removed 1" in w for w in rep.warnings)
    assert [c.marker for c in rep.citations] == [1, 2]


def test_strict_mode_all_removed_becomes_refusal():
    rep = check_answer("Bananas are excellent retrievers for every dataset [1].", CONTEXTS, strict=True)
    assert rep.status == "insufficient_evidence" and rep.answer == INSUFFICIENT
    assert rep.sentences and rep.sentences[0].removed


def test_evidence_and_entailment_are_reported():
    rep = check_answer("HyRAG reaches 45.8 EM on Natural Questions [1].", CONTEXTS, nli=LexicalNLI())
    s = rep.sentences[0]
    assert s.supported and "45.8" in s.evidence and s.entailment is not None and s.reason == ""


# ------------------------------------------------------------------ pipeline integration
def _cite_first(messages):
    import re

    user = messages[-1].content
    m = re.search(r"\[1\][^\n]*\n(.+?)(?:\.\s|\n)", user)
    return f"{m.group(1).strip()} [1]. Reranking also cures every known disease [1]."


def test_pipeline_uses_rewrites_and_strict_mode(sample_app):
    settings = sample_app.settings.model_copy(update={"use_query_rewriting": True, "use_hyde": True,
                                                      "strict_mode": True})
    replies = iter([json.dumps({"queries": ["cross-encoder reranking faithfulness"]}),
                    "Reranking with a cross-encoder raises the faithfulness of answers generated from the "
                    "retrieved passages compared with a hybrid retriever alone."])

    def fn(messages):
        sys_prompt = messages[0].content
        if "search queries" in sys_prompt or "paragraph" in sys_prompt.lower() and "hypothetical" not in sys_prompt:
            return next(replies)
        return _cite_first(messages)

    llm = FakeLLM(fn=lambda m: next(replies) if m[0].content.startswith(("You turn", "Write one short")) else _cite_first(m))
    pipe = RAGPipeline(sample_app.retriever, llm, settings, sample_app.tracer, nli=LexicalNLI())
    ans = pipe.ask("Does reranking improve faithfulness?")
    assert ans.search_queries[0] == "Does reranking improve faithfulness?"
    assert "cross-encoder reranking faithfulness" in ans.search_queries
    assert ans.removed_sentences == 1 and "disease" not in ans.answer and "disease" in ans.raw_answer
    assert "query_transform" in ans.latency_ms
    assert pipe.generation_backend.startswith(("direct", "LangChain"))


def test_low_rerank_score_triggers_refusal(sample_app):
    settings = sample_app.settings.model_copy(update={"min_rerank_score": 0.99})
    llm = FakeLLM(["should not be called"])
    ans = RAGPipeline(sample_app.retriever, llm, settings, sample_app.tracer).ask("What is HyRAG?")
    assert ans.status == "insufficient_evidence" and llm.calls == []
    assert any("below the threshold" in w for w in ans.warnings)
