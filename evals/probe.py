"""Isolate stages so routing and retrieval experiments need no additional answer calls."""
import json
from unittest.mock import patch

from citense.agents.paper_intel import PaperReportAgents
from citense.cloud.service import ServiceError, question_hint

from .download import ROOT
from .metrics import dataset, matches, relevant


class Retrieved(Exception):
    pass


def observed_route(session, q):
    with patch.object(session.service.pipeline, "ask_stream", side_effect=Retrieved):
        try:
            answer, _, obs = session.ask(q)
            return obs["route"]
        except Retrieved:
            return "paper"
        except ServiceError as e:
            if e.status == 422:
                return "rejected"
            raise


def run_probes(session, folder, meter, stage):
    rows = []
    scope_hits = []
    service = session.service
    cases, extra = dataset()
    start = len(meter.events)
    if stage in ("routes", "heldout"):
        for label, questions in json.loads((ROOT / (stage + ".json")).read_text()).items():
            for q in questions:
                route = observed_route(session, q)
                rows.append([label, route])
    elif stage == "reports":
        labels = json.loads((ROOT / "reports.json").read_text())
        for name, pid in session.ids.items():
            agent = PaperReportAgents(service, service.pipeline)
            state = {"topic": pid, "doc_id": pid, "doc_ids": [pid], "steps": []}
            state.update(agent.planner(state))
            result = agent.retriever(state)
            for i, prep in result["prepared"].items():
                title = state["sections"][i].title
                pages = labels[title][name]
                rows.append([name, title, [int(relevant(title, r.chunk.page, r.chunk.section, pages))
                                           for r in prep.contexts]])
    else:
        queries = []
        if stage == "turns":
            for first, target, q in extra["turns"]:
                previous = ROOT / "results" / "baseline" / f"{first}.json"
                if previous.exists():
                    text = json.loads(previous.read_text())["answer"]["answer"]
                    queries.append((target, q, [(cases[first][1], text)]))
        elif stage == "search":
            for key, variants in extra["paraphrases"].items():
                queries.append((key, variants[0], []))
        for key, q, history in queries:
            t = cases[key][2][0]
            scope = list(session.ids.values()) if history else [session.ids[t["paper"]]]
            prep = service.pipeline.prepare(q, doc_ids=scope, history=history, search_hint=question_hint(q),
                                            **({} if history else {"min_rerank_score": 0.0}))
            rank = next((i for i, r in enumerate(prep.contexts, 1)
                         if matches(t, session.chunks[r.chunk.chunk_id])), None)
            scope_hits.append(sum(session.names[r.chunk.doc_id] == t["paper"] for r in prep.contexts))
            rows.append([key, q, rank])
    data = dict(rows=rows, scope_hits=scope_hits, events=meter.events[start:])
    if stage in ("routes", "heldout"):
        labels = sorted(set(label for label, _ in rows))
        data["confusion"] = {label: {route: rows.count([label, route]) for route in labels + ["rejected"]}
                             for label in labels}
        data["accuracy"] = sum(a == b for a, b in rows) / len(rows)
        data["paper_diversion"] = sum(a == "paper" and b != a for a, b in rows) / sum(a == "paper" for a, _ in rows)
        print(data["accuracy"], data["paper_diversion"])
    (folder / f"{stage}.json").write_text(json.dumps(data, indent=2) + "\n")
    print(stage, len(rows), "examples", len(data["events"]), "logical requests", round(meter.spent, 2), "UTC usage")
