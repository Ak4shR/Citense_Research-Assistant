"""Section-aware, sentence-aligned chunking with overlap.

Why this design?
* Chunks never cut a sentence in half, so every citation points to readable evidence.
* Each chunk remembers its page number and section heading -> precise citations
  ("Smith 2023, p.4, Results") and a contextual header for better retrieval.
* The References section is skipped by default: bibliographies are full of keywords
  and otherwise pollute BM25 results.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..schemas import Chunk
from .text_utils import split_sentences, stable_id, word_count

_CANONICAL = (
    r"abstract|introduction|related work|background|preliminaries|methods?|methodology|approach|"
    r"model|materials and methods|experiments?|experimental setup|setup|evaluation|results?|"
    r"results and discussion|discussion|analysis|ablations?|ablation study|conclusions?|"
    r"limitations|future work|references|bibliography|acknowledge?ments|appendix"
)
_HEADING_RES = [
    re.compile(r"^#{1,6}\s+(?P<h>.{2,90})$"),  # markdown
    re.compile(rf"^(?:\d+(?:\.\d+)*\.?|[IVX]+\.)?\s*(?P<h>(?:{_CANONICAL})\b[\w ,:&\-]{{0,50}})$", re.I),
    re.compile(r"^(?P<h>\d+(?:\.\d+)*\.?\s+[A-Z][A-Za-z0-9 ,:&\-]{2,70})$"),  # "3.2 Hybrid Retrieval"
]
_REFERENCE_RE = re.compile(r"^(?:\d+\.?\s*)?(references|bibliography)\b", re.I)


def detect_heading(line: str) -> str | None:
    line = line.strip()
    if not line or len(line) > 95 or line.endswith((".", ",", ";")) and not line.startswith("#"):
        return None
    for rx in _HEADING_RES:
        m = rx.match(line)
        if m:
            h = m.group("h").strip().lstrip("#").strip()
            # avoid treating table rows / numbers-only lines as headings
            if sum(ch.isalpha() for ch in h) < 3:
                return None
            return h
    return None


@dataclass
class _Unit:
    text: str
    page: int
    section: str


_CAPTION = re.compile(r"\b((?:Fig(?:ure)?\.?|Table)\s+\d+[a-z]?)\s*[:.]\s+", re.I)
_CONTINUATION = re.compile(r"(?<=[a-z]{5}\.)\s+(?=[a-z]{3,}\b)")
_RESUME = re.compile(r"[.!?](?:\s+(?=[A-Z])|\s*$)")


def separate_captions(text: str) -> tuple[str, dict[str, str]]:
    """Isolate captions interrupted by a subjectless page continuation.

    Preserve the original PDF pages. Quarantine the orphan up to the next
    complete sentence rather than inventing a subject or a page reference.
    Works with both PDF newlines and already packed passages.
    """
    labels = {}
    parts = []
    cursor = 0
    for match in _CAPTION.finditer(text):
        if match.start() < cursor:
            continue
        # Only close-by transitions are credible caption boundaries.
        orphan = _CONTINUATION.search(text, match.end(), match.end() + 500)
        if not orphan or text[match.end():orphan.start()].count(". ") > 1:
            continue
        caption = text[match.start():orphan.start()].replace("\n", " ")
        if "\n\n" in text[match.start():orphan.start()] or len(caption.split()) < 5:
            continue
        end = _RESUME.search(text, orphan.end())
        if not end and len(text) - orphan.start() > 500:
            continue
        parts.extend((text[cursor:match.start()], "\n", caption, "\n"))
        labels[caption] = match[1]
        cursor = end.end() if end else len(text)
    return "".join(parts) + text[cursor:], labels


def _units(pages: list[str], drop_references: bool) -> list[_Unit]:
    """Turn pages into sentence units annotated with page + section."""
    units: list[_Unit] = []
    section = ""
    in_refs = False
    seen: set[str] = set()
    for page_no, page in enumerate(pages, start=1):
        buffer: list[str] = []

        def flush() -> None:
            if buffer and not in_refs:
                for s in split_sentences("\n".join(buffer)):
                    units.append(_Unit(s, page_no, section))
            buffer.clear()

        table: list[str] = []

        def flush_table() -> None:
            if table and not in_refs:
                units.append(_Unit("\n".join(table), page_no, section))
            table.clear()

        # Split at indexing time only with evidence of an unfinished relative
        # clause on the previous page. Footnotes may follow that clause.
        previous = pages[page_no - 2][-600:] if page_no > 1 else ""
        isolated = {}
        if re.search(r"\b(?:which|that|who|where|whose)\s*(?:\n\d.*)?\Z", previous, re.I | re.S):
            page, isolated = separate_captions(page)
        for raw in page.split("\n"):
            line = raw.strip()
            if not in_refs and line in isolated:
                flush_table()
                flush()
                units.append(_Unit(line, page_no, isolated[line]))
                continue
            if line.count("|") >= 2:  # markdown / text table row: keep the table as one unit
                flush()
                table.append(line)
                continue
            flush_table()
            if not line:
                buffer.append("")
                continue
            heading = detect_heading(line)
            if heading:
                name = re.sub(r"^\d+(?:\.\d+)*\.?\s*", "", heading.lstrip("#").strip()).strip().lower()
                numbered = bool(re.match(r"^(?:#|\d|[IVX]+\.)", line))
                if not numbered and name in seen:
                    heading = None  # e.g. a table cell "Method" - real sections rarely repeat
                else:
                    seen.add(name)
            if heading:
                flush()
                section = re.sub(r"^\d+(?:\.\d+)*\.?\s*", "", heading).strip()
                in_refs = drop_references and bool(_REFERENCE_RE.match(heading))
                continue
            buffer.append(line)
        flush_table()
        flush()
    return units


def chunk_pages(
    doc_id: str,
    pages: list[str],
    chunk_size: int = 220,
    overlap: int = 40,
    drop_references: bool = True,
) -> list[Chunk]:
    """Greedy sentence packing: add sentences until ``chunk_size`` words, then start a new
    chunk that re-uses the last ``overlap`` words worth of sentences. A new section always
    starts a new chunk so that a chunk has exactly one section label."""
    if overlap >= chunk_size:
        overlap = chunk_size // 4
    units = _units(pages, drop_references)
    chunks: list[Chunk] = []
    cur: list[_Unit] = []
    cur_words = 0
    fresh = 0  # sentences added since the last emit (overlap sentences don't count)

    def emit() -> None:
        nonlocal cur, cur_words, fresh
        if not cur or fresh == 0:
            return
        parts = [f"\n\n{u.text}\n\n" if u.text.count("|") >= 2 else u.text for u in cur]
        text = re.sub(r" *\n\n+ *", "\n\n", " ".join(parts)).strip()
        if word_count(text) >= 5:
            idx = len(chunks)
            chunks.append(
                Chunk(
                    chunk_id=f"{doc_id}:{idx:04d}:{stable_id(text, length=6)}",
                    doc_id=doc_id,
                    index=idx,
                    text=text,
                    page=cur[0].page,
                    section=cur[0].section,
                )
            )
        # overlap: keep trailing sentences up to `overlap` words (same section only)
        keep: list[_Unit] = []
        kept = 0
        for u in reversed(cur):
            w = word_count(u.text)
            if kept + w > overlap:
                break
            keep.insert(0, u)
            kept += w
        cur, cur_words, fresh = keep, kept, 0

    for u in units:
        w = word_count(u.text)
        if cur and u.section != cur[-1].section:
            emit()
            cur, cur_words, fresh = [], 0, 0  # no overlap across sections
        if cur and cur_words + w > chunk_size:
            emit()
        # a single giant "sentence" (e.g. a table dump) is hard-split
        if w > chunk_size * 1.5:
            words = u.text.split()
            emit()
            for i in range(0, len(words), chunk_size):
                cur = [_Unit(" ".join(words[i:i + chunk_size]), u.page, u.section)]
                cur_words, fresh = len(cur[0].text.split()), 1
                emit()
            cur, cur_words, fresh = [], 0, 0
            continue
        cur.append(u)
        cur_words += w
        fresh += 1
    emit()
    return chunks
