import pytest

from citense.rag.guardrails import check_answer
from citense.schemas import Chunk, RetrievedChunk


class OptimisticJudge:
    def score(self, *_):
        return .99, .0

    def verdict(self, *_):
        return "supported"


def checked(answer, *passages):
    contexts = [RetrievedChunk(chunk=Chunk(chunk_id=str(i), doc_id="x", index=i, page=4, text=text),
                               title="Study") for i, text in enumerate(passages)]
    return check_answer(answer, contexts, nli=OptimisticJudge(), strict=True)


def test_dpr_optimistic_judge_cannot_invent_training_sets():
    text = "DPR trains on Natural Questions, WebQuestions, TriviaQA, TREC, and SQuAD v1.1 [1]."
    partial = "DPR trains on SQuAD v1.1."
    result = checked(text, partial, text)
    assert result.removed == 1 and not result.citations


@pytest.mark.parametrize("missing", ["Natural Questions", "WebQuestions", "TriviaQA", "TREC", "SQuAD v1.1"])
def test_each_item_is_required_even_with_nearly_complete_overlap(missing):
    text = "DPR trains on Natural Questions, WebQuestions, TriviaQA, TREC, and SQuAD v1.1"
    assert checked(text + " [1].", text.replace(missing, "another dataset")).removed == 1
    assert checked(text + " [1].", text).removed == 0


@pytest.mark.parametrize("answer,passage", [
    ("Training uses Alpha and Beta", "Training uses Alpha and Betamax."),
    ("The corpus includes apples, bananas and oranges", "The corpus includes apples and oranges."),
    ("Models train on Red Cloud and Blue Skies", "Models train on Cloud and Blue Skies."),
    ("We train on Alpha, Beta and Gamma", "We train on Alpha. We evaluate on Beta and Gamma."),
])
def test_partial_match_and_wrong_relationship(answer, passage):
    assert checked(answer + " [1].", passage).removed == 1


def test_single_survivor_drops_list_introduction():
    answer = "Here is a brief list of the training datasets:\n- The system trains on Alpha [1].\n- Unsupported 999 [1]."
    result = checked(answer, "The system trains on Alpha.")
    assert "brief list" not in result.answer and "Alpha" in result.answer
