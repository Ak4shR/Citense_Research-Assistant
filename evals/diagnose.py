"""Attribute errors against evidence visible to the writer, independent of chunk start page."""
import json
from pathlib import Path
from collections import Counter

from .metrics import contains, dataset
from .download import ROOT
from citense.rag.prompts import CONTEXT_CHARS


def diagnose(row, targets):
    result = row["result"]
    if result.get("correct", result.get("correct_refusal")):
        return None
    answer = row["answer"]
    if answer.get("route", "paper") != "paper":
        return {"cause": "routing"}
    if not targets:
        return {"cause": "false_answer"}
    chunks = [row["evidence"][rc["chunk_id"]] for rc in answer["contexts"]]
    ranks = {}
    for target in targets:
        ranks[target["id"]] = next((i for i, c in enumerate(chunks, 1)
            if c["paper"] == target["paper"] and contains(c["text"][:CONTEXT_CHARS], target["snippet"])), None)
    missing = [k for k in ranks if k not in result["hits"]]
    return dict(cause="retrieval" if any(ranks[k] is None for k in missing) else "generation_or_grading",
                visible_ranks=ranks, missing=missing)


def analyze(folder: Path):
    cases, _ = dataset()
    errors = {}
    complete = 0
    for key, (_, _, targets) in cases.items():
        path = folder / (key + ".json")
        if path.exists():
            complete += 1
            error = diagnose(json.loads(path.read_text()), targets)
            if error:
                errors[key] = error
    return dict(scored=complete, counts=dict(Counter(e["cause"] for e in errors.values())), errors=errors)


if __name__ == "__main__":
    import sys
    print(json.dumps(analyze(ROOT / "results" / sys.argv[1]), indent=2))
