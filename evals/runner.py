"""Run Citense's real cloud service with the repository's offline adapters."""
import json
import time
from collections import Counter
from unittest.mock import patch

from citense.cloud.service import CloudConfig, CloudRuntime
from citense.config import Settings
from citense.llm.clients import ExtractiveClient
from citense.ingest.loaders import load_pdf
from citense.rag import pipeline
from tests.cloud_fakes import FakeDB, FakeModels, FakeScholar, FakeSupabase

from . import blockers
from .download import CORPUS, PAPERS, ROOT, verify
from .metrics import consistency, contains, dataset, score, relevant


TITLES = {"attention": "Attention Is All You Need", "dpr": "DPR", "selfrag": "Self-RAG",
          "rag": "RAG", "colbert": "ColBERT"}


class Session:
    def __init__(self, providers=None, experiment=None):
        from .experiments import index_paper
        self.db = FakeDB()
        user, token = self.db.add_user()
        runtime = CloudRuntime(CloudConfig(supabase_url="https://offline.invalid", supabase_key="fixture",
                                           quotas={}, ip_quotas={}),
                               settings=Settings(workspace=CORPUS, enable_tracing=False, use_langchain=False),
                               llm=providers[0] if providers else ExtractiveClient(),
                               models=providers[1] if providers else FakeModels(), scholar=FakeScholar(),
                               base=FakeSupabase(self.db), admin=FakeSupabase(self.db, service=True))
        self.service = runtime.session(token, {"id": user})
        self.project = self.service.sb.insert("projects", {"name": "Five papers"})[0]["id"]
        self.ids, self.pages = {}, {}
        for name, meta in PAPERS.items():
            data = (CORPUS / f"{name}.pdf").read_bytes()
            verify(data, meta)
            parsed = load_pdf(data, name + ".pdf")
            self.pages[name] = parsed.pages
            row = self.service._insert_paper(self.project, {"title": parsed.title, "arxiv_id": meta["id"],
                                                            "source": "arxiv", "year": parsed.year})
            self.ids[name] = index_paper(self.service, row, parsed, experiment)["id"]
        self.names = {v: k for k, v in self.ids.items()}
        self.chunks = {c["id"]: dict(c, paper=self.names[c["paper_id"]]) for c in self.db.tables["chunks"]}

    def ask(self, q, scope=None, conversation=None):
        # Observe real routing and rewriting; never infer intent from the test label.
        args = {"paper_ids": [self.ids[scope]]} if scope else {"project_id": self.project}
        p = self.service.pipeline
        elapsed = Counter()
        original = pipeline.transform_query

        def rewrite(*a, **kw):
            before = generate.call_count + stream.call_count
            t = time.perf_counter()
            try:
                return original(*a, **kw)
            finally:
                elapsed["rewrite_calls"] += generate.call_count + stream.call_count - before
                elapsed["rewrite_ms"] += (time.perf_counter() - t) * 1000

        with patch.object(pipeline, "transform_query", rewrite), \
             patch.object(p.retriever, "retrieve", wraps=p.retriever.retrieve) as search, \
             patch.object(p.llm, "generate", wraps=p.llm.generate) as generate, \
             patch.object(p.llm, "stream", wraps=p.llm.stream) as stream:
            start = time.perf_counter()
            events = list(self.service.ask_stream(q, conversation_id=conversation, **args))
            total = (time.perf_counter() - start) * 1000
        meta = next((e["data"] for e in events if e["event"] == "meta"), {})
        answer = next(e["data"] for e in events if e["event"] == "answer")
        obs = {"route": answer.get("route") or meta.get("route") or ("paper" if search.called else "unknown"),
               "searches": search.call_count, "model_calls": generate.call_count + stream.call_count,
               "route_ms": answer.get("latency_ms", {}).get("route"),
               "rewrite_calls": elapsed["rewrite_calls"], "ms": round(total, 3), "rewrite_ms": round(elapsed["rewrite_ms"], 3)}
        return answer, meta.get("conversation_id"), obs

    def evaluate(self, question, targets, scope=None, conversation=None):
        answer, _, obs = self.ask(question, scope, conversation)
        contexts = [self.chunks[c["chunk_id"]] for c in answer["contexts"]]
        return dict(score(answer, targets, contexts, self.chunks), **obs)

    def route_tests(self):
        from citense.cloud.service import ServiceError
        rows = []
        for label, examples in json.loads((ROOT / "routes.json").read_text()).items():
            for q in examples:
                try:
                    _, _, obs = self.ask(q)
                except ServiceError as exc:
                    if exc.status != 422:
                        raise
                    obs = {"route": "rejected", "searches": 0, "model_calls": 0}
                rows.append(dict(question=q, expected=label, **obs))
        return rows

    def reports(self):
        labels = json.loads((ROOT / "reports.json").read_text())
        rows = []
        for name, pid in self.ids.items():
            report = self.service.paper_report(pid)
            for section in report.sections:
                acceptable = labels[section.title][name]
                pages = [c.page for c in section.citations if section.text]
                citations = section.citations if section.text else []
                hits = sum(c.doc_id == pid and relevant(section.title, c.page, c.section, acceptable)
                           for c in citations)
                rows.append(dict(paper=name, section=section.title, pages=pages, hits=hits,
                                 source_sections=[c.section[:60] for c in citations]))
        return rows


def run():
    session = Session()
    cases, extra = dataset()
    core, variants, groups, turns = {}, {}, {}, {}
    for key, (kind, q, targets) in cases.items():
        for t in targets:
            if not contains(session.pages[t["paper"]][int(t["page"]) - 1], t["snippet"]):
                raise ValueError(f"Invalid evidence anchor for {key}")
        scope = targets[0]["paper"] if len(targets) == 1 else key.split("-")[1] if not targets else None
        core[key] = dict(kind=kind, **session.evaluate(q, targets, scope))
    for key, questions in extra["paraphrases"].items():
        targets = cases[key][2]
        variants[key] = [session.evaluate(q, targets, targets[0]["paper"]) for q in questions]
        groups[key] = consistency([core[key], *variants[key]])
    for i, (first, target, question) in enumerate(extra["turns"]):
        setup = cases[first][1]
        if len(cases[first][2]) == 1:
            setup = f"Regarding {TITLES[cases[first][2][0]['paper']]}, {setup}"
        _, cid, _ = session.ask(setup)
        if not cid:
            raise ValueError("Follow-up missing conversation")
        turns[f"T{i+1}"] = session.evaluate(question, cases[target][2], conversation=cid)
    return dict(core=core, variants=variants, groups=groups, turns=turns, routes=session.route_tests(),
                reports=session.reports(), blockers=blockers.run(session.service, session.ids["attention"]))
