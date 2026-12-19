"""Score the extractive baseline independently of Citense's self-reported verification."""
import csv
import json
import re
import unicodedata
from itertools import combinations
from statistics import mean

from .download import ROOT


CONCEPTS = json.loads((ROOT / "concepts.json").read_text())


def norm(s):
    return re.sub(r"[^\w]+", " ", unicodedata.normalize("NFKC", s).casefold()).strip()


def contains(source, phrase):
    return " " + norm(phrase) + " " in " " + norm(source) + " "


def dataset():
    with (ROOT / "gold.psv").open() as f:
        gold = {r["id"]: r for r in csv.DictReader(f, delimiter="|")}
    extra = json.loads((ROOT / "extra.json").read_text())
    cases = {k: (r["kind"], r["question"], [r]) for k, r in gold.items()}
    for k, (a, b, question) in extra["multi"].items():
        cases[k] = ("multi", question, [gold[a], gold[b]])
    for paper, questions in extra["unanswerable"].items():
        for i, q in enumerate(questions):
            cases[f"U-{paper}-{i}"] = ("unanswerable", q, [])
    return cases, extra


def matches(row, chunk):
    return (row["paper"] == chunk["paper"] and int(row["page"]) == chunk["page"]
            and contains(chunk["text"], row["snippet"]))


def claims(answer):
    # Quote-mode output has one sourced excerpt per bullet. Ignore only its fixed preamble.
    for line in answer.splitlines():
        if not line.strip() or line.strip() == "Most relevant evidence from your library:":
            continue
        text = re.sub(r"^\s*[-*•]\s*", "", line).strip()
        end = re.search(r"((?:\[\d+\]\s*)+)[.]?$", text)
        markers = [int(n) for n in re.findall(r"\d+", end[1])] if end else []
        yield text[:end.start()].strip() if end else text, markers


def score(answer, targets, contexts, chunks):
    if answer["status"] == "error":
        raise RuntimeError("Ask failed; refusing to publish a partial baseline")
    refused = answer["status"] == "insufficient_evidence"
    ranks = [next((i for i, c in enumerate(contexts, 1) if matches(t, c)), None) for t in targets]
    cited = {c["marker"]: chunks[c["chunk_id"]] for c in answer["citations"]}
    pairs, supported = [], []
    hits = set()
    if not refused:
        for text, markers in claims(answer["answer"]):
            checks = []
            for m in markers:
                ok = m in cited and bool(norm(text)) and contains(cited[m]["text"], text)
                checks.append(ok)
                if ok:
                    for t in targets:
                        if cited[m]["paper"] == t["paper"] and all(
                            any(contains(text, a) for a in options.split("|"))
                            for options in CONCEPTS[t["id"]]
                        ):
                            hits.add(t["id"])
            pairs.extend(checks)
            supported.append(any(checks))
    result = {"ranks": ranks, "status": answer["status"], "hits": sorted(hits),
              "citations": [sum(pairs), len(pairs)], "claims": [sum(supported), len(supported)]}
    if targets:
        valid = [r for r in ranks if r]
        result.update(recall5=sum(r <= 5 for r in valid) / len(ranks),
                      recall6=len(valid) / len(ranks), mrr=1 / min(valid) if valid else 0,
                      correct=int(len(hits) == len(targets)), refusal=int(refused))
    else:
        result["correct_refusal"] = int(refused)
    return result


def consistency(group):
    return {label: mean(int(fn(a) and fn(b)) for a, b in combinations(group, 2))
            for label, fn in [("retrieval_consistency", lambda r: r["recall5"] == 1),
                              ("answer_consistency", lambda r: r["correct"])]}


def relevant(title, page, heading, pages):
    """Gold pages plus section exclusions for mixed pages, independent of retrieval ranking."""
    if page not in pages:
        return False
    section = norm(heading)
    if section.startswith(("related work", "acknowledg", "references", "bibliography")):
        return False
    if title == "Limitations & future work":
        return section.startswith(("discussion", "conclusion", "analysis", "run time efficiency",
                                   "why self attention", "methodology", "end to end top k", "ethical"))
    if title == "Method & architecture":
        return not section.startswith(("tasks and datasets", "experimental", "question answering datasets"))
    if title == "Key results":
        return not section.startswith(("experimental settings", "introduction", "background"))
    if title == "Data & experimental setup":
        return not section.startswith(("decoding", "self rag inference", "why self attention"))
    return not section.startswith(("model architecture", "methods", "training"))
