"""Build a versioned editorially checked demo from checksum-pinned public PDFs, without network access."""
import gzip
import itertools
import json
from pathlib import Path
import uuid

from citense.agents.paper_intel import PaperReportAgents, REPORT_OUTLINE
from citense.agents.review import ResearchNotes
from citense.cloud.service import CloudComparisonAgents
from citense.schemas import Citation, ComparisonCell, ReviewSection
from scripts.demo_claims import CLAIMS, METADATA

from citense.cloud.service import CloudCitense, CloudConfig, CloudRuntime, DEMO_PROJECT, RESULTS_VERSION
from citense.ingest.loaders import load_pdf
from citense.llm.clients import ExtractiveClient
from evals.download import CORPUS, PAPERS, verify
from tests.cloud_fakes import FakeDB, FakeSupabase


def build():
    dest = Path("citense/cloud") / f"library-{RESULTS_VERSION}.json.gz"
    if dest.exists():
        return
    db = FakeDB()
    admin = FakeSupabase(db, service=True)
    rt = CloudRuntime(CloudConfig(supabase_url="http://localhost", supabase_key="offline"),
                      llm=ExtractiveClient(), admin=admin, base=admin)
    svc = CloudCitense(rt, admin, None, admin_mode=True)
    project = admin.insert("projects", {"name": DEMO_PROJECT, "is_public": True})[0]["id"]
    cells = {}
    ids, reports, comparisons = {}, {}, {}
    for key, info in PAPERS.items():
        raw = (CORPUS / f"{key}.pdf").read_bytes()
        verify(raw, info)
        parsed = load_pdf(raw, name=key + ".pdf")
        ref = info["id"].split("v")[0]
        paper = svc._insert_paper(project, {**METADATA[key], "id": str(uuid.uuid5(uuid.NAMESPACE_URL, ref)),
                                            "source": "arxiv", "arxiv_id": ref})
        svc._index(paper, parsed)
        pid = ids[ref] = paper["id"]
        chunks = svc.db.list_chunks(pid)
        sections = []
        for (title, question), item in zip(REPORT_OUTLINE, CLAIMS[key], strict=True):
            section = ReviewSection(title=title, question=question, status="insufficient")
            if item:
                anchor, caption = item
                for chunk in chunks:
                    text = " ".join(chunk.text.split())
                    pos = text.lower().find(anchor.lower())
                    if pos < 0:
                        continue
                    citation = Citation(doc_id=pid, chunk_id=f"{chunk.chunk_id}:at{pos}", title=paper["title"], marker=1,
                                        page=chunk.page, section=chunk.section, year=paper["year"],
                                        snippet=text[max(0, pos - 90):pos + len(anchor) + 170])
                    section = ReviewSection(title=title, question=question, status="verified", citations=[citation],
                                            text=caption + " [1]", faithfulness=1)
                    break
                else:
                    raise ValueError((key, anchor))
            sections.append(section)
        report = PaperReportAgents(svc, svc.pipeline).composer(dict(steps=[], sections=sections, doc_id=pid))["report"]
        report.generator = RESULTS_VERSION + "|editorial"
        reports[ref] = report.model_dump(mode="json")
        cells[ref] = sections
    agent = CloudComparisonAgents(svc, svc.pipeline)
    for n in range(2, 6):
        for group in itertools.combinations(sorted(ids), n):
            state = dict(steps=[], doc_ids=[ids[k] for k in group], cells=[])
            for k in group:
                for aspect, index in zip(agent.aspects, [1, 3, 4, 5, 2, 6], strict=True):
                    s = cells[k][index]
                    state["cells"].append(ComparisonCell(doc_id=ids[k], aspect=aspect, text=s.text or "No checked passage.",
                                                        citations=s.citations, faithfulness=s.faithfulness,
                                                        status="verified" if s.text else "not_reported"))
            state["synthesis"] = agent._rule_synthesis(state, agent._names(state))
            comp = agent.composer(state)["comparison"]
            comp.similarity = []
            comparisons["+".join(group)] = comp.model_dump(mode="json")
    agent = ResearchNotes(svc.pipeline)
    state = dict(steps=[], topic=DEMO_PROJECT)
    state.update(agent.planner(state))
    for section, idx in zip(state["sections"], [0, 6]):
        for ref in ("2005.11401", "2310.11511") if idx == 0 else ("2005.11401", "1706.03762"):
            src = cells[ref][idx]
            marker = len(section.citations) + 1
            section.citations.append(src.citations[0].model_copy(update={"marker": marker}))
            section.text += src.text.replace("[1]", f"[{marker}]") + " "
        section.status, section.faithfulness = "verified", 1
    notes = agent.composer(state)["review"].model_dump(mode="json")
    notes.update(notes=True, scope=list(ids.values()))
    import re
    # Each excerpt has a distinct marker in the composer but retains the real chunk ID in the API.
    payload = dict(ids=ids, reports=reports, comparisons=comparisons, notes=notes)
    dest.write_bytes(gzip.compress(re.sub(r':at[0-9]+(?=")', "", json.dumps(payload, ensure_ascii=False)).encode(), mtime=0))
    print(len(comparisons), "comparisons and", len(notes["references"]), "notes references")


if __name__ == "__main__":
    build()
