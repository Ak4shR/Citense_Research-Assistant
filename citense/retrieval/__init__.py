"""Hybrid retrieval: BM25 + dense embeddings + RRF + cross-encoder reranking."""
from .bm25 import BM25Index
from .embeddings import HashingEmbedder, build_embedder
from .fusion import reciprocal_rank_fusion
from .reranker import LexicalReranker, NoReranker, build_reranker
from .retriever import HybridRetriever, RetrievalConfig
from .vector_index import HAS_FAISS, VectorIndex

__all__ = [
    "BM25Index", "HashingEmbedder", "build_embedder", "reciprocal_rank_fusion", "LexicalReranker",
    "NoReranker", "build_reranker", "HybridRetriever", "RetrievalConfig", "VectorIndex", "HAS_FAISS",
]
