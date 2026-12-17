"""Paper discovery through the Semantic Scholar Academic Graph API: search, related papers, citations, references.

Works without an API key (shared rate limit); set ``SEMANTIC_SCHOLAR_API_KEY`` for a dedicated one. Responses are
cached in-process for a few minutes, so the same lookups from many people cost one upstream call.
"""
from __future__ import annotations

import ipaddress
import logging
import re
import socket
import threading
import time
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import urlparse

import requests

log = logging.getLogger(__name__)

GRAPH = "https://api.semanticscholar.org/graph/v1"
RECS = "https://api.semanticscholar.org/recommendations/v1"
FIELDS = ("paperId,title,authors,year,venue,abstract,externalIds,citationCount,influentialCitationCount,"
          "openAccessPdf,url,publicationDate,tldr")
LITE_FIELDS = "paperId,title,authors,year,venue,externalIds,citationCount,openAccessPdf,url"
MAX_PDF_BYTES = 40 * 1024 * 1024


class DiscoveryError(RuntimeError):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


@dataclass
class ScholarPaper:
    s2_id: str
    title: str
    authors: list[str] = field(default_factory=list)
    year: Optional[int] = None
    venue: str = ""
    abstract: str = ""
    tldr: str = ""
    arxiv_id: Optional[str] = None
    doi: Optional[str] = None
    citation_count: int = 0
    influential_citations: int = 0
    pdf_url: Optional[str] = None
    url: str = ""
    context: str = ""  # for citations/references: the sentence that cites the paper, when available

    def to_dict(self) -> dict:
        return dict(self.__dict__)


def _paper(raw: dict) -> Optional[ScholarPaper]:
    if not raw or not raw.get("paperId") or not raw.get("title"):
        return None
    ext = raw.get("externalIds") or {}
    pdf = (raw.get("openAccessPdf") or {}).get("url") or None
    return ScholarPaper(
        s2_id=raw["paperId"], title=" ".join(raw["title"].split()),
        authors=[a.get("name", "") for a in (raw.get("authors") or []) if a.get("name")],
        year=raw.get("year"), venue=raw.get("venue") or "", abstract=(raw.get("abstract") or "").strip(),
        tldr=((raw.get("tldr") or {}).get("text") or "").strip(), arxiv_id=ext.get("ArXiv"), doi=ext.get("DOI"),
        citation_count=raw.get("citationCount") or 0, influential_citations=raw.get("influentialCitationCount") or 0,
        pdf_url=pdf, url=raw.get("url") or f"https://www.semanticscholar.org/paper/{raw['paperId']}")


def paper_ref(arxiv_id: Optional[str] = None, doi: Optional[str] = None, s2_id: Optional[str] = None) -> Optional[str]:
    """Semantic Scholar paper identifier for a paper we know by arXiv id, DOI or S2 id."""
    if s2_id:
        return s2_id
    if arxiv_id:
        return "ARXIV:" + re.sub(r"v\d+$", "", arxiv_id)
    if doi:
        return f"DOI:{doi}"
    return None


