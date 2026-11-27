"""Deterministic insights for a multi-paper comparison: benchmark leaderboards, head-to-head wins, what is shared
or unique, evidence coverage and plain-language takeaways. No model calls - every number comes from values the
extractor found (and checked) in the papers, so the insights are reproducible and testable."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from itertools import combinations
from typing import Any, Iterable, Optional


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text).lower()).strip()


_ACRONYMS = {"f1", "em", "map", "mrr", "ndcg", "bleu", "rouge", "auc", "roc", "mae", "mse", "rmse", "wer", "cer",
             "ppl", "fid", "iou", "hit", "r", "p", "meteor", "cider", "spice", "bertscore"}


def metric_label(metric: str) -> str:
    """'f1' -> 'F1', 'ndcg@10' -> 'NDCG@10', 'rouge-l' -> 'ROUGE-L', 'latency ms' -> 'Latency ms'."""
    m = str(metric).strip()
    head, _, rest = m.partition(" ")
    if re.split(r"[@\-_]", head.lower())[0] in _ACRONYMS:
        return (head.upper() + (" " + rest if rest else "")).strip()
    return m[:1].upper() + m[1:]


@dataclass
class Benchmark:
    """One (dataset, metric) pair reported by two or more papers, with each paper's best reported value."""

    dataset: str
    metric: str
    higher_is_better: bool
    entries: list[dict] = field(default_factory=list)  # best first: {doc_id, paper, method, value, page, evidence}

    @property
    def winner(self) -> Optional[str]:
        return self.entries[0]["doc_id"] if self.entries else None

    @property
    def margin(self) -> float:
        """Gap between the best and the runner-up (always >= 0)."""
        if len(self.entries) < 2:
            return 0.0
        return abs(self.entries[0]["value"] - self.entries[1]["value"])

    @property
    def tied(self) -> bool:
        return len(self.entries) >= 2 and self.margin <= 1e-9

    def gap_to_best(self, value: float) -> float:
        best = self.entries[0]["value"]
        return (best - value) if self.higher_is_better else (value - best)

    @property
    def label(self) -> str:
        return f"{metric_label(self.metric)} on {self.dataset}"


def benchmarks(results: Iterable[dict], min_papers: int = 2) -> list[Benchmark]:
    """Group reported results into shared benchmarks; ordered by how many papers report them."""
    groups: dict[tuple[str, str], dict[str, Any]] = {}
    for r in results:
        try:
            value = float(r["value"])
        except (KeyError, TypeError, ValueError):
            continue
        if value != value:  # NaN
            continue
        key = (_norm(r.get("dataset", "")), _norm(r.get("metric", "")))
        if not all(key):
            continue
        g = groups.setdefault(key, {"dataset": str(r.get("dataset", "")).strip(), "metric": str(r.get("metric", "")),
                                    "hib": bool(r.get("higher_is_better", True)), "best": {}})
        doc = r.get("doc_id") or r.get("paper")
        cur = g["best"].get(doc)
        better = cur is None or (value > cur["value"] if g["hib"] else value < cur["value"])
        if better:
            g["best"][doc] = {"doc_id": doc, "paper": r.get("paper", doc), "method": r.get("method", ""),
                              "value": value, "page": r.get("page"), "evidence": r.get("evidence", "")}
    out = []
    for g in groups.values():
        if len(g["best"]) < min_papers:
            continue
        entries = sorted(g["best"].values(), key=lambda e: -e["value"] if g["hib"] else e["value"])
        out.append(Benchmark(g["dataset"], g["metric"], g["hib"], entries))
    out.sort(key=lambda b: (-len(b.entries), b.metric.lower(), b.dataset.lower()))
    return out


def win_counts(benches: list[Benchmark], doc_ids: Iterable[str]) -> dict[str, int]:
    wins = {d: 0 for d in doc_ids}
    for b in benches:
        if b.winner in wins and not b.tied:
            wins[b.winner] += 1
    return wins


def head_to_head(benches: list[Benchmark], doc_ids: list[str]) -> dict[tuple[str, str], tuple[int, int]]:
    """(a, b) -> (benchmarks where a beats b, benchmarks both report)."""
    out: dict[tuple[str, str], tuple[int, int]] = {}
    for a, b in combinations(doc_ids, 2):
        a_wins = b_wins = shared = 0
        for bench in benches:
            vals = {e["doc_id"]: e["value"] for e in bench.entries}
            if a in vals and b in vals:
                shared += 1
                if vals[a] != vals[b]:
                    a_better = vals[a] > vals[b] if bench.higher_is_better else vals[a] < vals[b]
                    a_wins += a_better
                    b_wins += not a_better
        out[(a, b)] = (a_wins, shared)
        out[(b, a)] = (b_wins, shared)
    return out


