"""High-precision literal evidence for broad, single-method limitations questions."""
import re
from time import perf_counter

from ..ingest.text_utils import split_sentences
from ..rag.guardrails import sanitize_passage
from ..rag.pipeline import PreparedQuery
from ..schemas import Chunk, RetrievedChunk
from .supabase import SupabaseError

_QUESTION = re.compile(
    r"(?:(?:what (?:are|is)|list|describe|explain) (?:the )?)?(?:main |key )?"
    r"(?:limitations?|weakness(?:es)?|demerits?|drawbacks?|shortcomings?|downsides?) "
    r"(?:of|in|for) ([^?.!]{3,90})[?.!]?", re.I)
_OWN = re.compile(r"^(?:(?:although|while|however,?) )?our (?:method|approach|model|system|study|work|framework)\b", re.I)
_CAVEAT = re.compile(r"\b(?:cannot|fails? to|struggles? (?:with|to)|is limited to|is unable to|"
                     r"can still .{1,110}?\b(?:not|incorrect|unreliable|inaccurate|false))\b", re.I)


def target(question, titles):
    match = _QUESTION.fullmatch(question)
    if match:
        ids = [pid for pid, title in titles.items()
               if title.split(":")[0].strip().casefold() == match[1].casefold()]
        if len(ids) == 1:
            return ids[0]
    return None


def author_caveats(pages):
    found = []
    for page, text in enumerate(pages, 1):
        if not isinstance(text, str):
            continue
        for sentence in split_sentences(" ".join(text.split())):
            if not (45 <= len(sentence) <= 440 and sentence.endswith(".") and _OWN.match(sentence)):
                continue
            if (not _CAVEAT.search(sentence) or re.search(r"[|<>\[\]]|\b(?:previous|prior|baseline)\b", sentence, re.I)
                    or sanitize_passage(sentence)[1]):
                continue
            found.append((page, sentence))
            if len(found) == 3:
                return found
    return found


def direct_answer(service, question, scope):
    if not _QUESTION.fullmatch(question):
        return None
    start = perf_counter()
    try:
        docs = service.store.documents_for(scope)
        pid = target(question, {k: v.title for k, v in docs.items()})
        if not pid:
            return None
        row = service.sb.select_one("papers", "pages", [("id", "eq", pid)])
    except SupabaseError:
        return None
    if not row or not isinstance(row.get("pages"), list):
        return None
    contexts, claims = [], []
    for i, (page, quote) in enumerate(author_caveats(row["pages"]), 1):
        chunk = Chunk(chunk_id=f"{pid}:page:{page}:{i}", doc_id=pid, index=page - 1, page=page, text=quote)
        contexts.append(RetrievedChunk(chunk=chunk, title=docs[pid].title))
        claims.append(f"{quote[:-1]} [{i}].")
    if not claims:
        return None
    query = PreparedQuery(question, question, contexts, [], {"author_lookup": 1000 * (perf_counter() - start)})
    result = service.pipeline.finalize(query, " ".join(claims), strict=True)
    return result if result.citations and result.status == "ok" else None
