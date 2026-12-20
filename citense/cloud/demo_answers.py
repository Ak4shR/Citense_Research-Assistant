"""Editorial answers for the public project starters. Recheck the current pages on every hit."""
from time import perf_counter

from ..rag.guardrails import check_answer
from ..schemas import Chunk, GroundedAnswer, RetrievedChunk
from .supabase import SupabaseError

ANSWERS = {
    "How does retrieval-augmented generation reduce hallucination?": [
        ("2005.11401", 10, "the fact that it is more strongly grounded in real factual knowledge (in this case Wikipedia) makes it “hallucinate” less with generations that are more factual",
         "The authors attribute fewer hallucinations to grounding generations in factual knowledge from Wikipedia"),
    ],
    "Compare dense passage retrieval with BM25.": [
        ("2004.04906", 1, "our dense retriever outperforms a strong LuceneBM25 system greatly by 9%-19% absolute in terms of top-20 passage retrieval accuracy",
         "The dense retriever outperforms LuceneBM25 by 9%-19% absolute in top-20 passage retrieval accuracy"),
        ("2004.04906", 7, "Computing dense embeddings on 21-million passages is resource intensive, but can be easily parallelized, taking roughly 8.8 hours on 8 GPUs.",
         "Computing dense embeddings for 21-million passages took roughly 8.8 hours on 8 GPUs"),
    ],
    "What are the main limitations reported?": [
        ("2310.11511", 11, "While our method shows significant improvements in terms of performance, factuality, and citation accuracy, it can still generate outputs that are not fully supported by the citations.",
         "Self-RAG can still generate outputs that are not fully supported by the citations"),
        ("2004.04906", 7, "Computing dense embeddings on 21-million passages is resource intensive, but can be easily parallelized, taking roughly 8.8 hours on 8 GPUs.",
         "For dense passage retrieval, computing dense embeddings on 21-million passages is resource intensive"),
    ],
}


def prepared_answer(question, rows, db):
    from .service import DEMO_ARXIV

    started = perf_counter()
    sources = ANSWERS.get(question)
    if not sources or len(rows) != len(DEMO_ARXIV):
        return None
    if any(not row.get("is_public") or row.get("owner") or row.get("status") != "ready" for row in rows.values()):
        return None
    by_ref = {r.get("arxiv_id"): pid for pid, r in rows.items()}
    if set(by_ref) != set(DEMO_ARXIV):
        return None
    ids = list(dict.fromkeys(by_ref[ref] for ref, *_ in sources))
    try:
        pages = {r["id"]: r.get("pages") or [] for r in db.select("papers", "id,pages", [("id", "in", ids)])}
    except SupabaseError:
        return None
    contexts, claims = [], []
    for i, (ref, number, quote, claim) in enumerate(sources, 1):
        pid = by_ref[ref]
        book = pages.get(pid, [])
        if (not isinstance(book, list) or len(book) < number or not isinstance(book[number - 1], str)
                or quote not in " ".join(book[number - 1].split())):
            return None
        chunk = Chunk(chunk_id=f"{pid}:page:{number}", doc_id=pid, page=number, index=number - 1, text=quote)
        contexts.append(RetrievedChunk(chunk=chunk, title=rows[pid]["title"]))
        claims.append(f"{claim} [{i}].")
    report = check_answer(" ".join(claims), contexts, strict=True)
    if report.removed or len(report.citations) != len(sources) or report.faithfulness != 1:
        return None
    return GroundedAnswer(question=question, answer=report.answer, citations=report.citations,
                          contexts=contexts, sentences=report.sentences, faithfulness=report.faithfulness,
                          citation_coverage=report.citation_coverage, model="Reviewed demo",
                          latency_ms={"prepared": round(1000 * (perf_counter() - started), 2)})
