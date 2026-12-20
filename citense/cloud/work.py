"""One leased worker step per poll. Client input is never a checkpoint."""
from __future__ import annotations

import hashlib
import json
import time
import uuid
from copy import copy, deepcopy

from ..agents.paper_intel import PaperReportAgents
from ..agents.review import LiteratureReviewAgents, ResearchNotes
from ..llm.clients import LLMError, RouterClient
from ..rag.prompts import format_context
from ..schemas import ComparisonCell, ReviewSection, PaperComparison
from .service import CloudComparisonAgents, ServiceError
from .supabase import Supabase, SupabaseError


class JobModel:
    """Request-local limits. Never change the shared interactive model."""
    is_extractive = False

    def __init__(self, router, admin):
        self.name, self.router, self.admin = router.name, router, admin
        self.deadline = time.monotonic() + 55

    def generate(self, messages, **options):
        limited = False
        for label, provider in self.router._available():
            if self.router._until.get(provider.name, 0) > time.time():
                limited = True
                continue
            if time.monotonic() >= self.deadline:
                raise ServiceError("This step took too long. Retry to resume.", 503)
            client = copy(provider)
            client.timeout, client.max_retries = 12, 0
            if label == "Groq":
                # Conservative estimate for prose, including multilingual inputs and response budget.
                size = sum(len(m.content.encode()) for m in messages)
                n = 150 + size // 2 + options.get("max_tokens", 900)
                if self.admin.rpc("reserve_job_tokens", {"n": n}) is not True:
                    limited = True
                    continue
            try:
                return client.generate(messages, **options)
            except LLMError as exc:
                limited |= any(k in str(exc).lower() for k in ("429", "quota", "daily", "neuron", "402"))
                self.router._penalise(provider, exc)
        if limited:
            raise ServiceError("Free AI capacity reached. Retry in about a minute for minute limits "
                               "or after 00:00 UTC for the daily allowance. Completed work is saved.", 429)
        raise ServiceError("The writing service is unavailable. Retry to resume saved work.", 503)


def _limit(svc, db):
    pipeline = svc.pipeline
    if isinstance(pipeline.llm, RouterClient):
        pipeline.llm = JobModel(pipeline.llm, db)
        pipeline.generator = None
        if hasattr(pipeline.nli, "llm"):
            pipeline.nli.llm = pipeline.llm
    if svc.retriever.models:
        models = copy(svc.retriever.models)
        models.timeout, models.max_retries = 5, 0
        svc.retriever.models = models


def _compare(svc, ids, data, project):
    agent = CloudComparisonAgents(svc, svc.pipeline, max_rounds=1, use_llm_extraction=False)
    doc = ids[data.get("completed", 0)]
    state = {"steps": [], "doc_ids": [doc]}
    report = svc.cached_report(doc)
    # Reuse verified report references as retrieval hints. Recheck all text with
    # the original paper chunks since users can write their own saved reports.
    if report and report.references:
        from ..schemas import RetrievedChunk
        chunks = {c.chunk_id: c for c in svc.db.list_chunks(doc)}
        ctx = [RetrievedChunk(chunk=chunks[r.chunk_id], score=1.0) for r in report.references
               if r.chunk_id in chunks][:6]
    else:
        ctx = []
    if len(ctx) < 4:
        ctx = agent.retriever(state)["contexts"][doc][:6]
    # Writer and judge see identical excerpts, with stable chunk IDs.
    ctx = [r.model_copy(update={"chunk": r.chunk.model_copy(update={"text": r.chunk.text[:640]})}) for r in ctx]
    state.update(contexts={doc: ctx}, drafts={doc: agent._analyse_paper(doc, ctx)})
    checked = agent.fact_checker(state)["cells"]
    data["parts"].extend(c.model_dump(mode="json") for c in checked)
    data["completed"] = data.get("completed", 0) + 1
    if data["completed"] < len(ids):
        return
    state.update(doc_ids=ids, cells=[ComparisonCell.model_validate(c) for c in data["parts"]])
    state.update(agent.extractor(state))
    state["synthesis"] = agent._rule_synthesis(state, agent._names(state))
    result = agent.composer(state)["comparison"].model_dump(mode="json")
    svc.sb.insert("comparisons", {"owner": svc.user_id, "project_id": project, "paper_ids": ids,
                                  "cache_key": svc._comparison_key(ids), "data": result},
                  upsert=True, on_conflict="cache_key,owner", returning=False)
    return result


