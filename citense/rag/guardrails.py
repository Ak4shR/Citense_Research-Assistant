"""Guardrails for grounded answering.

Input side
    * question validation (length / emptiness)
    * prompt-injection neutralisation inside retrieved passages
Output side
    * citation parsing + validation: markers must point to a real, provided source
    * sentence-level support scoring: does the cited passage actually contain the claim?
    * numeric hallucination check: every number in the answer must appear in the sources
    * status decision: ok / low_confidence / insufficient_evidence
All results are packed into the Pydantic :class:`GroundedAnswer` model.
"""
from __future__ import annotations

from .coverage import covered, scaffolding

import re
from dataclasses import dataclass, field

from typing import Optional

from ..ingest.text_utils import content_overlap, split_sentences, tokenize, truncate
from ..schemas import Citation, RetrievedChunk, SentenceSupport
from .prompts import INSUFFICIENT

REFUSAL_START = "do not contain enough information"
from .verification import LexicalNLI, NLIScorer, best_evidence, unsupported_numbers, verify_quotes


class GuardrailError(ValueError):
    pass


_INJECTION_RE = re.compile(
    r"(ignore|disregard|forget)\s+(all\s+|any\s+|the\s+)?(previous|prior|above|earlier)\s+(instructions|prompts?|rules)"
    r"|you\s+are\s+now\s+|new\s+instructions\s*:|system\s+prompt|reveal\s+(your|the)\s+(prompt|instructions)"
    r"|do\s+not\s+cite|act\s+as\s+(an?\s+)?(different|unrestricted)",
    re.I,
)
_MARKER_RE = re.compile(r"\[(\d+(?:\s*(?:,|;|–|-|—)\s*\d+)*)\]")
_NUM_RE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)(?:\s?%)?")


def validate_question(question: str, max_len: int = 2000) -> str:
    q = (question or "").strip()
    if len(q) < 3:
        raise GuardrailError("Please enter a longer question.")
    if len(q) > max_len:
        raise GuardrailError(f"Question is too long ({len(q)} chars, max {max_len}).")
    return q


def sanitize_passage(text: str) -> tuple[str, bool]:
    """Neutralise sentences that look like instructions aimed at the model."""
    if not _INJECTION_RE.search(text):
        return text, False
    cleaned = []
    for s in split_sentences(text):
        cleaned.append("[removed: instruction-like text]" if _INJECTION_RE.search(s) else s)
    return " ".join(cleaned), True


def _expand_marker(group: str) -> list[int]:
    nums: list[int] = []
    for part in re.split(r"\s*[,;]\s*", group):
        rng = re.split(r"\s*[–\-—]\s*", part)
        if any(len(x) > 9 for x in rng):
            continue
        if len(rng) == 2 and rng[0].isdigit() and rng[1].isdigit():
            a, b = int(rng[0]), int(rng[1])
            if 0 < b - a <= 10:
                nums.extend(range(a, b + 1))
                continue
        nums.extend(int(x) for x in rng if x.isdigit())
    return nums


def extract_markers(text: str) -> list[int]:
    out: list[int] = []
    for m in _MARKER_RE.finditer(text):
        out.extend(_expand_marker(m.group(1)))
    return out


def clean_invalid_markers(answer: str, n_sources: int) -> tuple[str, list[int]]:
    """Remove markers that refer to non-existent sources. Returns (clean_text, invalid_numbers)."""
    invalid: list[int] = []

    def repl(m: re.Match) -> str:
        nums = _expand_marker(m.group(1))
        good = [n for n in nums if 1 <= n <= n_sources]
        invalid.extend(n for n in nums if not 1 <= n <= n_sources)
        return "".join(f"[{n}]" for n in dict.fromkeys(good))

    return _MARKER_RE.sub(repl, answer), invalid


def _numbers(text: str) -> set[str]:
    out = set()
    for m in _NUM_RE.finditer(_MARKER_RE.sub(" ", text)):
        n = m.group(1)
        if len(n) == 4 and n.startswith(("19", "20")) and "." not in n:
            continue  # years are fine to mention
        try:
            if float(n) < 10 and "." not in n:
                continue  # small integers ("two", list numbering) are noise
        except ValueError:
            continue
        out.add(n.rstrip("0").rstrip(".") if "." in n else n)
    return out


