"""Minimal arXiv API client (search + PDF download) built on ``requests``.

API docs: https://info.arxiv.org/help/api/user-manual.html
arXiv asks clients to wait ~3 seconds between calls; we enforce that.
"""
from __future__ import annotations

import re
import threading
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


_throttle_lock = threading.Lock()
MAX_PDF_BYTES = 40 * 1024 * 1024
_ALLOWED_PDF_HOSTS = {"arxiv.org", "export.arxiv.org", "www.arxiv.org"}

# New-style ids (2401.12345, 0704.0001) and old-style ids (hep-th/9901001, math.GT/0309136), optional version.
_NEW_ID = r"\d{4}\.\d{4,5}"
_OLD_ID = r"[a-z][a-z\-]+(?:\.[A-Z]{2})?/\d{7}"
_REF_RE = re.compile(
    r"(?:arxiv\.org/(?:abs|pdf|html)/|ar5iv(?:\.labs)?\.arxiv\.org/(?:abs|html)/|alphaxiv\.org/(?:abs|overview)/|"
    r"10\.48550/arxiv\.|arxiv:\s*|(?<![\w./-]))"
    rf"({_NEW_ID}|{_OLD_ID})(v\d+)?(?:\.pdf)?(?![\w])",
    re.I,
)


def parse_arxiv_refs(text: str) -> list[str]:
    """Pull arXiv ids out of pasted links, DOIs or ids - one or many, any separators - without duplicates.

    >>> parse_arxiv_refs("https://arxiv.org/abs/2401.12345v2, arXiv:1706.03762 and hep-th/9901001")
    ['2401.12345', '1706.03762', 'hep-th/9901001']
    """
    out: list[str] = []
    for m in _REF_RE.finditer(text or ""):
        ref = m.group(1)
        if "/" in ref:  # old style: archive is lower-case, subject class upper-case
            archive, num = ref.split("/", 1)
            head, _, sub = archive.partition(".")
            ref = f"{head.lower()}{'.' + sub.upper() if sub else ''}/{num}"
        if ref not in out:
            out.append(ref)
    return out


def _throttle(min_interval: float = 3.0) -> None:
    """arXiv asks for at most one request every 3 seconds - shared by every visitor's thread."""
    global _last_call
    with _throttle_lock:
        wait = min_interval - (time.time() - _last_call)
        if wait > 0:
            time.sleep(wait)
        _last_call = time.time()


def parse_feed(xml_text: str) -> list[ArxivPaper]:
    root = ET.fromstring(xml_text)
    papers = []
    for entry in root.findall("a:entry", _NS):
        raw_id = (entry.findtext("a:id", default="", namespaces=_NS) or "").strip()
        arxiv_id = re.sub(r"^https?://(?:export\.)?arxiv\.org/abs/", "", raw_id)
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
    resp = requests.get(API_URL, params={"id_list": ",".join(ids), "max_results": len(ids)}, timeout=timeout,
                        headers={"User-Agent": "Citense/1.0 (research assistant)"})
    resp.raise_for_status()
    return parse_feed(resp.text)


def download_pdf(paper: ArxivPaper, timeout: int = 60, max_bytes: int = MAX_PDF_BYTES) -> bytes:
    from urllib.parse import urlparse

    url = paper.pdf_url or PDF_URL.format(id=paper.arxiv_id)
    if (urlparse(url).hostname or "").lower() not in _ALLOWED_PDF_HOSTS:  # only ever fetch from arXiv
        url = PDF_URL.format(id=paper.arxiv_id)
    if url.startswith("http://"):
        url = "https://" + url[len("http://"):]
    _throttle()
    with requests.get(url, timeout=timeout, headers={"User-Agent": "Citense/1.0"}, stream=True) as resp:
        resp.raise_for_status()
        data = bytearray()
        for block in resp.iter_content(64 * 1024):
            data.extend(block)
            if len(data) > max_bytes:
                raise ValueError(f"arXiv PDF {paper.arxiv_id} is larger than {max_bytes // (1024 * 1024)} MB")
    if not bytes(data[:5]).startswith(b"%PDF"):
        raise ValueError(f"arXiv did not return a PDF for {paper.arxiv_id}")
    return bytes(data)
