"""Conservative coverage checks for coordinated items in factual claims."""
import re
import unicodedata

from ..ingest.text_utils import split_sentences

_SEPARATOR = re.compile(r"\s*(?:[,;、，](?:\s+(?:and|or))?|\s+(?:and|or|&)\s+)\s*", re.I)
_INTRO = re.compile(
    r"\b(?:on|using|uses?|include[sd]?|including|contain[s]?|comprise[sd]?|such as|"
    r"consists? of|across|with|among|namely|are|were|datasets?|corpora|benchmarks?)\s+|:\s*", re.I)
_TRAIN = re.compile(r"\btrain(?:s|ed|ing)?\b", re.I)
_EVAL = re.compile(r"\b(?:evaluat(?:e[sd]?|ing|ion)|test(?:s|ed|ing)?)\b", re.I)
_NAME = re.compile(r"(?<!\w)(?:[A-Z][\w.-]*)(?:\s+[A-Z][\w.-]*)*$")
_LIST_START = re.compile(
    r"^(?:here(?:'s| is| are)|below (?:is|are))\s+(?:(?:a|the)\s+)?"
    r"(?:(?:short|brief|following|concise|quick)\s+)?(?:list|overview|summary)\b[^.!?]{0,100}[:.]?$", re.I)


def scaffolding(text):
    return bool(_LIST_START.fullmatch(text.strip(" *")))


def _words(text):
    return " " + " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold())) + " "


def covered(claim, passages):
    """Only veto a claim. Never use a name match to establish entailment."""
    parts = _SEPARATOR.split(claim.strip(" .!?"))
    if len(parts) < 2:
        return True
    head = _INTRO.split(parts[0])
    if len(head) > 1:
        parts[0] = head[-1]
    else:
        name = _NAME.search(parts[0])
        # An opening discourse marker followed by clauses is not an enumeration.
        if not name or (name.start() == 0 and any(len(p.split()) > 4 for p in parts[1:])):
            return True
        parts[0] = name[0]
    # Avoid interpreting a second independent clause as one long entity.
    if len(parts) == 2 and any(len(item.split()) > 6 for item in parts):
        return True
    items = []
    for part in parts:
        item = re.sub(r"^(?:the|a|an)\s+", "", part.strip(), flags=re.I)
        item = re.split(r"\s+(?:which|while|whereas|with|for|in|during|respectively)\b", item)[0]
        if item and len(item.split()) <= 6:
            items.append(_words(item))
    if len(items) < 2:
        return True
    # An evaluation mention cannot supply a missing training dataset.
    if _TRAIN.search(claim) and not _EVAL.search(claim):
        passages = [s for p in passages for s in split_sentences(p) if _TRAIN.search(s)]
    sources = [_words(p) for p in passages]
    return all(any(item in p for p in sources) for item in items)
