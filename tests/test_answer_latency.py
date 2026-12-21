import json
import threading
from types import SimpleNamespace

from citense.cloud.judge import JudgedNLI, JudgedPipeline
from citense.rag.query_transform import HYDE_SYSTEM
from citense.retrieval.retriever import RetrievalResult
from citense.schemas import Chunk, GroundedAnswer, RetrievedChunk
from tests.conftest import FakeLLM, make_settings

QUESTION = "Which collection did the researchers evaluate on?"
CLAIM = "The researchers evaluated retrieval on the Museum collection"


def pipeline(tmp_path, scores, llm):
    searches = []

    def retrieve(query, cfg, **options):
        searches.append((query, options))
        score = scores[len(searches)-1]
        chunk = Chunk(chunk_id="a", doc_id="b", index=0, page=1, text=CLAIM + ".")
        return RetrievalResult([RetrievedChunk(chunk=chunk, title="Catalogues", score=1, rerank_score=score)])

    settings = make_settings(tmp_path, strict_mode=True)
    settings.use_query_rewriting = settings.use_hyde = True
    p = JudgedPipeline(SimpleNamespace(retrieve=retrieve), llm, settings, nli=JudgedNLI(llm))
    p.generator = None
    return p, searches


def test_strong_first_search_never_calls_planner(tmp_path):
    llm = FakeLLM()
    p, searches = pipeline(tmp_path, [.9], llm)
    result = p.prepare(QUESTION, adaptive=True)
    assert not llm.calls
    assert searches[0][0] == QUESTION and not searches[0][1]["extra_queries"]
    assert result.timings["query_transform"] == 0


def test_weak_retrieval_allows_one_rewrite(tmp_path):
    llm = FakeLLM(['{"queries":["benchmark corpus"]}'])
    p, searches = pipeline(tmp_path, [.01, .8], llm)
    result = p.prepare(QUESTION, adaptive=True)
    assert len(llm.calls) == 1 and llm.calls[0][0].content != HYDE_SYSTEM
    assert len(searches) == 2 and searches[1][1]["extra_queries"] == ["benchmark corpus"]
    assert result.question == QUESTION and result.contexts[0].rerank_score == .8


def test_bad_rewrite_uses_initial_evidence(tmp_path):
    llm = FakeLLM(["malformed"])
    p, searches = pipeline(tmp_path, [.14], llm)
    result = p.prepare(QUESTION, adaptive=True)
    assert len(llm.calls) == len(searches) == 1
    assert result.contexts and result.question == QUESTION


def test_first_claim_checked_while_writer_is_running(tmp_path):
    ready = threading.Event()
    seen = []

    class Writer(FakeLLM):
        def stream(self, *args, **kwargs):
            yield CLAIM + " [1]. They "
            assert ready.wait(2)
            yield "visited 999 planets [1]."

    llm = Writer([json.dumps({"claims": [{"claim": 1, "verdict": verdict, "passages": passages}]})
                  for verdict, passages in [("supported", [1]), ("unsupported", [])]])
    p, _ = pipeline(tmp_path, [.9], llm)

    def verified(answer):
        seen.append(answer)
        ready.set()

    result = list(p.ask_stream(QUESTION, progress_only=True, on_verified=verified))
    assert seen and seen[0].answer == CLAIM + " [1]."
    assert isinstance(result[-1], GroundedAnswer) and result[-1].answer == seen[0].answer
    assert len(llm.calls) == 2
    assert "999" not in llm.calls[0][1].content
    assert CLAIM not in llm.calls[1][1].content.split("CLAIMS:")[-1]


def test_rejected_lead_stays_private_and_does_not_replace_evidence(tmp_path):
    llm = FakeLLM(["The researchers investigated 888 planets [1]. " + CLAIM + " [1].",
                   '{"claims":[{"claim":1,"verdict":"unsupported","passages":[]}]}',
                   '{"claims":[{"claim":1,"verdict":"supported","passages":[1]}]}'])
    p, _ = pipeline(tmp_path, [.9], llm)
    seen = []
    result = list(p.ask_stream(QUESTION, progress_only=True, on_verified=seen.append))
    assert not seen and "888" not in result[-1].answer and CLAIM in result[-1].answer


def test_weak_rewrite_cannot_displace_stronger_original(tmp_path):
    p, _ = pipeline(tmp_path, [.15, .01], FakeLLM(['{"queries":["museum corpus"]}']))
    assert p.prepare(QUESTION, adaptive=True).contexts[0].rerank_score == .15
