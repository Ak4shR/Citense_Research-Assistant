"""Independent expected outcomes, including scripted model failure modes."""
import json

from citense.cloud.judge import JudgedNLI
from citense.rag.guardrails import check_answer
from citense.schemas import Chunk, RetrievedChunk
from tests.conftest import FakeLLM


def passage(text, i=1):
    return RetrievedChunk(chunk=Chunk(chunk_id=f"d:{i}", doc_id="d", index=i, text=text), title="Fixture")


def judged(text, sources, verdict, supports=()):
    reply = {"claims": [{"claim": 1, "verdict": verdict, "passages": list(supports)}]}
    nli = JudgedNLI(FakeLLM(replies=[json.dumps(reply)]))
    nli.judge(text, sources)
    return check_answer(text, sources, nli=nli, strict=True)


def run(service, paper):
    fact = "Hybrid search improves retrieval recall"
    cited = fact + " [1]."
    sources = [passage(fact + " on open domain questions."), passage("The dataset contains articles.", 2)]
    rejected = judged(cited, [passage("Hybrid search may improve retrieval recall in future trials.")],
                      "unsupported")
    short = judged(cited + " Mortality doubled.", sources, "supported", [1])
    extra = judged(fact + " [1,2].", sources, "supported", [1])
    paraphrase = judged("Learning time fell fifty percent [1].", [passage("Training duration decreased by half.")],
                        "supported", [1])
    try:
        malformed = JudgedNLI(FakeLLM(replies=['{"claims":[null]}']))
        safe = not malformed.judge(cited, sources) and malformed.score(sources[0].chunk.text, fact)[0] < 0.5
    except Exception:
        safe = False

    # Drive the actual Ask event boundary. A draft later rejected by the judge must never reach a token event.
    draft = "The invented telescope discovered seventeen planets [1]."
    llm = FakeLLM(replies=[draft, '{"claims":[{"claim":1,"verdict":"unsupported","passages":[]}]}'])
    pipeline = service.pipeline
    pipeline.llm = llm
    pipeline.generator = None
    pipeline.nli = JudgedNLI(llm)
    events = list(service.ask_stream("What are the attention layers?", paper_ids=[paper],
                                     use_query_rewriting=False, use_hyde=False))
    tokens = "".join(e["data"] for e in events if e["event"] == "token")
    final = next(e["data"] for e in events if e["event"] == "answer")
    return {
        "C4": not judged(
            "Self-RAG consistently retrieves a fixed number of documents for generation [1].",
            [passage("Figure 1: Overview of SELF-RAG. SELF-RAG learns to retrieve, critique, "
                     "and generate text passages to enhance overall generation quality, factuality, "
                     "and verifiability. consistently retrieves a fixed number of documents for "
                     "generation regardless of the retrieval necessity")], "supported", [1]
        ).citations,
        "C1": fact not in rejected.answer and not rejected.citations,
        "C2": fact in short.answer and "Mortality" not in short.answer,
        "C3": bool(llm.calls) and final["status"] != "error" and
              "invented" not in tokens and "invented" not in final["answer"],
        "H1": fact in extra.answer and [c.marker for c in extra.citations] == [1] and "[2]" not in extra.answer,
        "H2": "Learning time" in paraphrase.answer and bool(paraphrase.citations),
        "H3": safe,
    }
