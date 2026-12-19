"""Resolve references only against visible titles, without a second model call."""
import re


def mentioned(text: str, titles: dict[str, str]) -> list[str]:
    positions = {}
    for pid, title in titles.items():
        stem = title.split(":")[0].strip()
        aliases = {stem.casefold()}
        # Acronyms for named methods, e.g. Dense Passage Retrieval or Retrieval-Augmented Generation.
        words = re.split(r"[\s-]+", re.split(r"\s+(?:for|with|on|in|using)\s+", stem, flags=re.I)[0])
        if 3 <= len(words) <= 6 and all(w and w[0].isupper() for w in words):
            aliases.add("".join(w[0] for w in words).casefold())
        for alias in aliases:
            if len(alias) < 3:
                continue
            match = re.search(r"(?<![\w-])" + re.escape(alias) + r"(?![\w-])", text.casefold())
            if match:
                positions.setdefault(match.start(), set()).add(pid)
    return [next(iter(ids)) for _, ids in sorted(positions.items()) if len(ids) == 1]


def preferred(question, history, titles):
    if not history or mentioned(question, titles):
        return []
    ordinal = re.search(r"\b(first|second|third|fourth|fifth|sixth) (?:paper|study|one)\b", question.lower())
    if not ordinal and not re.search(r"\b(it|its|they|their|them|that|those|this|these|also)\b", question.lower()):
        return []
    for q, a in reversed(history):
        refs = mentioned(q, titles) or mentioned(a, titles)
        if not refs:
            continue
        if ordinal:
            index = "first second third fourth fifth sixth".split().index(ordinal[1])
            return refs[index:index+1]
        return refs if len(refs) == 1 else []
    return []
