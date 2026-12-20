"""Regression floors for the offline harness. The hosted panel is intentionally manual."""
import json
from pathlib import Path

# Allow a small cross-platform ranking tolerance. Never relax blocker cases.
FLOORS = {"Recall@5": .49, "MRR@6": .33, "Answer correctness": .40, "Citation precision": .88,
          "Faithfulness": .88, "Report citation relevance": .55, "Follow-up recall@5": .24,
          "Router accuracy": .30, "Correct refusal": 1.0}


def check(result):
    metrics = result["summary"]["metrics"]
    failed = [key for key, floor in FLOORS.items() if metrics[key]["value"] < floor]
    # Pair the refusal floor with a ceiling so indiscriminate abstention fails CI.
    if metrics["Over-refusal"]["value"] > 2 / 45:
        failed.append("Over-refusal")
    if metrics["Paper questions sent away"]["value"] > 0:
        failed.append("Paper questions sent away")
    failed.extend(case for case in ("C1", "C2", "C3", "H1", "H2", "H3", "C4")
                  if result["blockers"].get(case) is not True)
    if failed:
        raise SystemExit("Research regressions: " + ", ".join(failed))


if __name__ == "__main__":
    check(json.loads((Path(__file__).parent / "results/results.json").read_text()))
