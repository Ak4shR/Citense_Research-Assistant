"""Regression tests from real use: correct paraphrases must survive strict fact-checking, invented or wrong claims
must not. Uses the 'Rerank or Not?' demo paper and a scripted NLI model that behaves like a small NLI model:
it can only entail a two-part claim when it sees both sentences, and gives modest scores to faithful paraphrases."""
from __future__ import annotations

from pathlib import Path

from citense.ingest.chunker import chunk_pages
from citense.rag.guardrails import check_answer
from citense.schemas import RetrievedChunk

PAPER = (Path(__file__).resolve().parent.parent / "data/sample/papers/03_rerank_or_not.md").read_text()
CHUNKS = {c.section: c for c in chunk_pages("rr", [PAPER], 220, 40, True)}


def rc(section: str) -> RetrievedChunk:
    c = CHUNKS[section]
    return RetrievedChunk(chunk=c, title="Rerank or Not?", year=2023)


class SmallNLI:
    """Deterministic stand-in for cross-encoder/nli-deberta-v3-xsmall."""

    name = "scripted-nli"

    def score(self, premise: str, hypothesis: str):
        p, h = premise.lower(), hypothesis.lower()
        if "lowers faithfulness" in h or "hurts" in h:
            return 0.03, 0.9
        if "300 answers" in h and "single cross-encoder" in h:
            return (0.86, 0.02) if ("300 answers" in p and "single cross-encoder" in p) else (0.31, 0.03)
        if "hypothes" in h and "faithfulness" in h:
            return (0.34, 0.04) if "hypothesise" in p else (0.1, 0.05)
        if "trained on scifact" in h or "gpt-4" in h:
            return 0.04, 0.12
        return (0.7, 0.02) if any(w in p for w in h.split()[:3]) else (0.2, 0.05)


CONTEXTS = [rc("Abstract"), rc("Introduction"), rc("Method"), rc("Results"), rc("Discussion"), rc("Limitations")]
NLI = SmallNLI()


def check(text: str):
    return check_answer(text, CONTEXTS, nli=NLI, strict=True)


def test_two_part_limitation_claim_is_kept():
    rep = check("However, the proposed architecture has some limitations, including annotation covering only 300 "
                "answers and evaluating a single cross-encoder [6].")
    assert rep.sentences[0].supported, rep.sentences[0]
    assert "300 answers" in rep.answer and rep.removed == 0


def test_faithful_paraphrase_of_hypothesis_is_kept():
    rep = check("The architecture is designed to improve retrieval-augmented generation (RAG) by better ranking the "
                "context, which is hypothesized to improve not only accuracy but also faithfulness [2].")
    assert rep.sentences[0].supported, rep.sentences[0]


def test_wrong_citation_is_repaired_not_deleted():
    rep = check("Annotation covered only 300 answers and the study evaluated a single cross-encoder [1].")
    s = rep.sentences[0]
    assert s.supported and s.markers == [6] and "[6]" in rep.answer and "[1]" not in rep.answer
    assert any("Corrected 1 citation" in w for w in rep.warnings)


def test_invented_and_wrong_claims_are_still_removed():
    rep = check("The cross-encoder was trained on SciFact by the authors [3]. "
                "Reranking lowers faithfulness on Natural Questions [1]. "
                "Reranking the top 20 candidates improves exact match on Natural Questions to 52.9 [1]. "
                "Reranking more than 30 candidates gives no further benefit but increases latency linearly [4].")
    def verdict(start):
        s = next(x for x in rep.sentences if x.sentence.startswith(start))
        return s.supported, s.reason

    assert verdict("The cross-encoder was trained") == (False, "weakly supported by the cited source")
    assert verdict("Reranking lowers faithfulness") == (False, "contradicts the cited source")
    assert verdict("Reranking the top 20")[1].startswith("number(s) 52.9")
    assert verdict("Reranking more than 30") == (True, "")
    assert rep.removed == 3 and "linearly" in rep.answer and "SciFact by the authors" not in rep.answer


def test_miscited_number_is_repaired_but_invented_number_is_not():
    ok = check("Faithfulness rose from 72.4 to 81.5 with reranking [6].")
    assert ok.sentences[0].supported and ok.sentences[0].markers != [6]
    bad = check("Faithfulness rose from 72.4 to 93.1 with reranking [6].")
    assert not bad.sentences[0].supported and bad.sentences[0].markers == [6]


def test_contradiction_is_never_repaired_onto_another_passage():
    rep = check("Reranking hurts answer faithfulness [5].")
    assert not rep.sentences[0].supported and rep.sentences[0].markers == [5]


def test_quote_mode_reports_use_the_papers_own_sections(tmp_path):
    """Regression from the live app: without an AI key, reports said 'Not covered' for Method, Data and Limitations
    even though the paper has those sections."""
    from citense.llm.clients import ExtractiveClient
    from citense.service import Citense

    from .conftest import make_settings

    app = Citense(make_settings(tmp_path / "ws"), llm=ExtractiveClient())
    app.ingest_samples()
    covered = 0
    for d in app.documents():
        covered += sum(s.status == "verified" for s in app.paper_report(d.doc_id).sections)
    assert covered >= 48, covered  # of 56 (8 papers x 7 sections); was ~35 before
    chunking = next(d for d in app.documents() if d.title.startswith("Chunking"))
    rep = app.cached_report(chunking.doc_id)
    assert "We test four strategies" in rep.section("Method & architecture").text
    assert "QASPER contains only NLP papers" in rep.section("Limitations & future work").text


def test_a_hedge_next_to_a_cited_answer_does_not_throw_the_answer_away():
    """Regression: the model answered the limitations with citations, then added that the sources "do not contain
    enough information to answer this question fully", and the whole answer was replaced by a refusal."""
    text = ("Annotation covered only 300 answers [6]. The provided sources do not contain enough information to "
            "answer this question fully.")
    rep = check(text)
    assert rep.status != "insufficient_evidence" and "300 answers" in rep.answer
    assert "enough information" not in rep.answer
    assert check("The provided sources do not contain enough information to answer this question.").status == \
        "insufficient_evidence"