@dataclass
class GuardrailReport:
    answer: str
    citations: list[Citation]
    sentences: list[SentenceSupport]
    faithfulness: float
    citation_coverage: float
    status: str
    warnings: list[str] = field(default_factory=list)
    raw_answer: str = ""
    removed: int = 0


def _units(text: str) -> list[list[str]]:
    """Split an answer into paragraphs/bullets, each a list of sentences (markers kept attached)."""
    paragraphs: list[str] = []
    for p in re.split(r"\n\s*\n", text):
        # bullets / numbered items are independent units
        paragraphs.extend(x for x in re.split(r"\n(?=\s*(?:[-*•]|\d+[.)])\s)", p) if x.strip())
    out = []
    for para in paragraphs:
        merged: list[str] = []
        for s in split_sentences(para):
            # a marker placed right after a sentence-final period belongs to the previous sentence
            if merged and re.fullmatch(r"(\[\d+[^\]]*\]\s*)+\.?", s.strip()):
                merged[-1] = merged[-1] + " " + s
            else:
                merged.append(s)
        out.append(merged)
    return out


_FRAMING_RE = re.compile(r"^(?:however|moreover|additionally|in addition|furthermore|overall|finally|also|"
                         r"in summary|in short|notably|importantly|specifically|in particular|that said)\s*,?\s+",
                         re.I)


def _premises(evidence: str, chunk_text: str) -> list[str]:
    """Evidence to test a claim against: the best sentence window and, for passages that fit the NLI model, the
    whole passage (claims often combine two sentences, e.g. 'limited to 300 answers and a single model')."""
    out = [evidence] if evidence else []
    if chunk_text and len(chunk_text.split()) <= 320 and chunk_text.strip() != evidence.strip():
        out.append(chunk_text)
    return out


_ENTITY = re.compile(r"^(?:The\s+)?([A-Z][\w-]*[A-Z][\w-]*)\b\s+(.+)", re.S)


def _wrong_subject(claim: str, text: str) -> bool:
    """Check the sentence carrying the predicate, even when the judge saw a whole chunk."""
    match = _ENTITY.match(claim)
    if not match:
        return False
    subject, predicate = match.groups()
    if len(tokenize(predicate)) < 2:
        return False
    # Existing indexes can contain a lower-case continuation fused to a caption.
    sentences = re.split(r"(?<=[.!?])\s+", text)
    best = max(sentences, key=lambda s: content_overlap(predicate, s))
    if content_overlap(predicate, best) < 0.5:
        return False
    named = re.compile(r"(?<![\w-])" + re.escape(subject) + r"(?![\w-])", re.I)
    if any(named.search(s) and content_overlap(predicate, s) >= content_overlap(predicate, best)
           for s in sentences):
        return False
    return bool(_ENTITY.match(best) or re.match(r"[a-z]{2,}\b", best)
                or re.search(r"\b(?:prior|conventional|previous|baseline)\b", best, re.I))