def set_overlap(sets: dict[str, list[str]]) -> dict[str, Any]:
    """What every paper shares, what some share, and what is unique to one paper (case/punctuation-insensitive)."""
    display: dict[str, str] = {}
    owners: dict[str, set[str]] = {}
    for doc, items in sets.items():
        for it in items or []:
            k = _norm(it)
            if not k:
                continue
            display.setdefault(k, str(it).strip())
            owners.setdefault(k, set()).add(doc)
    n = len(sets)
    shared_all = sorted((display[k] for k, o in owners.items() if len(o) == n and n > 1), key=str.lower)
    some = {display[k]: sorted(o) for k, o in owners.items() if 1 < len(o) < n}
    unique = {d: sorted((display[k] for k, o in owners.items() if o == {d}), key=str.lower) for d in sets}
    return {"all": shared_all, "some": dict(sorted(some.items(), key=lambda kv: kv[0].lower())), "unique": unique}


def coverage(comp) -> dict[str, dict[str, bool]]:
    """doc_id -> aspect -> whether a verified, cited answer was found."""
    out = {d: {a: False for a in comp.aspects} for d in comp.doc_ids}
    for c in comp.cells:
        if c.doc_id in out and c.aspect in out[c.doc_id]:
            out[c.doc_id][c.aspect] = c.status == "verified"
    return out


def most_similar_pair(comp) -> Optional[tuple[str, str, float]]:
    sim = comp.similarity
    if not sim or len(sim) != len(comp.doc_ids):
        return None
    best = None
    for i, j in combinations(range(len(comp.doc_ids)), 2):
        v = float(sim[i][j])
        if best is None or v > best[2]:
            best = (comp.doc_ids[i], comp.doc_ids[j], v)
    return best


def _fmt(v: float) -> str:
    return f"{v:.4g}"


def takeaways(comp, names: dict[str, str], limit: int = 6) -> list[dict[str, str]]:
    """Short, factual insights for the top of the dashboard: [{icon, text}]."""
    out: list[dict[str, str]] = []
    benches = benchmarks(comp.results)
    if benches:
        wins = win_counts(benches, comp.doc_ids)
        leader = max(wins, key=wins.get)
        if wins[leader]:
            out.append({"icon": "chart", "text": f"**{names[leader]}** has the best reported result on "
                                                 f"{wins[leader]} of {len(benches)} shared benchmark"
                                                 f"{'s' * (len(benches) != 1)}."})
        top = max(benches, key=lambda b: (len(b.entries), b.margin))
        if not top.tied:
            e0, e1 = top.entries[0], top.entries[1]
            out.append({"icon": "target", "text": f"On **{top.label}**, {names.get(e0['doc_id'], e0['paper'])} "
                                                  f"reports {_fmt(e0['value'])} vs {_fmt(e1['value'])} for "
                                                  f"{names.get(e1['doc_id'], e1['paper'])} "
                                                  f"({'higher' if top.higher_is_better else 'lower'} is better)."})
    else:
        reporters = [d for d in comp.doc_ids if any(r.get("doc_id") == d for r in comp.results)]
        if reporters:
            out.append({"icon": "chart", "text": "The papers report results on different benchmarks, so their "
                                                 "numbers can't be compared directly."})
    ds = set_overlap(comp.datasets)
    if ds["all"]:
        out.append({"icon": "database", "text": f"All {len(comp.doc_ids)} papers use **{', '.join(ds['all'][:3])}**."})
    elif any(ds["unique"].values()):
        out.append({"icon": "database", "text": "No dataset is shared by all papers - their evaluations don't "
                                                "fully overlap."})
    years = {d: y for d, y in comp.years.items() if y}
    if len(set(years.values())) > 1:
        newest = max(years, key=years.get)
        oldest = min(years, key=years.get)
        out.append({"icon": "insights", "text": f"They span {years[oldest]}–{years[newest]}; **{names[newest]}** is "
                                                f"the most recent."})
    pair = most_similar_pair(comp)
    if pair and len(comp.doc_ids) > 2 and pair[2] >= 0.3:
        out.append({"icon": "layers", "text": f"**{names[pair[0]]}** and **{names[pair[1]]}** are the most alike in "
                                              f"content (similarity {pair[2]:.2f})."})
    cov = coverage(comp)
    gaps = [(d, [a for a, ok in aspects.items() if not ok]) for d, aspects in cov.items()]
    gaps = [(d, g) for d, g in gaps if g]
    if gaps:
        d, g = max(gaps, key=lambda x: len(x[1]))
        out.append({"icon": "alert", "text": f"**{names[d]}** says little about {', '.join(a.lower() for a in g[:3])}"
                                             f"{' and more' if len(g) > 3 else ''}."})
    return out[:limit]
