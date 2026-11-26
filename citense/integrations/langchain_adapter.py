"""Expose Citense's hybrid retriever as a LangChain retriever.

This lets you plug Citense retrieval into any LangChain chain / agent / LangGraph flow::

    from citense.service import Citense
    from citense.integrations.langchain_adapter import CitenseRetriever

    app = Citense()
    retriever = CitenseRetriever(app=app, k=5)
    docs = retriever.invoke("How does reranking affect faithfulness?")

Requires ``pip install langchain-core``.
"""
from __future__ import annotations

from typing import Any, Optional

try:
    from langchain_core.callbacks import CallbackManagerForRetrieverRun
    from langchain_core.documents import Document as LCDocument
    from langchain_core.retrievers import BaseRetriever
except ImportError as e:  # pragma: no cover - optional dependency
    raise ImportError("langchain-core is required: pip install langchain-core") from e

from ..rag.pipeline import retrieval_config_from


class CitenseRetriever(BaseRetriever):
    app: Any
    k: int = 6
    doc_ids: Optional[list[str]] = None

    model_config = {"arbitrary_types_allowed": True}

    def _get_relevant_documents(self, query: str, *, run_manager: CallbackManagerForRetrieverRun) -> list[LCDocument]:
        cfg = retrieval_config_from(self.app.settings, top_k=self.k)
        res = self.app.retriever.retrieve(query, cfg, doc_ids=self.doc_ids)
        return [
            LCDocument(
                page_content=r.chunk.text,
                metadata={"chunk_id": r.chunk.chunk_id, "doc_id": r.chunk.doc_id, "title": r.title,
                          "year": r.year, "page": r.chunk.page, "section": r.chunk.section, "score": r.score},
            )
            for r in res.chunks
        ]