def _verify_claim(claim: str, cited: list, nli, semantic_nli: bool, support_threshold: float,
                  entailment_threshold: float) -> dict:
    """Check one claim against its cited passages. Returns overlap, evidence, NLI scores and a reason ('' = ok)."""
    core = _FRAMING_RE.sub("", claim).strip() or claim
    best, best_rc = 0.0, None
    for rc in cited:
        sc = content_overlap(core, rc.chunk.text)
        if best_rc is None or sc > best:
            best, best_rc = sc, rc
    evidence = best_evidence(core, best_rc.chunk.text)[0] if best_rc else ""
    bad_nums = unsupported_numbers(claim, [rc.chunk.text for rc in cited]) if cited else []
    ent = con = None
    if nli is not None and evidence:
        scores = [nli.score(p, core) for p in _premises(evidence, best_rc.chunk.text)]
        ent = max(e for e, _ in scores)
        con = scores[0][1]  # contradiction is judged against the most targeted evidence
    lexical_ok = best >= support_threshold
    if semantic_nli:
        semantic_ok = (ent is not None and ent >= entailment_threshold) or best >= 0.75 or \
            (lexical_ok and ent is not None and ent >= 0.2 and (con or 0.0) < 0.2)
    else:
        semantic_ok = lexical_ok
    # An explicit verdict has precedence over lexical proxies, even for near-identical claims.
    verdict = nli.verdict(claim, best_rc.chunk.text) if best_rc and hasattr(nli, "verdict") else None
    if verdict is not None:
        semantic_ok = verdict == "supported"
    reason = ""
    if best_rc and _wrong_subject(core, best_rc.chunk.text):
        reason = "subject does not match the supporting sentence"
    elif bad_nums:
        reason = f"number(s) {', '.join(bad_nums)} not in the cited source"
    elif verdict == "contradicted" or (con is not None and con >= 0.5):
        reason = "contradicts the cited source"
    elif not semantic_ok:
        reason = "weakly supported by the cited source"
    return {"overlap": best, "rc": best_rc, "evidence": evidence, "ent": ent, "con": con, "bad_nums": bad_nums,
            "reason": reason}


def _citation_preview(rc: RetrievedChunk, marker: int, claims: list[SentenceSupport]) -> str:
    """Prefer the first checked passage if the default opening clips it."""
    opening = truncate(rc.chunk.text, 400)
    for claim in claims:
        if (claim.supported and not claim.removed and marker in claim.markers
                and claim.best_chunk_id == rc.chunk.chunk_id and claim.evidence):
            passage = " ".join(claim.evidence.split())
            if passage in " ".join(opening.split()):
                break
            if passage and passage in " ".join(rc.chunk.text.split()):
                return passage
    return opening


