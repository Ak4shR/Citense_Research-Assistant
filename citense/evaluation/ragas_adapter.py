"""Optional RAGAS integration (https://docs.ragas.io).

RAGAS scores answers with an LLM-as-judge (faithfulness, answer relevancy, context
precision). Citense ships its own transparent metrics (see ``metrics.py``); use this
adapter when you want the standard RAGAS numbers as well.

Requires:  pip install -r requirements-integrations.txt
RAGAS's API changes between versions; this adapter targets ragas>=0.2 and fails with a
clear message otherwise.
"""
from __future__ import annotations

from typing import Optional

import pandas as pd

from ..config import Settings
from ..schemas import GroundedAnswer


class RagasUnavailable(RuntimeError):
    pass


def _judge_llm(settings: Settings):
    try:
        from ragas.llms import LangchainLLMWrapper
    except ImportError as e:
        raise RagasUnavailable("ragas is not installed: pip install -r requirements-integrations.txt") from e
    if settings.llm_provider == "ollama":
        try:
            from langchain_ollama import ChatOllama
        except ImportError as e:
            raise RagasUnavailable("pip install langchain-ollama") from e
        return LangchainLLMWrapper(ChatOllama(model=settings.llm_model, base_url=settings.llm_endpoint,
                                              temperature=0))
    if settings.llm_provider == "openai_compatible":
        try:
            from langchain_openai import ChatOpenAI
        except ImportError as e:
            raise RagasUnavailable("pip install langchain-openai") from e
        return LangchainLLMWrapper(ChatOpenAI(model=settings.llm_model, base_url=settings.llm_endpoint,
                                              api_key=settings.llm_api_key or "none", temperature=0))
    raise RagasUnavailable("RAGAS needs a generative LLM (switch provider from 'extractive').")


def ragas_evaluate(answers: list[GroundedAnswer], settings: Settings,
                   references: Optional[list[str]] = None) -> pd.DataFrame:
    """Score Citense answers with RAGAS. Returns one row per question."""
    try:
        from ragas import EvaluationDataset, SingleTurnSample, evaluate
        from ragas.metrics import Faithfulness, LLMContextPrecisionWithoutReference, ResponseRelevancy
    except ImportError as e:
        raise RagasUnavailable("ragas>=0.2 is required: pip install -r requirements-integrations.txt") from e

    llm = _judge_llm(settings)
    samples = []
    for i, a in enumerate(answers):
        kwargs = dict(user_input=a.question, response=a.answer,
                      retrieved_contexts=[c.chunk.text for c in a.contexts] or [""])
        if references and i < len(references) and references[i]:
            kwargs["reference"] = references[i]
        samples.append(SingleTurnSample(**kwargs))
    metrics = [Faithfulness(llm=llm), LLMContextPrecisionWithoutReference(llm=llm)]
    try:  # ResponseRelevancy needs embeddings; use the same HF model as retrieval when possible
        from langchain_huggingface import HuggingFaceEmbeddings
        from ragas.embeddings import LangchainEmbeddingsWrapper

        emb = LangchainEmbeddingsWrapper(HuggingFaceEmbeddings(model_name=settings.embedding_model))
        metrics.append(ResponseRelevancy(llm=llm, embeddings=emb))
    except Exception:
        pass
    result = evaluate(EvaluationDataset(samples=samples), metrics=metrics, show_progress=False)
    return result.to_pandas()
