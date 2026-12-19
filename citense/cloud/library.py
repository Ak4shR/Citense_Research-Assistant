"""Versioned, read-only evidence for the public demo. Never substitute a private document."""
import gzip
import json
import re
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def bundle():
    from .service import RESULTS_VERSION
    with gzip.open(Path(__file__).with_name(f"library-{RESULTS_VERSION}.json.gz")) as f:
        return json.load(f)


def prepared(rows, kind):
    if not rows or kind == "custom" or any(not r.get("is_public") or r.get("owner") for r in rows.values()):
        return None
    refs = {re.sub(r"v\d+$", "", r.get("arxiv_id") or ""): pid for pid, r in rows.items()}
    if "" in refs or len(refs) != len(rows):
        return None
    data = bundle()
    if not refs.keys() <= data["ids"].keys():
        return None
    if kind == "report":
        value = data["reports"][next(iter(refs))]
    elif kind == "compare":
        value = data["comparisons"]["+".join(sorted(refs))]
    elif refs.keys() != data["ids"].keys():
        return None
    elif kind == "overview":
        value = dict(reports=list(data["reports"].values()), notes=data["notes"])
    else:
        value = dict(review=data["notes"], id=None)
    serialized = json.dumps(value)
    for ref, pid in refs.items():
        serialized = serialized.replace(data["ids"][ref], str(pid))
    return json.loads(serialized)
