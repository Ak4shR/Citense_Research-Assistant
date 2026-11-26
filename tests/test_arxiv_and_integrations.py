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
