from __future__ import annotations

import pytest

from citense.ingest.chunker import chunk_pages, detect_heading
from citense.ingest.loaders import LoaderError, guess_title, guess_year, load_file, load_pdf, load_text
from citense.ingest.text_utils import content_overlap, normalize_text, split_sentences, stable_id, tokenize

from .conftest import SAMPLE_PAPERS, SAMPLE_PDFS


# ------------------------------------------------------------------ text utils
def test_tokenize_keeps_technical_tokens_and_drops_stopwords():
    toks = tokenize("The nDCG@10 of GPT-4 is 71.3 on the BEIR benchmark")
    assert "ndcg@10" in toks and "gpt-4" in toks and "71.3" in toks
    assert "the" not in toks and "is" not in toks


def test_split_sentences_handles_abbreviations():
    s = split_sentences("We follow Smith et al. in this setup. Results improve, e.g. on NQ. Fig. 2 shows it.")
    assert len(s) == 3
    assert s[0].endswith("setup.")


def test_normalize_dehyphenates_and_collapses_space():
    assert normalize_text("retrie-\nval   augmented\n\n\n\ngeneration") == "retrieval augmented\n\ngeneration"


def test_content_overlap_weights_numbers():
    ev = "HyRAG reaches 45.8 EM on Natural Questions."
    assert content_overlap("HyRAG reaches 45.8 EM", ev) == pytest.approx(1.0)
    wrong = content_overlap("HyRAG reaches 99.9 EM", ev)
    assert wrong < 0.75  # a wrong number costs double
    assert content_overlap("", ev) == 1.0


def test_stable_id_deterministic():
    assert stable_id("a", "b") == stable_id("a", "b") != stable_id("a", "c")


# ------------------------------------------------------------------ loaders
def test_load_text_metadata_from_markdown():
    doc = load_file(SAMPLE_PAPERS / "02_hyrag_hybrid_retrieval.md")
    assert doc.title.startswith("HyRAG")
    assert doc.year == 2022
    assert doc.authors[0] == "Lena Okafor"
    assert doc.abstract and doc.abstract.startswith("We propose HyRAG")


def test_load_pdf_sample():
    pdf = SAMPLE_PDFS / "03_rerank_or_not.pdf"
    if not pdf.exists():
        pytest.skip("sample PDFs not generated")
    doc = load_pdf(pdf.read_bytes(), name=pdf.name)
    assert doc.title.startswith("Rerank or Not")
    assert doc.year == 2023
    assert len(doc.pages) >= 2
    assert "(anonymous)" not in doc.authors


def test_load_pdf_rejects_garbage():
    with pytest.raises(LoaderError):
        load_pdf(b"not a pdf at all", name="x.pdf")


def test_load_file_rejects_unknown_type(tmp_path):
    p = tmp_path / "x.docx"
    p.write_text("hi")
    with pytest.raises(LoaderError):
        load_file(p)


def test_guess_year_prefers_explicit_line_over_citations():
    text = "My Paper Title Here\nYear: 2023\nAs shown by Smith (2019) and Lee (2019)..."
    assert guess_year(text) == 2023
    assert guess_year("arXiv:2104.12345 something 2019") == 2021


def test_guess_title_skips_boilerplate():
    first = "arXiv preprint 2024\nA Study of Hybrid Retrieval for Science\nJane Doe, University of X\nAbstract"
    assert guess_title(first) == "A Study of Hybrid Retrieval for Science"


def test_load_text_splits_long_text_into_pages():
    text = "\n\n".join(["word " * 200] * 7)
    doc = load_text(text, title="T")
    assert len(doc.pages) >= 2


# ------------------------------------------------------------------ chunker
@pytest.fixture
def paper_pages():
    return load_file(SAMPLE_PAPERS / "01_sparse_still_matters.md").pages


def test_detect_heading_variants():
    assert detect_heading("## 3 Results") == "3 Results"
    assert detect_heading("3.2 Hybrid Retrieval") == "3.2 Hybrid Retrieval"
    assert detect_heading("Abstract") == "Abstract"
    assert detect_heading("This is a normal sentence that ends with a period.") is None
    assert detect_heading("12.5 34.1 56.0") is None


def test_chunks_have_sections_pages_and_no_references(paper_pages):
    chunks = chunk_pages("d1", paper_pages, chunk_size=120, overlap=20)
    sections = {c.section for c in chunks}
    assert {"Abstract", "Introduction", "Results", "Limitations"} <= sections
    assert not any("Robertson and Zaragoza" in c.text for c in chunks), "references must be dropped"
    assert all(c.page >= 1 for c in chunks)
    assert [c.index for c in chunks] == list(range(len(chunks)))
    assert len({c.chunk_id for c in chunks}) == len(chunks)


def test_references_kept_when_requested(paper_pages):
    chunks = chunk_pages("d1", paper_pages, drop_references=False)
    assert any("Robertson and Zaragoza" in c.text for c in chunks)


def test_chunks_are_sentence_aligned_with_overlap(paper_pages):
    chunks = chunk_pages("d1", paper_pages, chunk_size=60, overlap=25)
    prose = [c for c in chunks[1:] if "|" not in c.text]  # chunk 0 is the title/author header
    assert all(c.text.rstrip()[-1] in ".!?)" for c in prose)
    same_section = [(a, b) for a, b in zip(chunks, chunks[1:]) if a.section == b.section and "|" not in a.text + b.text]
    assert same_section, "expected consecutive chunks in one section"
    a, b = same_section[0]
    last_sentence = split_sentences(a.text)[-1]
    assert last_sentence in b.text, "overlap should repeat the trailing sentence"


def test_tables_are_kept_as_one_unit(paper_pages):
    chunks = chunk_pages("d1", paper_pages, chunk_size=400)
    table_chunks = [c for c in chunks if "| Method |" in c.text]
    assert len(table_chunks) == 1
    assert "| DPR | 41.5 |" in table_chunks[0].text


def test_giant_sentence_is_hard_split():
    pages = ["## Results\n" + " ".join(["token"] * 1000)]
    chunks = chunk_pages("d", pages, chunk_size=200, overlap=20)
    assert len(chunks) >= 5
    assert max(len(c.text.split()) for c in chunks) <= 200


def test_repeated_unnumbered_heading_is_not_a_new_section():
    pages = ["2 Method\nWe describe the method in detail here today.\nResults\nThe method works very well indeed.\n"
             "Method\nNQ 41.5"]
    chunks = chunk_pages("d", pages, chunk_size=200)
    assert [c.section for c in chunks] == ["Method", "Results"]


def test_pdf_errors_never_echo_input():
    with pytest.raises(LoaderError) as err:
        load_pdf(b"broken example contents")
    assert "example contents" not in str(err.value)


def test_pdf_limits_before_extraction_and_password_protection():
    from io import BytesIO
    from pypdf import PdfWriter
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.add_blank_page(width=200, height=200)
    data = BytesIO()
    writer.write(data)
    with pytest.raises(LoaderError, match="page limit"):
        load_pdf(data.getvalue(), max_pages=1)
    writer.encrypt("local-test")
    data = BytesIO()
    writer.write(data)
    with pytest.raises(LoaderError, match="encrypted"):
        load_pdf(data.getvalue())
