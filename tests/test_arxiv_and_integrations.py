from __future__ import annotations

import pytest

from citense.ingest import arxiv_client

FEED = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
  <entry>
    <id>http://arxiv.org/abs/2312.10997v5</id>
    <published>2023-12-18T07:47:33Z</published>
    <title>Retrieval-Augmented Generation for
      Large Language Models: A Survey</title>
    <summary>  Large language models   showcase impressive capabilities. </summary>
    <author><name>Yunfan Gao</name></author>
    <author><name>Yun Xiong</name></author>
    <link href="http://arxiv.org/abs/2312.10997v5" rel="alternate" type="text/html"/>
    <link title="pdf" href="http://arxiv.org/pdf/2312.10997v5" rel="related" type="application/pdf"/>
    <category term="cs.CL"/>
  </entry>
</feed>"""


def test_parse_feed():
    papers = arxiv_client.parse_feed(FEED)
    assert len(papers) == 1
    p = papers[0]
    assert p.arxiv_id == "2312.10997"
    assert p.title == "Retrieval-Augmented Generation for Large Language Models: A Survey"
    assert p.summary == "Large language models showcase impressive capabilities."
    assert p.authors == ["Yunfan Gao", "Yun Xiong"] and p.year == 2023
    assert p.pdf_url.endswith("2312.10997v5") and p.categories == ["cs.CL"]
    assert p.abs_url == "https://arxiv.org/abs/2312.10997"


class _Resp:
    def __init__(self, text="", content=b""):
        self.text, self.content = text, content

    def raise_for_status(self):
        pass

    def iter_content(self, size):
        for i in range(0, len(self.content), size):
            yield self.content[i:i + size]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_search_builds_query(monkeypatch):
    seen = {}
    monkeypatch.setattr(arxiv_client, "_throttle", lambda *a: None)

    def fake_get(url, params=None, timeout=None, headers=None):
        seen.update(params)
        return _Resp(FEED)

    monkeypatch.setattr(arxiv_client.requests, "get", fake_get)
    assert arxiv_client.search("hybrid retrieval", 3)[0].arxiv_id == "2312.10997"
    assert seen["search_query"] == "all:hybrid retrieval" and seen["max_results"] == 3
    arxiv_client.search('ti:"rag" AND cat:cs.CL')
    assert seen["search_query"] == 'ti:"rag" AND cat:cs.CL'
    assert arxiv_client.search("  ") == []


def test_download_pdf_validates_content(monkeypatch):
    monkeypatch.setattr(arxiv_client, "_throttle", lambda *a: None)
    paper = arxiv_client.parse_feed(FEED)[0]
    monkeypatch.setattr(arxiv_client.requests, "get", lambda *a, **k: _Resp(content=b"%PDF-1.7 ..."))
    assert arxiv_client.download_pdf(paper).startswith(b"%PDF")
    monkeypatch.setattr(arxiv_client.requests, "get", lambda *a, **k: _Resp(content=b"<html>captcha</html>"))
    with pytest.raises(ValueError):
        arxiv_client.download_pdf(paper)


def test_langchain_adapter(sample_app):
    pytest.importorskip("langchain_core")
    from citense.integrations.langchain_adapter import CitenseRetriever

    docs = CitenseRetriever(app=sample_app, k=3).invoke("PubMedQA accuracy")
    assert len(docs) == 3 and docs[0].metadata["title"]


def test_service_arxiv_ingest(make_app, monkeypatch):
    from pathlib import Path

    from citense import service

    pdf = Path(__file__).resolve().parent.parent / "data" / "sample" / "pdfs" / "02_hyrag_hybrid_retrieval.pdf"
    if not pdf.exists():
        pytest.skip("sample PDFs missing")
    paper = arxiv_client.parse_feed(FEED)[0]
    monkeypatch.setattr(service.arxiv_client, "download_pdf", lambda p: pdf.read_bytes())
    app = make_app(samples=False)
    doc, new = app.ingest_arxiv(paper)
    assert new and doc.source == "arxiv" and doc.title.startswith("Retrieval-Augmented Generation")
    assert doc.year == 2023 and doc.url == paper.abs_url and doc.authors == paper.authors


# ----------------------------------------------------------------------------- add by link
@pytest.mark.parametrize("text,expected", [
    ("https://arxiv.org/abs/2401.12345v2", ["2401.12345"]),
    ("https://arxiv.org/pdf/2401.12345v1.pdf", ["2401.12345"]),
    ("https://arxiv.org/pdf/2401.12345", ["2401.12345"]),
    ("https://arxiv.org/html/2401.12345v3", ["2401.12345"]),
    ("https://doi.org/10.48550/arXiv.2310.11511", ["2310.11511"]),
    ("arXiv:1706.03762 and arxiv: 1810.04805", ["1706.03762", "1810.04805"]),
    ("https://ar5iv.labs.arxiv.org/html/1810.04805", ["1810.04805"]),
    ("https://www.alphaxiv.org/abs/2401.12345", ["2401.12345"]),
    ("0704.0001", ["0704.0001"]),
    ("hep-th/9901001v2\nmath.gt/0309136", ["hep-th/9901001", "math.GT/0309136"]),
    ("2401.12345, 2401.12345v2", ["2401.12345"]),
    ("http://example.com/files/2401.12345.pdf call 1234.56 or 12.345", []),
    ("", []),
])
def test_parse_arxiv_refs(text, expected):
    assert arxiv_client.parse_arxiv_refs(text) == expected


def test_download_refuses_non_arxiv_hosts_and_huge_files(monkeypatch):
    monkeypatch.setattr(arxiv_client, "_throttle", lambda *a: None)
    seen = []

    def fake_get(url, **k):
        seen.append(url)
        return _Resp(content=b"%PDF-1.7 " + b"x" * 300)

    monkeypatch.setattr(arxiv_client.requests, "get", fake_get)
    paper = arxiv_client.ArxivPaper("2401.12345", "T", "S", pdf_url="http://169.254.169.254/latest/meta-data")
    arxiv_client.download_pdf(paper)
    assert seen == ["https://arxiv.org/pdf/2401.12345"]
    with pytest.raises(ValueError, match="larger than"):
        arxiv_client.download_pdf(paper, max_bytes=100)


def test_import_arxiv_links(make_app, monkeypatch):
    from pathlib import Path

    from citense import service

    pdf = Path(__file__).resolve().parent.parent / "data" / "sample" / "pdfs" / "02_hyrag_hybrid_retrieval.pdf"
    if not pdf.exists():
        pytest.skip("sample PDFs missing")
    paper = arxiv_client.parse_feed(FEED)[0]
    downloads = []
    monkeypatch.setattr(service.arxiv_client, "fetch_by_ids",
                        lambda ids: [paper] if paper.arxiv_id in ids else [])
    monkeypatch.setattr(service.arxiv_client, "download_pdf", lambda p: downloads.append(p) or pdf.read_bytes())
    app = make_app(samples=False)
    rows = app.import_arxiv_links(f"https://arxiv.org/abs/{paper.arxiv_id}v1 and arXiv:9999.99999")
    assert [r["status"] for r in rows] == ["added", "not_found"] and rows[0]["title"]
    assert any(c.doc_id == rows[0]["doc_id"] for c in app.retriever.chunks), "searchable straight away"
    again = app.import_arxiv_links(f"https://arxiv.org/pdf/{paper.arxiv_id}.pdf")
    assert again[0]["status"] == "exists" and len(downloads) == 1, "no second download"
    assert app.import_arxiv_links("no links here") == []

    def offline(ids):
        raise ConnectionError("down")

    monkeypatch.setattr(service.arxiv_client, "fetch_by_ids", offline)
    failed = app.import_arxiv_links("2401.00001")
    assert failed[0]["status"] == "failed" and "could not be reached" in failed[0]["error"]
