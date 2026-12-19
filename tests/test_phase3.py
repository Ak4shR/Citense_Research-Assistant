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