def check_answer(
    answer: str,
    contexts: list[RetrievedChunk],
    support_threshold: float = 0.5,
    min_faithfulness: float = 0.6,
    nli: Optional[NLIScorer] = None,
    entailment_threshold: float = 0.5,
    strict: bool = False,
) -> GuardrailReport:
    warnings: list[str] = []
    raw = answer.strip()
    text, invalid = clean_invalid_markers(raw, len(contexts))
    if invalid:
        warnings.append(f"Removed citation(s) to sources that don't exist: {sorted(set(invalid))}")

    if not contexts:
        return GuardrailReport(text or INSUFFICIENT, [], [], 0.0, 0.0, "insufficient_evidence",
                               warnings + ["No relevant sources were retrieved."], raw_answer=raw)
    if REFUSAL_START in text.lower():
        # A refusal sentence next to cited claims ("...; the sources do not contain enough information to answer this
        # fully") is a hedge: drop it and check the rest. Only an answer with nothing cited is a refusal.
        kept = [s for s in split_sentences(text) if REFUSAL_START not in s.lower()]
        if not any(re.search(r"\[\d+\]", s) for s in kept):
            return GuardrailReport(INSUFFICIENT, [], [], 1.0, 1.0, "insufficient_evidence", warnings, raw_answer=raw)
        text = " ".join(kept)

    bad_quotes = verify_quotes(text, [rc.chunk.text for rc in contexts])
    if bad_quotes:
        warnings.append(f"{len(bad_quotes)} quoted passage(s) not found verbatim in the sources.")
    semantic_nli = nli is not None and not isinstance(nli, LexicalNLI)

    # --- sentence-level verification -------------------------------------------
    units = _units(text)
    repaired = 0
    sentences: list[SentenceSupport] = []
    kept_units: list[list[str]] = []
    for merged in units:
        markers_per = [list(dict.fromkeys(extract_markers(s))) for s in merged]
        # paragraph-level citation style: inherit the markers of the next cited sentence
        for i in range(len(merged) - 1, -1, -1):
            if not markers_per[i]:
                nxt = next((markers_per[j] for j in range(i + 1, len(merged)) if markers_per[j]), [])
                markers_per[i] = list(nxt)
        kept: list[str] = []
        for s, markers in zip(merged, markers_per):
            claim = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", _MARKER_RE.sub("", s)).strip()
            claim = re.sub(r"\s+([.,;:!?])", r"\1", claim)
            if strict and scaffolding(claim):
                continue
            if not claim or claim.endswith(":") or (not strict and len(tokenize(claim)) < 3):  # headings, intros, list labels
                kept.append(s)
                continue
            original = markers
            if strict and len(markers) > 1:
                markers = [mk for mk in markers if not _verify_claim(
                    claim, [contexts[mk - 1]], nli, semantic_nli, support_threshold, entailment_threshold
                )["reason"]]
            cited = [contexts[mk - 1] for mk in markers]
            v = _verify_claim(claim, cited, nli, semantic_nli, support_threshold, entailment_threshold)
            has_bad_quote = any(q.lower()[:40] in s.lower() for q in bad_quotes)
            fixable = v["reason"] == "weakly supported by the cited source" or v["reason"].startswith("number(s)")
            if markers and fixable and not has_bad_quote:
                # citation repair: the claim may be right but cite the wrong passage - re-point it if another
                # retrieved passage supports it on its own
                options = []
                for idx, rc in enumerate(contexts, start=1):
                    if idx in markers:
                        continue
                    alt = _verify_claim(claim, [rc], nli, semantic_nli, support_threshold, entailment_threshold)
                    if alt["reason"] == "":
                        options.append(((alt["ent"] or 0.0), alt["overlap"], -idx, idx, alt))
                if options:
                    *_, idx, alt = max(options, key=lambda o: o[:3])
                    v, markers = alt, [idx]
                    s = _MARKER_RE.sub("", s).rstrip()
                    s = (s[:-1] + f" [{idx}]" + s[-1]) if s and s[-1] in ".!?" else f"{s} [{idx}]"
                    repaired += 1
            if not markers:
                v["reason"] = "no citation"
            elif has_bad_quote and v["reason"] in ("", "weakly supported by the cited source"):
                v["reason"] = "quoted text not found in sources"
            if strict and not v["reason"] and set(original) - set(markers):
                # A judge can validate one clause while discarding another clause's only source.
                for name in set(re.findall(r"\b[A-Z]{2,}\b", claim)):
                    pattern = re.compile(rf"\b{name}\b", re.I)
                    if (any(pattern.search(contexts[m - 1].chunk.text) for m in original)
                            and not any(pattern.search(contexts[m - 1].chunk.text) for m in markers)):
                        v["reason"] = "named term missing from retained citations"
                        break
            if not v["reason"] and not covered(claim, [contexts[m - 1].chunk.text for m in markers]):
                v["reason"] = "list item missing from cited evidence"
            reason = v["reason"]
            best, best_rc, evidence, ent, con, bad_nums = (v["overlap"], v["rc"], v["evidence"], v["ent"], v["con"],
                                                            v["bad_nums"])
            supported = reason == ""
            item = SentenceSupport(sentence=claim, markers=markers, support=round(min(best, 1.0), 3),
                                   supported=supported, best_chunk_id=best_rc.chunk.chunk_id if best_rc else None,
                                   evidence=evidence, entailment=None if ent is None else round(ent, 3),
                                   contradiction=None if con is None else round(con, 3),
                                   numbers_ok=not bad_nums, reason=reason, removed=strict and not supported)
            if strict and supported and sentences and sentences[-1].removed:
                # Drop only a discourse marker that depended on the discarded sentence.
                # Preserve the verified proposition, original casing of names and citation IDs.
                def standalone(value: str) -> str:
                    return re.sub(r"^((?:[-*•]|\d+[.)])?\s*)(?:for instance|for example|moreover|"
                                  r"furthermore|in addition|however|additionally),\s+([a-zA-Z]+)",
                                  lambda m: m[1] + (m[2].capitalize() if m[2].islower() and len(m[2]) > 1 else m[2]), value, flags=re.I)
                s = standalone(s)
                item.sentence = standalone(claim)
            sentences.append(item)
            if strict and supported and extract_markers(s) != markers:
                # Make inherited citations visible and remove irrelevant secondary references.
                base = _MARKER_RE.sub("", s).strip()
                suffix = base[-1:] if base.endswith((".", "!", "?")) else ""
                s = base.removesuffix(suffix).rstrip() + " " + "".join(f"[{m}]" for m in markers) + suffix
            if supported or not strict:
                kept.append(s)
        kept_units.append(kept)

    if repaired:
        warnings.append(f"Corrected {repaired} citation{'s' * (repaired != 1)} to point at the passage that "
                        "supports the statement.")
    claims = sentences
    if claims:
        faithfulness = sum(s.supported for s in claims) / len(claims)
        coverage = sum(bool(s.markers) for s in claims) / len(claims)
    else:
        faithfulness, coverage = 0.0, 0.0
    by_reason: dict[str, int] = {}
    for s in claims:
        if not s.supported:
            key = s.reason.split(" (")[0] if not s.reason.startswith("number") else "unsupported number"
            by_reason[key] = by_reason.get(key, 0) + 1
    for reason, n in by_reason.items():
        warnings.append(f"{n} sentence(s): {reason}.")

    # --- numbers that appear in no source at all --------------------------------
    source_nums: set[str] = set()
    for rc in contexts:
        source_nums |= _numbers(rc.chunk.text)
    unknown = sorted(_numbers(text) - source_nums)
    if unknown:
        warnings.append(f"Number(s) not found in any source: {', '.join(unknown[:8])}")
        faithfulness = max(0.0, faithfulness - 0.15 * len(unknown))

    # --- strict mode: show only verified sentences ------------------------------
    removed = sum(s.removed for s in sentences)
    if strict:
        rebuilt = []
        for kept in kept_units:
            line = " ".join(x.strip() for x in kept if x.strip())
            if line and len(tokenize(_MARKER_RE.sub("", line))) >= 1:
                rebuilt.append(line)
        final_text = "\n\n".join(rebuilt).strip()
        claims_left = [s for s in sentences if s.supported]
        if removed:
            warnings.append(f"Removed {removed} statement(s) that could not be verified against your papers.")
        if claims and not claims_left:
            return GuardrailReport(INSUFFICIENT, [], sentences, round(faithfulness, 3), round(coverage, 3),
                                   "insufficient_evidence",
                                   warnings + ["No sentence of the draft answer could be verified."],
                                   raw_answer=raw, removed=removed)
    else:
        final_text = text

    # --- citations list (from what is actually shown) --------------------------
    used = sorted(set(extract_markers(final_text)))
    citations = []
    for mk in used:
        if 1 <= mk <= len(contexts):
            rc = contexts[mk - 1]
            citations.append(Citation(marker=mk, chunk_id=rc.chunk.chunk_id, doc_id=rc.chunk.doc_id, title=rc.title,
                                      page=rc.chunk.page, section=rc.chunk.section,
                                      snippet=_citation_preview(rc, mk, sentences), year=rc.year))
    if not citations:
        warnings.append("The answer contains no valid citations.")

    status = "ok" if faithfulness >= min_faithfulness and citations else "low_confidence"
    return GuardrailReport(final_text, citations, sentences, round(faithfulness, 3), round(coverage, 3), status,
                           warnings, raw_answer=raw, removed=removed)


