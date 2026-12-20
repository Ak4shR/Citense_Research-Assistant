"""Cluster bootstrap by question, paraphrase family, conversation, or paper."""
import platform
from collections import Counter
from importlib.metadata import version
from statistics import mean

import numpy as np


def estimate(pairs, rng):
    values = np.asarray(list(pairs), dtype=float)
    numerator, denominator = values.sum(axis=0)
    if denominator == 0:
        raise ValueError("Metric with no observations")
    draws = values[rng.integers(len(values), size=(3000, len(values)))].sum(axis=1)
    valid = draws[:, 1] > 0
    low, high = np.quantile(draws[valid, 0] / draws[valid, 1], [0.025, 0.975])
    # Percentile bootstrap collapses to [0,0] on a small all-failure sample.
    if np.all(values[:, 1] == 1) and np.isin(values[:, 0], (0, 1)).all():
        z = 1.96
        rate = numerator / denominator
        center = (numerator + z*z/2) / (denominator + z*z)
        radius = z * np.sqrt(numerator * (1-rate) + z*z/4) / (denominator + z*z)
        low, high = max(0, center-radius), min(1, center+radius)
    return dict(value=float(numerator / denominator), low=float(low), high=float(high),
                n=int(denominator), clusters=len(values))


def summarize(data):
    core = list(data["core"].values())
    answered = [x for x in core if x["ranks"]]
    unknown = [x for x in core if not x["ranks"]]
    rng = np.random.default_rng(174)
    metrics = {}

    def add(name, rows, field):
        metrics[name] = estimate(((r[field], 1) for r in rows), rng)

    for key, name in [("recall5", "Recall@5"), ("recall6", "Recall@6"), ("mrr", "MRR@6"),
                      ("correct", "Answer correctness"), ("refusal", "Over-refusal")]:
        add(name, answered, key)
    add("Correct refusal", unknown, "correct_refusal")
    for key, name in [("citations", "Citation precision"), ("claims", "Faithfulness")]:
        metrics[name] = estimate((r[key] for r in core), rng)
    for field in ("retrieval", "answer"):
        add(field.title() + " consistency", data["groups"].values(), field + "_consistency")
    add("Follow-up recall@5", data["turns"].values(), "recall5")
    add("Follow-up correctness", data["turns"].values(), "correct")
    reports = data["reports"]
    papers = sorted({r["paper"] for r in reports})
    metrics["Report citation relevance"] = estimate(
        ((sum(r["hits"] for r in reports if r["paper"] == p),
          sum(len(r["pages"]) for r in reports if r["paper"] == p)) for p in papers), rng)
    routes = data["routes"]
    metrics["Router accuracy"] = estimate(((r["route"] == r["expected"], 1) for r in routes), rng)
    metrics["Paper questions sent away"] = estimate(
        ((r["searches"] == 0, 1) for r in routes if r["expected"] == "paper"), rng)
    matrix = {k: dict(Counter(r["route"] for r in routes if r["expected"] == k))
              for k in sorted({r["expected"] for r in routes})}
    kinds = {k: [r for r in answered if r["kind"] == k] for k in sorted({r["kind"] for r in answered})}
    section_scores = {
        title: [sum(r["hits"] for r in reports if r["section"] == title),
                sum(len(r["pages"]) for r in reports if r["section"] == title)]
        for title in dict.fromkeys(r["section"] for r in reports)
    }
    return dict(metrics=metrics, confusion=matrix, sections=section_scores,
                by_kind={k: dict(n=len(v), recall5=mean(x["recall5"] for x in v),
                                 correct=mean(x["correct"] for x in v)) for k, v in kinds.items()},
                sections_with_citations=sum(bool(r["pages"]) for r in reports),
                latency={k: [round(float(v), 3) for v in np.percentile([r[k] for r in core], [50, 95])]
                         for k in ["ms", "rewrite_ms"]},
                rewrite_calls=sum(r["rewrite_calls"] for r in core),
                model_calls=sum(r["model_calls"] for r in core + routes + list(data["turns"].values())
                                + [v for group in data["variants"].values() for v in group]),
                environment=dict(python=platform.python_version(),
                                 **{p: version(p) for p in ["numpy", "pypdf", "pydantic"]}))


def markdown(result):
    summary = result["summary"]
    lines = ["# Citense offline baseline", "",
             f"Application revision `{result['revision']}`. Hash embeddings, lexical reranking and quote mode.",
             "See [measurement definitions](../README.md) for limitations. Scores are offline proxies.", "",
             "| Metric | Score | 95% interval | n |", "|---|---:|---:|---:|"]
    for name, m in summary["metrics"].items():
        lines.append(f"| {name} | {m['value']:.1%} | {m['low']:.1%} – {m['high']:.1%} | {m['n']} |")
    lines += ["", "## Core answerable questions", "", "| Group | n | Recall@5 | Correct |", "|---|---:|---:|---:|"]
    for kind, row in summary["by_kind"].items():
        lines.append(f"| {kind} | {row['n']} | {row['recall5']:.1%} | {row['correct']:.1%} |")
    lines += ["", "## Report citation relevance", "",
              f"{summary['sections_with_citations']} of 35 sections contained citations.", "",
              "| Section | Relevance matches | Cited |", "|---|---:|---:|"]
    for section, (hits, total) in summary["sections"].items():
        lines.append(f"| {section} | {hits} | {total} |")
    lines += ["", "## Intent confusion", ""]
    matrix = summary["confusion"]
    columns = sorted(set(matrix).union(*(set(row) for row in matrix.values())))
    lines += ["| Expected / observed | " + " | ".join(columns) + " |", "|---|" + "---:|" * len(columns)]
    for k, row in matrix.items():
        lines.append("| " + k + " | " + " | ".join(str(row.get(c, 0)) for c in columns) + " |")
    lines += ["", "## Release checks", "", "| Case | Result |", "|---|---|"]
    for name, ok in result["blockers"].items():
        lines.append(f"| {name} | {'Pass' if ok else 'BLOCKED'} |")
    lines += ["", "## Offline timing", "", "| Core stage | p50 ms | p95 ms |", "|---|---:|---:|"]
    for name, (a, b) in summary["latency"].items():
        lines.append(f"| {name} | {a} | {b} |")
    lines += ["", f"Observed Ask model calls in measured cases were {summary['model_calls']}.",
              f"Core rewrite model calls were {summary['rewrite_calls']}. No hosted models were called.", ""]
    return "\n".join(lines)
