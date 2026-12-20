"""Release regressions against scripted verdicts and real guardrail logic."""
import json

import pytest

from citense.cloud.judge import JudgedNLI
from citense.rag.guardrails import check_answer
from evals.blockers import judged, passage
from tests.conftest import FakeLLM


def test_explicit_unsupported_precedes_overlap():
    result = judged("Hybrid search improves retrieval recall [1].",
                    [passage("Hybrid search may improve retrieval recall in future trials.")], "unsupported")
    assert not result.citations and result.status == "insufficient_evidence"


def test_short_claim_is_checked():
    text = "Hybrid search improves retrieval recall"
    result = judged(text + " [1]. Mortality doubled.", [passage(text)], "supported", [1])
    assert result.removed == 1 and "Mortality" not in result.answer and text in result.answer


def test_claim_drops_wrong_second_passage():
    text = "Hybrid search improves retrieval recall"
    result = judged(text + " [1,2].", [passage(text), passage("Other study.", 2)], "supported", [1])
    assert result.sentences[0].markers == [1] and "[2]" not in result.answer


def test_semantic_support_without_shared_terms():
    result = judged("Learning time fell fifty percent [1].", [passage("Training duration decreased by half.")],
                    "supported", [1])
    assert result.status == "ok" and result.sentences[0].supported


@pytest.mark.parametrize("items", [None, [None], [1], [{}], [{"claim": 1, "verdict": "supported", "passages": 1}]])
def test_invalid_claim_shape_degrades_safely(items):
    judge = JudgedNLI(FakeLLM(replies=[json.dumps({"claims": items})]))
    assert not judge.judge("The system works reliably [1].", [passage("The system works reliably.")])


def test_rewrite_consensus_keeps_cross_encoder_leaders():
    from citense.cloud.retriever import blend_weak_ranking
    ranking = [(str(i), v) for i, v in enumerate([.08, .04, .03, .025, .02, .01, .079])]
    result = blend_weak_ranking(ranking, 6)
    assert result[:3] == ranking[:3]
    assert ranking[-1] in result[:5] and sorted(result) == sorted(ranking)


def test_previous_paper_names_and_ordinals():
    from citense.cloud.references import preferred
    titles = {"a": "Dense Passage Retrieval for Open-Domain Question Answering",
              "b": "ColBERT: Efficient Search", "c": "Self-RAG: Learning to Retrieve"}
    history = [("Compare DPR and ColBERT.", "Both are retrieval methods.")]
    assert preferred("Which datasets did the second paper use?", history, titles) == ["b"]
    assert preferred("How did it work?", [("Explain Self-RAG.", "")], titles) == ["c"]
    assert not preferred("What does ColBERT do?", history, titles)


def test_complete_refusal_does_not_require_a_judge_call():
    from citense.rag.prompts import INSUFFICIENT
    llm = FakeLLM()
    judge = JudgedNLI(llm)
    assert not judge.judge(INSUFFICIENT, [passage("Research question")])
    assert not llm.calls
    judge.judge("The method improves retrieval [1]. " + INSUFFICIENT, [passage("The method improves retrieval.")])
    assert llm.calls


def test_report_prefers_home_section_over_off_topic_leaders():
    from citense.agents.paper_intel import focus_passages
    contexts = [passage("Results", 1), passage("Benchmarks", 2), passage("Contributions", 3)]
    for rc, title in zip(contexts, ["Results", "Setup", "Introduction"]):
        rc.chunk.section = title
    assert focus_passages("Key contributions", contexts, 2)[0] == contexts[2]


def test_dropping_a_source_must_not_strand_a_named_benchmark():
    text = "Two benchmarks were evaluated: ALPHA [1] and BETA [2]."
    result = judged(text, [passage("We evaluated ALPHA."), passage("We evaluated BETA.", 2)], "supported", [2])
    assert "ALPHA" not in result.answer