class SemanticScholar:
    def __init__(self, api_key: str = "", timeout: float = 20.0, ttl: float = 900.0,
                 session: Optional[requests.Session] = None):
        self.api_key = api_key
        self.timeout = timeout
        self.ttl = ttl
        self.http = session or requests.Session()
        self._cache: dict[tuple, tuple[float, object]] = {}
        self._lock = threading.Lock()

    def _get(self, url: str, params: dict) -> dict:
        key = (url, tuple(sorted(params.items())))
        now = time.time()
        with self._lock:
            hit = self._cache.get(key)
            if hit and now - hit[0] < self.ttl:
                return hit[1]  # type: ignore[return-value]
        headers = {"x-api-key": self.api_key} if self.api_key else {}
        for attempt in range(3):
            try:
                r = self.http.get(url, params=params, headers=headers, timeout=self.timeout)
            except requests.RequestException as e:
                if attempt == 2:
                    raise DiscoveryError(f"Semantic Scholar could not be reached ({type(e).__name__}).", 503) from e
                time.sleep(1.0 * (attempt + 1))
                continue
            if r.status_code == 429 and attempt < 2:
                time.sleep(1.5 * (attempt + 1))
                continue
            if r.status_code == 429:
                raise DiscoveryError("Semantic Scholar is busy right now - please try again in a minute.", 429)
            if r.status_code == 404:
                raise DiscoveryError("Semantic Scholar doesn't know this paper.", 404)
            if r.status_code >= 400:
                raise DiscoveryError(f"Semantic Scholar returned an error ({r.status_code}).", 502)
            data = r.json()
            with self._lock:
                if len(self._cache) > 2000:
                    self._cache.clear()
                self._cache[key] = (now, data)
            return data
        raise DiscoveryError("Semantic Scholar could not be reached.", 503)  # pragma: no cover

    def search(self, query: str, limit: int = 10, year: Optional[str] = None,
               open_access: bool = False) -> list[ScholarPaper]:
        query = " ".join((query or "").split())[:300]
        if len(query) < 2:
            return []
        params = {"query": query, "limit": max(1, min(limit, 25)), "fields": FIELDS}
        if year:
            params["year"] = year
        if open_access:
            params["openAccessPdf"] = ""
        data = self._get(f"{GRAPH}/paper/search", params)
        return [p for p in (_paper(x) for x in data.get("data") or []) if p]

    def paper(self, ref: str) -> ScholarPaper:
        p = _paper(self._get(f"{GRAPH}/paper/{ref}", {"fields": FIELDS}))
        if p is None:
            raise DiscoveryError("Semantic Scholar doesn't know this paper.", 404)
        return p

    def recommendations(self, ref: str, limit: int = 10) -> list[ScholarPaper]:
        s2_id = ref if ":" not in ref else self.paper(ref).s2_id
        data = self._get(f"{RECS}/papers/forpaper/{s2_id}", {"limit": max(1, min(limit, 25)), "fields": FIELDS})
        return [p for p in (_paper(x) for x in data.get("recommendedPapers") or []) if p]

    def _edges(self, ref: str, kind: str, limit: int) -> list[ScholarPaper]:
        key = "citingPaper" if kind == "citations" else "citedPaper"
        # on these endpoints the requested fields describe the citing / cited paper
        data = self._get(f"{GRAPH}/paper/{ref}/{kind}", {"limit": max(1, min(limit, 100)),
                                                         "fields": f"contexts,{LITE_FIELDS}"})
        out = []
        for edge in data.get("data") or []:
            p = _paper(edge.get(key) or {})
            if p:
                ctx = [c for c in edge.get("contexts") or [] if c]
                p.context = " ".join(ctx[0].split())[:400] if ctx else ""
                out.append(p)
        return out

    def citations(self, ref: str, limit: int = 20) -> list[ScholarPaper]:
        """Papers that cite this one (most-cited first)."""
        return sorted(self._edges(ref, "citations", limit), key=lambda p: -p.citation_count)

    def references(self, ref: str, limit: int = 50) -> list[ScholarPaper]:
        """Papers this one cites (most-cited first)."""
        return sorted(self._edges(ref, "references", limit), key=lambda p: -p.citation_count)


# ---------------------------------------------------------------------------- open-access PDFs
def _public_host(host: str) -> bool:
    """True when every address the host resolves to is public (no SSRF into private networks)."""
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        # only addresses routable on the public internet (rules out 0.0.0.0, private, loopback, link-local,
        # carrier-grade NAT, documentation and reserved ranges)
        if not ip.is_global or ip.is_multicast:
            return False
    return bool(infos)


def download_open_pdf(url: str, timeout: float = 45.0, max_bytes: int = MAX_PDF_BYTES,
                      session: Optional[requests.Session] = None) -> bytes:
    """Fetch an open-access PDF (https only, public hosts only, size-capped, redirects checked hop by hop)."""
    http = session or requests.Session()
    for _ in range(5):
        u = urlparse(url)
        if u.scheme != "https" or not u.hostname or not _public_host(u.hostname):
            raise DiscoveryError("This PDF link can't be fetched safely.", 400)
        r = http.get(url, timeout=timeout, stream=True, allow_redirects=False,
                     headers={"User-Agent": "Citense/2.0 (research assistant)", "Accept": "application/pdf"})
        if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
            url = requests.compat.urljoin(url, r.headers["location"])
            continue
        if r.status_code >= 400:
            raise DiscoveryError(f"The PDF host returned an error ({r.status_code}).", 502)
        buf = bytearray()
        for piece in r.iter_content(65536):
            buf.extend(piece)
            if len(buf) > max_bytes:
                raise DiscoveryError("This PDF is too large (over 40 MB).", 413)
        if not bytes(buf[:1024]).lstrip().startswith(b"%PDF"):
            raise DiscoveryError("The open-access link didn't return a PDF.", 415)
        return bytes(buf)
    raise DiscoveryError("Too many redirects fetching the PDF.", 502)
