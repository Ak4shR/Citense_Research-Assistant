"""Minimal arXiv API client (search + PDF download) built on ``requests``.

API docs: https://info.arxiv.org/help/api/user-manual.html
arXiv asks clients to wait ~3 seconds between calls; we enforce that.
"""
from __future__ import annotations

import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Optional

import requests

API_URL = "https://export.arxiv.org/api/query"
PDF_URL = "https://arxiv.org/pdf/{id}"
_NS = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
_last_call = 0.0


@dataclass
class ArxivPaper:
    arxiv_id: str
    title: str
    summary: str
    authors: list[str] = field(default_factory=list)
    published: str = ""
    categories: list[str] = field(default_factory=list)
    pdf_url: str = ""

    @property
    def year(self) -> Optional[int]:
        return int(self.published[:4]) if self.published[:4].isdigit() else None

    @property
    def abs_url(self) -> str:
        return f"https://arxiv.org/abs/{self.arxiv_id}"


def _throttle(min_interval: float = 3.0) -> None:
    global _last_call
    wait = min_interval - (time.time() - _last_call)
    if wait > 0:
        time.sleep(wait)
    _last_call = time.time()


def parse_feed(xml_text: str) -> list[ArxivPaper]:
    root = ET.fromstring(xml_text)
    papers = []
    for entry in root.findall("a:entry", _NS):
        raw_id = (entry.findtext("a:id", default="", namespaces=_NS) or "").strip()
        arxiv_id = re.sub(r"^https?://arxiv\.org/abs/", "", raw_id)
        arxiv_id = re.sub(r"v\d+$", "", arxiv_id)
        title = re.sub(r"\s+", " ", entry.findtext("a:title", default="", namespaces=_NS)).strip()
        if not arxiv_id or not title or title.lower() == "error":
            continue
        pdf = ""
        for link in entry.findall("a:link", _NS):
            if link.get("title") == "pdf" or link.get("type") == "application/pdf":
                pdf = link.get("href", "")
        papers.append(
            ArxivPaper(
                arxiv_id=arxiv_id,
                title=title,
                summary=re.sub(r"\s+", " ", entry.findtext("a:summary", default="", namespaces=_NS)).strip(),
                authors=[(a.findtext("a:name", default="", namespaces=_NS) or "").strip()
                         for a in entry.findall("a:author", _NS)],
                published=entry.findtext("a:published", default="", namespaces=_NS) or "",
                categories=[c.get("term", "") for c in entry.findall("a:category", _NS)],
                pdf_url=pdf or PDF_URL.format(id=arxiv_id),
            )
        )
    return papers


def search(query: str, max_results: int = 10, sort_by: str = "relevance", timeout: int = 30) -> list[ArxivPaper]:
    """Search arXiv. ``query`` may use arXiv syntax, e.g. ``ti:"retrieval augmented" AND cat:cs.CL``."""
    if not query.strip():
        return []
    q = query if re.search(r"\b(ti|au|abs|cat|all|id):", query) else f"all:{query}"
    _throttle()
    resp = requests.get(
        API_URL,
        params={"search_query": q, "start": 0, "max_results": max_results, "sortBy": sort_by},
        timeout=timeout,
        headers={"User-Agent": "Citense/1.0 (research copilot)"},
    )
    resp.raise_for_status()
    return parse_feed(resp.text)


def fetch_by_ids(ids: list[str], timeout: int = 30) -> list[ArxivPaper]:
    ids = [i.strip() for i in ids if i.strip()]
    if not ids:
        return []
    _throttle()
    resp = requests.get(API_URL, params={"id_list": ",".join(ids), "max_results": len(ids)}, timeout=timeout)
    resp.raise_for_status()
    return parse_feed(resp.text)


def download_pdf(paper: ArxivPaper, timeout: int = 60) -> bytes:
    _throttle()
    resp = requests.get(paper.pdf_url, timeout=timeout, headers={"User-Agent": "Citense/1.0"})
    resp.raise_for_status()
    if not resp.content.startswith(b"%PDF"):
        raise ValueError(f"arXiv did not return a PDF for {paper.arxiv_id}")
    return resp.content
