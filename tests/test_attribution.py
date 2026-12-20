from citense.ingest.chunker import chunk_pages
from evals.blockers import judged, passage


def test_caption_does_not_lend_a_subject_to_page_continuation():
    pages = ["Introduction\nThis differs from the older system, which",
             "Figure 7: Model-X learns to select documents.\nalways searches a fixed number of documents. "
             "Model-X selects evidence dynamically during generation."]
    chunks = chunk_pages("paper", pages)
    assert any(c.section == "Figure 7" and "learns to select" in c.text for c in chunks)
    assert not any("always searches" in c.text for c in chunks)
    assert any(c.section == "Introduction" and "selects evidence" in c.text for c in chunks)


def test_named_subject_cannot_borrow_another_models_predicate():
    text = "Model-X selects evidence dynamically. Model-Y always searches a fixed number of documents."
    wrong = judged("Model-X always searches a fixed number of documents [1].", [passage(text)], "supported", [1])
    right = judged("Model-Y always searches a fixed number of documents [1].", [passage(text)], "supported", [1])
    assert not wrong.citations
    assert right.citations


def test_already_indexed_merged_caption_overrides_false_positive_judge():
    text = "Figure 7: Model-X selects evidence dynamically. always searches a fixed number of documents."
    result = judged("Model-X always searches a fixed number of documents [1].", [passage(text)], "supported", [1])
    assert result.status == "insufficient_evidence"


def test_legacy_context_resumes_at_complete_sentence():
    from citense.ingest.chunker import separate_captions

    text = ("Figure 2: Model-X selects evidence dynamically. always searches a fixed number "
            "of documents and never checks answers. Model-X does check answers.")
    cleaned, _ = separate_captions(text)
    assert "never checks" not in cleaned
    assert "Model-X does check answers." in cleaned
    assert separate_captions("Table 3: Estimates from Lee et al. using all data.")[1] == {}


def test_equally_good_explicit_subject_is_valid():
    text = "Model-Y uses fixed retrieval. Model-X uses fixed retrieval."
    assert judged("Model-X uses fixed retrieval [1].", [passage(text)], "supported", [1]).citations
