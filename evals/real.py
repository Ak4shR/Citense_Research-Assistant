"""Opt-in benchmark. Run via evals/real.sh. Restrict all network I/O to public benchmark inference."""
import argparse
import json
import logging
import os
import sys
from unittest.mock import patch

import requests

from .download import ROOT
from .meter import Meter, Pause

SCOUT = "@cf/meta/llama-4-scout-17b-16e-instruct"
PANEL = "A1 R2 D7 C5 S7 M1 U-attention-0 U-selfrag-1 A7 R1 D1 C4 S4 M4 U-dpr-0 U-colbert-1 U-rag-0".split()


def models(experiment):
    from citense.cloud.models import CloudflareModels
    from citense.llm.clients import OpenAICompatibleClient
    account = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    token = os.environ["CLOUDFLARE_API_TOKEN"]
    if len(account) != 32 or not all(c in "0123456789abcdefABCDEF" for c in account):
        raise Pause("Check account configuration")
    url = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1"
    return (OpenAICompatibleClient(SCOUT, url, token, timeout=45, max_retries=0),
            CloudflareModels(account, token, timeout=45, max_retries=0,
                             **({"embed_model": "@cf/baai/bge-m3"} if experiment == "multilingual" else {})))


def run(args, meter):
    from .grade import grade, totals
    from .metrics import dataset
    from .runner import Session
    providers = models(args.label)
    session = Session(providers, args.label) if not args.regrade else None
    if args.label == "wide" and session:
        session.service.pipeline.settings.rerank_top_n = 40
    cases, extra = dataset()
    print("Indexed", len(session.chunks) if session else 0, "chunks. UTC daily usage", round(meter.spent, 2), flush=True)
    folder = ROOT / "results" / args.label
    folder.mkdir(parents=True, exist_ok=True)
    keys = list(dict.fromkeys(PANEL + list(cases))) if args.full else PANEL
    rows = {}
    if args.probe == "retrieval":
        from .experiments import retrieval_trial
        retrieval_trial(session, folder, meter)
        return
    if args.probe:
        from .probe import run_probes
        run_probes(session, folder, meter, args.probe)
        return
    for key in keys:
        kind, q, targets = cases[key]
        scope = targets[0]["paper"] if len(targets) == 1 else key.split("-")[1] if not targets else None
        start = len(meter.events)
        if args.regrade:
            row = json.loads((folder / f"{key}.json").read_text())
            answer, evidence, events = row["answer"], row["evidence"], row["events"]
        else:
            answer, _, obs = session.ask(q, scope)
            if answer["status"] == "error":
                raise Pause("Ask returned an error")
            chunks = {c["chunk_id"]: session.chunks[c["chunk_id"]] for c in answer["contexts"]}
            evidence = {k: {field: v[field] for field in ("paper", "page", "text")} for k, v in chunks.items()}
            events = meter.events[start:]
            row = dict(answer=answer, evidence=evidence, events=events, obs=obs)
        grading_start = len(meter.events)
        result = grade(answer, evidence, targets, providers[0])
        rows[key] = dict(result, events=events, grade_calls=len(meter.events)-grading_start)
        row["result"] = result
        (folder / f"{key}.json").write_text(json.dumps(row))
        print(key, answer["status"], len(events), "calls", round(meter.spent, 1), "neurons today", flush=True)

    fake = json.loads((ROOT / "baseline/results.json").read_text())["core"]
    summary = dict(real=totals(rows), offline=totals({k: fake[k] for k in rows}), cases=rows)
    (folder / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(summary["real"])

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("label", choices=["baseline", "candidate", "revised", "wide", "title", "context", "multilingual"])
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--regrade", action="store_true")
    parser.add_argument("--probe", choices=["retrieval","routes","heldout","reports","search","turns"])
    parser.add_argument("--replay", action="store_true", help="forbid network requests")
    args = parser.parse_args()
    sys.modules["dotenv"] = None
    logging.disable(logging.CRITICAL)
    meter = Meter(replay=args.replay)
    def send(session, req, **kwargs):
        return meter.request(session, req, **kwargs)
    try:
        with patch.object(requests.Session, "send", send):
            run(args, meter)
    except Pause as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except Exception as exc:
        print("Evaluation stopped:", type(exc).__name__, file=sys.stderr)
        return 2
    finally:
        meter.db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
