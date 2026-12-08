"""Reference formatting for saved papers: BibTeX, RIS, APA 7, MLA 9 and IEEE."""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

FORMATS = ("bibtex", "ris", "apa", "mla", "ieee")


def _split_name(name: str) -> tuple[str, str]:
    """('Ashish Vaswani') -> ('Ashish', 'Vaswani'); 'Vaswani, Ashish' is understood too."""
    name = " ".join(name.split())
    if "," in name:
        last, first = (x.strip() for x in name.split(",", 1))
        return first, last
    parts = name.split(" ")
    if len(parts) == 1:
        return "", parts[0]
    # keep particles with the family name: 'van der Berg', 'de la Cruz'
    i = len(parts) - 1
    while i > 1 and parts[i - 1].lower() in {"van", "von", "der", "de", "la", "del", "da", "di", "le", "du"}:
        i -= 1
    return " ".join(parts[:i]), " ".join(parts[i:])


def _initials(first: str) -> str:
    out = []
    for token in first.replace(".", " ").split():
        out.append("-".join(p[0].upper() + "." for p in token.split("-") if p))
    return " ".join(out)


def _ascii(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def _clean_title(title: str) -> str:
    return " ".join((title or "Untitled").split()).rstrip(".")


def cite_key(paper: dict) -> str:
    authors = paper.get("authors") or []
    last = _split_name(authors[0])[1] if authors else "anon"
    word = next((w for w in re.findall(r"[A-Za-z]+", _clean_title(paper.get("title", "")))
                 if w.lower() not in {"a", "an", "the", "on", "of", "for", "and", "in", "to", "with"}), "paper")
    return re.sub(r"[^a-z0-9]", "", _ascii(f"{last}{paper.get('year') or 'nd'}{word}").lower()) or "paper"


def _venue(paper: dict) -> str:
    if paper.get("venue"):
        return paper["venue"]
    if paper.get("arxiv_id"):
        return f"arXiv preprint arXiv:{paper['arxiv_id']}"
    return ""


def _link(paper: dict) -> str:
    if paper.get("doi"):
        return f"https://doi.org/{paper['doi']}"
    if paper.get("arxiv_id"):
        return f"https://arxiv.org/abs/{paper['arxiv_id']}"
    return paper.get("url") or ""


def bibtex(paper: dict) -> str:
    def esc(s: str) -> str:
        return re.sub(r"([&%$#_])", r"\\\1", s)

    authors = " and ".join(f"{_split_name(a)[1]}, {_split_name(a)[0]}".strip(", ") for a in paper.get("authors") or [])
    fields: list[tuple[str, Optional[str]]] = [("title", "{" + esc(_clean_title(paper.get("title", ""))) + "}"),
                                               ("author", esc(authors) or None), ("year", str(paper.get("year") or "") or None)]
    if paper.get("arxiv_id") and not paper.get("venue"):
        kind = "article"
        fields += [("journal", f"arXiv preprint arXiv:{paper['arxiv_id']}"), ("eprint", paper["arxiv_id"]),
                   ("archivePrefix", "arXiv")]
    elif paper.get("venue"):
        kind = "inproceedings" if re.search(r"conf|proc|workshop|symposium|neurips|icml|iclr|acl|emnlp|cvpr|naacl|aaai",
                                            paper["venue"], re.I) else "article"
        fields.append(("booktitle" if kind == "inproceedings" else "journal", esc(paper["venue"])))
    else:
        kind = "misc"
    if paper.get("doi"):
        fields.append(("doi", paper["doi"]))
    if _link(paper):
        fields.append(("url", _link(paper)))
    body = ",\n".join(f"  {k} = {{{v}}}" if not v.startswith("{") else f"  {k} = {{{v}}}" for k, v in fields if v)
    return f"@{kind}{{{cite_key(paper)},\n{body}\n}}"


def ris(paper: dict) -> str:
    lines = ["TY  - " + ("JOUR" if paper.get("venue") else "GEN"), f"TI  - {_clean_title(paper.get('title', ''))}"]
    lines += [f"AU  - {_split_name(a)[1]}, {_split_name(a)[0]}".rstrip(", ") for a in paper.get("authors") or []]
    if paper.get("year"):
        lines.append(f"PY  - {paper['year']}")
    if _venue(paper):
        lines.append(f"JO  - {_venue(paper)}")
    if paper.get("doi"):
        lines.append(f"DO  - {paper['doi']}")
    if _link(paper):
        lines.append(f"UR  - {_link(paper)}")
    if paper.get("abstract"):
        lines.append(f"AB  - {' '.join(paper['abstract'].split())[:2000]}")
    lines.append("ER  - ")
    return "\n".join(lines)


def _apa_authors(authors: list[str]) -> str:
    names = [f"{_split_name(a)[1]}, {_initials(_split_name(a)[0])}".rstrip(", ") for a in authors]
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    if len(names) <= 20:
        return ", ".join(names[:-1]) + ", & " + names[-1]
    return ", ".join(names[:19]) + ", . . . " + names[-1]


def apa(paper: dict) -> str:
    authors = _apa_authors(paper.get("authors") or [])
    year = f"({paper.get('year') or 'n.d.'})."
    title = _clean_title(paper.get("title", "")) + "."
    venue = _venue(paper)
    parts = [p for p in (authors.rstrip(".") + "." if authors else "", year, title,
                         f"*{venue}*." if venue else "", _link(paper)) if p]
    return " ".join(parts)


def mla(paper: dict) -> str:
    authors = paper.get("authors") or []
    if not authors:
        who = ""
    else:
        f, l = _split_name(authors[0])
        who = f"{l}, {f}".strip(", ")
        if len(authors) == 2:
            who += f", and {authors[1]}"
        elif len(authors) > 2:
            who += ", et al"
        who += "."
    venue = _venue(paper)
    parts = [who, f"“{_clean_title(paper.get('title', ''))}.”", f"*{venue}*," if venue else "",
             f"{paper.get('year') or 'n.d.'}.", _link(paper)]
    return " ".join(p for p in parts if p).replace(",.", ".")


def ieee(paper: dict) -> str:
    names = [(_initials(_split_name(a)[0]) + " " + _split_name(a)[1]).strip() for a in paper.get("authors") or []]
    who = names[0] + " et al." if len(names) > 6 else (", ".join(names[:-1]) + (", and " if len(names) > 2 else " and ")
                                                       + names[-1] if len(names) > 1 else (names[0] if names else ""))
    venue = _venue(paper)
    parts = [f"{who}," if who else "", f"“{_clean_title(paper.get('title', ''))},”",
             f"*{venue}*," if venue else "", f"{paper.get('year') or 'n.d.'}."]
    if paper.get("doi"):
        parts.append(f"doi: {paper['doi']}.")
    return " ".join(p for p in parts if p)


def format_reference(paper: dict, style: str) -> str:
    style = style.lower()
    fn = {"bibtex": bibtex, "ris": ris, "apa": apa, "mla": mla, "ieee": ieee}.get(style)
    if fn is None:
        raise ValueError(f"Unknown citation style: {style}. Use one of: {', '.join(FORMATS)}")
    return fn(paper)


def format_references(papers: list[dict], style: str) -> str:
    refs = [format_reference(p, style) for p in papers]
    if style.lower() in ("bibtex", "ris"):
        return "\n\n".join(refs) + "\n"
    if style.lower() == "ieee":
        return "\n".join(f"[{i}] {r}" for i, r in enumerate(refs, 1)) + "\n"
    return "\n\n".join(sorted(refs, key=lambda r: r.lower())) + "\n"