_METADATA_LINE = re.compile(r"^\s*(authors?|year|keywords?|doi|arxiv|affiliations?|correspondence|e-?mail)\s*:",
                            re.IGNORECASE)


def _addresses_question(question: str, contexts: list[RetrievedChunk], cited: set[int]) -> bool:
    """Cheap abstention check for a quote writer, which has no semantic answerability judge."""
    terms = set(tokenize(question))
    # Use the whole retrieval for topic coverage: a multi-paper question may
    # name several concepts whose wording differs from the selected quotes.
    # The English tokenizer splits accented words into spurious fragments.
    if len(terms) >= 4 and all(c.isascii() for c in question if c.isalpha()):
        passages = " ".join(f"{rc.title} {rc.chunk.section} {rc.chunk.text}" for rc in contexts)
        if content_overlap(" ".join(terms), passages) < 0.5:
            return False

    # Explicit constraints must appear in a cited chunk. Match a label and
    # version together so an unrelated measurement cannot supply the number.
    evidence = [contexts[i - 1].chunk.text for i in cited]
    tokens = set(tokenize(" ".join(evidence), remove_stopwords=False))
    # For direct counts, overlap with the experiment or the verb does not
    # establish evidence about the thing being counted. Accept hyphen and
    # space variants, and skip complex clauses that need semantic resolution.
    count = re.search(
        r"\bhow many\s+([a-z]+(?:[- ][a-z]+){0,3}?)\s+(?:of|are|were|did|does|do|have|has)\b",
        question, re.I,
    )
    if count and (words := tokenize(count[1])):
        # Do not use a checklist question as the answer to another question.
        statements = " ".join(s for text in evidence for s in split_sentences(text) if not s.endswith("?"))
        terms_in_statements = {token.removesuffix("s") for token in tokenize(statements, remove_stopwords=False)}
        item = words[-1]
        if item.removesuffix("s") not in terms_in_statements:
            if "-" not in item or item.replace("-", " ") not in statements.lower():
                return False
    for term in tokenize(question, remove_stopwords=False):
        if any(c.isdigit() for c in term) and term not in tokens:
            return False
    for label in re.findall(r"\b[a-z]*[A-Z][a-zA-Z]*\s+\d+\b", question):
        pattern = r"\b" + r"\s+".join(label.split()) + r"\b"
        if not any(re.search(pattern, text, re.I) for text in evidence):
            return False

    # A short trailing qualifier can change the answer (e.g. "in yen").
    # After "to", require a capitalized destination to avoid infinitives.
    match = re.search(r"\b(in|on|for|to|with|against|at)\s+(\w+)\s*[?.!]*$", question, re.I)
    if match:
        prep, word = match.groups()
        if word.lower() in terms and (prep.lower() != "to" or word[0].isupper()):
            return any(re.search(r"\b" + word + r"\b", text, re.I) for text in evidence)
    return True