def _write(svc, ids, data, project, kind, topic, count, notes):
    report = kind == "report"
    agent = (PaperReportAgents(svc, svc.pipeline, max_rounds=1, use_llm_extraction=False) if report else
             (ResearchNotes if notes else LiteratureReviewAgents)(svc.pipeline, max_sections=count, max_rounds=1))
    state = {"steps": [], "doc_ids": ids, "doc_id": ids[0], "topic": topic}
    if "outline" not in data:
        data["outline"] = [s.model_dump() for s in agent.planner(state)["sections"]]
    state["sections"] = [ReviewSection.model_validate(data["outline"][len(data["parts"])])]
    state.update(agent.retriever(state))
    prep = state["prepared"][0]
    prep.contexts = [r.model_copy(update={"chunk": r.chunk.model_copy(update={"text": r.chunk.text[:850]})})
                     for r in prep.contexts[:4]]
    prep.context_text = format_context(prep.contexts)
    state.update(agent.writer(state))
    section = agent.fact_checker(state)["sections"][0]
    data["parts"].append(section.model_dump(mode="json"))
    if len(data["parts"]) < len(data["outline"]):
        return
    state["sections"] = [ReviewSection.model_validate(s) for s in data["parts"]]
    if report:
        svc._corpus = ids
        state.update(agent.extractor(state))
        result = agent.composer(state)["report"]
        result.generator = svc.rt.generator
        svc._save_report(svc.require_paper(ids[0]), result)
        return result.model_dump(mode="json")
    review = agent.composer(state)["review"].model_dump(mode="json")
    review.update(scope=ids, notes=notes)
    saved = svc.sb.insert("reviews", {"project_id": project, "topic": topic, "data": review})
    return {"id": str(saved[0]["id"]), "review": review}


def poll(svc, kind, ids, *, topic="", project=None, notes=False, count=4, refresh=False):
    """Return (snapshot, optional background task). All reads re-authorize the full scope."""
    if isinstance(svc.sb, Supabase):
        # Request-local clients only. Leave time to save a failed step before the lease runs out.
        svc.sb = svc.store.db = svc.retriever.db = copy(svc.sb)
        svc.sb.deadline = time.monotonic() + 72
    if project:
        svc.require_project(project, writable=False)
    ids = list(dict.fromkeys(ids or (svc.project_paper_ids(project) if project else [])))
    if not ids or (kind == "compare" and not 2 <= len(ids) <= 6):
        raise ServiceError("Choose ready papers first.", 422)
    rows = svc.require_papers(ids)
    shared = all(r["is_public"] for r in rows.values())
    project = None if shared else project or str(rows[ids[0]]["project_id"])
    if shared:
        from .library import prepared
        value = prepared(rows, kind if kind != "review" or notes else "custom")
        if value:
            return value, None
    if shared or not refresh:
        if kind == "report" and (hit := svc.cached_report(ids[0])):
            return hit.model_dump(mode="json"), None
        if kind == "compare":
            cached = svc.sb.select_one("comparisons", "data", [("cache_key", "eq", svc._comparison_key(ids))])
            if cached:
                return PaperComparison.model_validate(cached["data"]).model_dump(mode="json"), None
    if kind == "review" and len(topic.strip()) < 3:
        raise ServiceError("Please enter a longer review topic.", 422)
    db = svc.rt.admin
    if not db or not svc.user_id:
        raise ServiceError("Background work isn't configured. Contact the site operator.", 503)
    if isinstance(db, Supabase):
        db = copy(db)
        db.deadline = time.monotonic() + 100
        svc.store.admin = db
    identity = [svc.user_id, svc.rt.result_kind, kind, ids, project, topic, count, notes, refresh]
    key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    where = [("id", "eq", key), ("owner", "eq", svc.user_id)]
    row = db.select_one("work_items", "*", where)
    data = row["state"] if row else {"parts": []}
    if data.get("result"):
        if refresh or kind == "review":
            db.delete("work_items", where + [("lease", "eq", row["lease"])])
        return data["result"], None
    now = int(time.time())
    snapshot = {"pending": True, "parts": data["parts"]}
    if row and row["until_at"] > now:
        return snapshot, None
    lease = {"lease": str(uuid.uuid4()), "until_at": now + 120}
    if row:
        if not db.update("work_items", lease, where + [("lease", "eq", row["lease"])]):
            return snapshot, None
    else:
        svc.quota("job")
        try:
            db.insert("work_items", dict(lease, id=key, owner=svc.user_id, papers=ids, state=data))
        except SupabaseError as exc:
            if exc.status == 409:
                return snapshot, None
            raise
    owned = where + [("lease", "eq", lease["lease"])]
    if failure := data.pop("failure", None):
        db.update("work_items", {"state": data, "until_at": 0}, owned)
        raise ServiceError(*failure)

    # A stopped worker cannot be used as an unlimited model-call ticket.
    # Reserve each attempt before work, including attempts lost to a hard timeout.
    if data.get("attempts", 0) >= 3:
        try:
            svc.quota("job")
        except ServiceError:
            db.update("work_items", {"until_at": 0}, owned)
            raise
        data["attempts"] = 0
    data["attempts"] = data.get("attempts", 0) + 1
    if not db.update("work_items", {"state": data}, owned):
        return snapshot, None

    def advance():
        updated = deepcopy(data)
        updated.pop("attempts", None)
        try:
            _limit(svc, db)
            if kind == "compare":
                result = _compare(svc, ids, updated, project)
            else:
                result = _write(svc, ids, updated, project, kind, topic, count, notes)
            if result:
                updated = {"result": result}
        except ServiceError as exc:
            updated = dict(data, failure=[str(exc), exc.status])
        except Exception:
            updated = dict(data, failure=["A background step failed. Retry to resume from the last saved step.", 503])
        db.update("work_items", {"state": updated, "until_at": 0}, owned)
    return snapshot, advance
