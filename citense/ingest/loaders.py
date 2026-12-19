"""Loaders that turn PDFs / text / markdown into a :class:`ParsedDocument`.

A ParsedDocument is a list of page strings plus best-effort bibliographic metadata.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO, Optional, Union

from .text_utils import normalize_text

_YEAR_RE = re.compile(r"\b(19[89]\d|20[0-4]\d)\b")
_ARXIV_ID_RE = re.compile(r"arXiv:(\d{2})(\d{2})\.\d{4,5}", re.I)


@dataclass
class ParsedDocument:
    title: str
    pages: list[str]
    authors: list[str] = field(default_factory=list)
    year: Optional[int] = None
    abstract: Optional[str] = None
    source_name: str = ""

    @property
    def full_text(self) -> str:
        return "\n\n".join(self.pages)


class LoaderError(RuntimeError):
    pass


# --------------------------------------------------------------------------- metadata helpers
def guess_title(first_page: str, fallback: str = "Untitled document") -> str:
    """The title is usually the first reasonably long line(s) of page one."""
    lines = [ln.strip() for ln in first_page.splitlines() if ln.strip()]
    for i, ln in enumerate(lines[:12]):
        if ln.lower().startswith(("arxiv", "preprint", "proceedings", "published", "http", "doi")):
            continue
        if ln.startswith("#"):
            return ln.lstrip("#").strip()[:250]
        if 3 <= len(ln.split()) <= 25 and not ln.endswith(".") and not re.search(r"@|\buniversity\b", ln, re.I):
            title = ln
            # titles often wrap onto a second line
            if i + 1 < len(lines):
                nxt = lines[i + 1]
                if (2 <= len(nxt.split()) <= 12 and nxt[:1].isupper() and not re.search(r"[,@]|\d", nxt)
                        and not nxt.lower().startswith(("abstract", "author"))):
                    title = f"{title} {nxt}"
            return title[:250]
    return fallback


def guess_year(text: str, first_page: Optional[str] = None) -> Optional[int]:
    """Explicit 'Year:'/'Published' line > arXiv id > most frequent year on the first page (ties -> latest)."""
    m = re.search(r"(?im)^\s*(?:year|published(?: in| on)?|date)\s*[:\-]?\s*(?:[A-Za-z]+\s+)?(19[89]\d|20[0-4]\d)\b", text[:6000])
    if m:
        return int(m.group(1))
    m = _ARXIV_ID_RE.search(text)
    if m:
        return 2000 + int(m.group(1))
    head = first_page if first_page is not None else text[:3000]
    head = re.split(r"(?im)^\s*(?:\d+\.?\s*)?references\s*$", head)[0]
    years = [int(y) for y in _YEAR_RE.findall(head)]
    if not years:
        return None
    return max(set(years), key=lambda y: (years.count(y), y))


def guess_abstract(text: str) -> Optional[str]:
    m = re.search(r"(?is)\babstract\b[\s:.\-—]*(.{80,2500}?)(?:\n\s*\n|\n\s*(?:1\.?|I\.)?\s*introduction\b|\n#)", text)
    if m:
        return re.sub(r"\s+", " ", m.group(1)).strip()
    return None


def guess_authors(first_page: str, title: str) -> list[str]:
    m = re.search(r"(?im)^\s*(?:authors?|by)\s*[:\-]\s*(.+)$", first_page)
    if m:
        return [a.strip() for a in re.split(r",|;| and ", m.group(1)) if a.strip()][:20]
    return []


# --------------------------------------------------------------------------- loaders
def load_pdf(source: Union[str, Path, bytes, BinaryIO], name: str = "", *, max_pages: Optional[int] = None) -> ParsedDocument:
    """Extract text page-by-page with pypdf."""
    try:
        from pypdf import PdfReader
    except ImportError as e:  # pragma: no cover
        raise LoaderError("pypdf is required to read PDFs: pip install pypdf") from e

    if isinstance(source, (bytes, bytearray)):
        stream: Union[str, Path, BinaryIO] = io.BytesIO(source)
    else:
        stream = source
    try:
        reader = PdfReader(stream)
    except Exception as e:
        raise LoaderError("Could not open PDF. Check the file and export a new copy.") from e
    if reader.is_encrypted:
        try:
            if not reader.decrypt(""):
                raise LoaderError("PDF is encrypted")
        except Exception as e:
            raise LoaderError("PDF is encrypted") from e

    if max_pages and len(reader.pages) > max_pages:
        raise LoaderError(f"This document exceeds the {max_pages} page limit. Split it and try again.")
    pages: list[str] = []
    total = 0
    for page in reader.pages:
        try:
            pages.append(normalize_text(page.extract_text() or ""))
        except Exception:
            pages.append("")
        total += len(pages[-1])
        if max_pages and (len(pages[-1]) > 150_000 or total > 3_000_000):
            raise LoaderError("Too much text to process safely. Split the PDF and try again.")
    if not any(p.strip() for p in pages):
        raise LoaderError("No extractable text found (the PDF may be scanned images; run OCR first).")

    meta = reader.metadata or {}
    meta_title = (getattr(meta, "title", None) or "").strip() if meta else ""
    meta_author = (getattr(meta, "author", None) or "").strip() if meta else ""
    first = pages[0] if pages[0].strip() else next(p for p in pages if p.strip())
    fallback = Path(name).stem if name else "Untitled document"
    title = meta_title if len(meta_title.split()) >= 3 else guess_title(first, fallback)
    if meta_author.lower() in {"(anonymous)", "anonymous", "unknown", "author", "admin", "user"}:
        meta_author = ""
    authors = [a.strip() for a in re.split(r",|;| and ", meta_author) if a.strip()] if meta_author else guess_authors(first, title)
    full = "\n\n".join(pages)
    return ParsedDocument(
        title=title,
        pages=pages,
        authors=authors,
        year=guess_year(full, first),
        abstract=guess_abstract(full),
        source_name=name,
    )


def load_text(text: str, name: str = "", title: Optional[str] = None) -> ParsedDocument:
    """Plain text / markdown. Form-feeds or ``<!-- page -->`` markers split pages; otherwise ~600-word pages."""
    text = normalize_text(text)
    if "\f" in text or "<!-- page -->" in text:
        pages = [p.strip() for p in re.split(r"\f|<!-- page -->", text) if p.strip()]
    else:
        pages, cur, count = [], [], 0
        for para in text.split("\n\n"):
            cur.append(para)
            count += len(para.split())
            if count >= 600:
                pages.append("\n\n".join(cur))
                cur, count = [], 0
        if cur:
            pages.append("\n\n".join(cur))
    if not pages:
        raise LoaderError("Empty document")
    meta_year = None
    m = re.search(r"(?im)^\s*year\s*:\s*(\d{4})", text)
    if m:
        meta_year = int(m.group(1))
    fallback = Path(name).stem if name else "Untitled document"
    t = title or guess_title(pages[0], fallback)
    return ParsedDocument(
        title=t,
        pages=pages,
        authors=guess_authors(pages[0], t),
        year=meta_year or guess_year(text),
        abstract=guess_abstract(text),
        source_name=name,
    )


def load_file(path: Union[str, Path]) -> ParsedDocument:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return load_pdf(path, name=path.name)
    if suffix in {".txt", ".md", ".markdown"}:
        return load_text(path.read_text(encoding="utf-8", errors="replace"), name=path.name)
    raise LoaderError(f"Unsupported file type: {suffix} (use .pdf, .txt or .md)")
