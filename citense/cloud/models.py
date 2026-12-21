"""Hosted search models on Cloudflare Workers AI: text embeddings (bge-base-en-v1.5, 768-d) and a cross-encoder
reranker (bge-reranker-base). Both run on Cloudflare, so the serverless API stays small - no PyTorch, no model files.
"""
from __future__ import annotations

import logging
import math
import time
from typing import Optional, Sequence

import numpy as np
import requests

from ..observability import calls

log = logging.getLogger(__name__)

EMBED_MODEL = "@cf/baai/bge-base-en-v1.5"
RERANK_MODEL = "@cf/baai/bge-reranker-base"
EMBED_DIM = 768


class ModelError(RuntimeError):
    pass


class CloudflareModels:
    def __init__(self, account_id: str, token: str, embed_model: str = EMBED_MODEL, rerank_model: str = RERANK_MODEL,
                 timeout: float = 60.0, session: Optional[requests.Session] = None, max_retries: int = 3):
        self.account_id, self.token = (account_id or "").strip(), (token or "").strip()
        self.embed_model, self.rerank_model = embed_model, rerank_model
        self.timeout, self.max_retries = timeout, max_retries
        self.http = session or requests.Session()
        self.name = f"cf/{embed_model.rsplit('/', 1)[-1]}"
        self.dim = EMBED_DIM

    @property
    def available(self) -> bool:
        return bool(self.account_id and self.token)

    def _run(self, model: str, payload: dict) -> dict:
        role = "embedding" if model == self.embed_model else "rerank"
        with calls.call("Cloudflare Workers AI", model, role):
            return self._request(model, payload)

    def _request(self, model, payload):
        if not self.available:
            raise ModelError("Cloudflare Workers AI is not configured")
        url = f"https://api.cloudflare.com/client/v4/accounts/{self.account_id}/ai/run/{model}"
        last = ""
        for attempt in range(self.max_retries + 1):
            try:
                r = self.http.post(url, json=payload, timeout=self.timeout,
                                   headers={"Authorization": f"Bearer {self.token}"})
            except requests.RequestException as e:
                calls.failure(0)
                last = type(e).__name__
            else:
                if r.status_code == 200:
                    body = r.json()
                    if body.get("success", True) is False:
                        raise ModelError(f"Cloudflare error: {body.get('errors')}")
                    return body.get("result", body)
                calls.failure(r.status_code)
                last = f"HTTP {r.status_code}"
                if r.status_code in (401, 403):
                    raise ModelError("Cloudflare rejected the API token (check CLOUDFLARE_API_TOKEN)")
                if r.status_code not in (408, 429, 500, 502, 503, 504):
                    raise ModelError(f"Cloudflare {last}: {r.text[:200]}")
            if attempt < self.max_retries:
                calls.backoff(time.sleep, min(8.0, 0.8 * 2 ** attempt))
        raise ModelError(f"Cloudflare Workers AI unavailable ({last})")

    # ------------------------------------------------------------------ embeddings
    def embed(self, texts: Sequence[str], batch_size: int = 48) -> np.ndarray:
        """L2-normalised embeddings, shape (n, 768)."""
        texts = [(t or " ")[:6000] for t in texts]
        out: list[list[float]] = []
        for i in range(0, len(texts), batch_size):
            res = self._run(self.embed_model, {"text": texts[i:i + batch_size]})
            data = res.get("data") or []
            if len(data) != len(texts[i:i + batch_size]):
                raise ModelError("Cloudflare returned the wrong number of embeddings")
            out.extend(data)
        if not out:
            return np.zeros((0, self.dim), dtype=np.float32)
        mat = np.asarray(out, dtype=np.float32)
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        return mat / np.where(norms == 0, 1, norms)

    def embed_one(self, text: str) -> np.ndarray:
        return self.embed([text])[0]

    # ------------------------------------------------------------------ reranking
    def rerank(self, query: str, passages: Sequence[str]) -> list[float]:
        """Relevance in [0, 1] for each passage (same order as given)."""
        if not passages:
            return []
        res = self._run(self.rerank_model, {"query": query[:2000],
                                            "contexts": [{"text": (p or " ")[:4000]} for p in passages],
                                            "top_k": len(passages)})
        items = res.get("response") if isinstance(res, dict) else res
        scores = [0.0] * len(passages)
        for item in items or []:
            idx = int(item.get("id", -1))
            if 0 <= idx < len(passages):
                s = float(item.get("score", 0.0))
                scores[idx] = s if 0.0 <= s <= 1.0 else 1.0 / (1.0 + math.exp(-s))  # logits -> probability
        return scores