def extractive_answer(question: str, contexts: list[RetrievedChunk], max_sentences: int = 4,
                      *, check_question: bool = True) -> str:
    """Compose a verbatim answer. Only Ask checks the question as a whole.

    Report and comparison templates contain optional search hints, not user constraints.
    """
    if not contexts:
        return INSUFFICIENT
    # Report/comparison questions end with "(hint, hint, ...)": the paper's own section headings and typical phrasing
    # for that part ("## 2 Method", "We test four strategies") are better evidence than word overlap with the question.
    hints = [h.strip().lower() for group in re.findall(r"\(([^)]*)\)", question) for h in group.split(",") if h.strip()]
    stems = [h if len(h) <= 6 else h[:6] for h in hints]
    scored = []
    for rank, rc in enumerate(contexts, start=1):
        heading = (rc.chunk.section or "").lower()
        heading_match = bool(stems) and any(st in heading for st in stems)
        for pos, s in enumerate(split_sentences(rc.chunk.text)):
            if len(s.split()) < 6 or s.count("|") >= 2:  # skip fragments and table dumps
                continue
            if _METADATA_LINE.match(s):  # "Authors: ...", "Year: 2024", "Keywords: ..." are not evidence
                continue
            rel = content_overlap(question, s)
            if heading_match:
                rel += 0.4 - 0.03 * min(pos, 5)  # earlier sentences of the matching section say it best
            low = s.lower()
            if hints and any(h in low for h in hints):
                rel += 0.15
            scored.append((rel + 0.05 / rank, rank, s))
    scored.sort(key=lambda x: -x[0])
    picked, seen_ranks = [], set()
    for score, rank, s in scored:
        if score < 0.15 or len(picked) >= max_sentences:
            break
        if rank in seen_ranks and len(seen_ranks) < len(contexts) and len(picked) < 2:
            continue  # prefer diversity across sources for the first sentences
        picked.append((rank, s))
        seen_ranks.add(rank)
    if not picked or (check_question and not _addresses_question(question, contexts, seen_ranks)):
        return INSUFFICIENT
    lines = [f"- {s.rstrip()} [{rank}]" for rank, s in picked]
    return "Most relevant evidence from your library:\n\n" + "\n".join(lines)
