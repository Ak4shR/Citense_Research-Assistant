"""Library insights: TF-IDF topic modelling, K-means paper clustering, a 2-D paper map, and trends.

* **Topic modelling** - TF-IDF vectors of every chunk, factorised with NMF (non-negative matrix
  factorisation). Each topic is a weighted list of terms; each paper's topic mix is the average
  of its chunks. Fitting on chunks (not whole papers) keeps it meaningful for small libraries.
* **Clustering** - each paper becomes the mean of its chunk embeddings; K-means groups similar
  papers. ``k`` is chosen automatically by the best silhouette score (cosine distance).
* **Paper map** - PCA projects paper embeddings to 2-D for a scatter plot.
* **Trends** - how often key terms and topics appear per publication year, with a linear-
  regression slope to surface rising and declining terms.
"""
from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

import numpy as np
import pandas as pd

from ..ingest.text_utils import STOPWORDS

if TYPE_CHECKING:  # pragma: no cover
    from ..service import Citense

log = logging.getLogger(__name__)

EXTRA_STOPWORDS = {
    "et", "al", "fig", "figure", "table", "section", "paper", "papers", "work", "propose", "proposed", "results",
    "result", "method", "methods", "approach", "approaches", "using", "use", "used", "show", "shows", "shown",
    "study", "studies", "based", "also", "however", "thus", "can", "may", "one", "two", "three", "new", "first",
    "note", "synthetic", "demo", "illustrative", "numbers", "citense", "testing", "written", "year", "authors",
    "abstract", "introduction", "conclusion", "limitations", "references", "compared", "respectively", "set",
}


@dataclass
class Topic:
    topic_id: int
    terms: list[str]
    weights: list[float]
    n_papers: int = 0

    @property
    def label(self) -> str:
        return " · ".join(self.terms[:3])


@dataclass
class Insights:
    n_papers: int = 0
    n_chunks: int = 0
    topics: list[Topic] = field(default_factory=list)
    doc_topics: pd.DataFrame = field(default_factory=pd.DataFrame)
    clusters: pd.DataFrame = field(default_factory=pd.DataFrame)
    n_clusters: int = 0
    silhouette: float = float("nan")
    keyword_trends: pd.DataFrame = field(default_factory=pd.DataFrame)
    topic_trends: pd.DataFrame = field(default_factory=pd.DataFrame)
    rising_terms: list[str] = field(default_factory=list)
    declining_terms: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _clean(text: str) -> str:
    text = re.sub(r"\|", " ", text)
    text = re.sub(r"\b\d+(?:\.\d+)?\b", " ", text)  # numbers are not topics
    return text


def _vectorizer(n_docs: int):
    from sklearn.feature_extraction.text import TfidfVectorizer

    stop = sorted(set(STOPWORDS) | EXTRA_STOPWORDS)
    return TfidfVectorizer(
        stop_words=stop, ngram_range=(1, 2), sublinear_tf=True, token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z\-]{2,}\b",
        min_df=1 if n_docs < 20 else 2, max_df=0.9 if n_docs >= 10 else 1.0, max_features=5000,
    )


def auto_n_topics(n_papers: int, n_chunks: int) -> int:
    return int(max(2, min(8, round(math.sqrt(max(n_papers, 1)) + 1), max(2, n_chunks // 4))))


def topic_model(chunk_texts: list[str], chunk_doc_ids: list[str], n_topics: int = 0, top_terms: int = 10):
    """Return (topics, doc_topic_matrix as {doc_id: weights}) using TF-IDF + NMF."""
    from sklearn.decomposition import NMF

    if len(chunk_texts) < 2:
        return [], {}
    vec = _vectorizer(len(chunk_texts))
    try:
        X = vec.fit_transform([_clean(t) for t in chunk_texts])
    except ValueError:  # empty vocabulary
        return [], {}
    n_docs = len(set(chunk_doc_ids))
    k = n_topics or auto_n_topics(n_docs, len(chunk_texts))
    k = max(1, min(k, X.shape[0] - 1, X.shape[1]))
    nmf = NMF(n_components=k, init="nndsvda", random_state=0, max_iter=600)
    W = nmf.fit_transform(X)
    H = nmf.components_
    terms = np.array(vec.get_feature_names_out())
    topics = []
    for t in range(k):
        order = np.argsort(-H[t])[:top_terms]
        topics.append(Topic(topic_id=t, terms=terms[order].tolist(),
                            weights=[round(float(w), 4) for w in H[t][order]]))
    doc_weights: dict[str, np.ndarray] = {}
    counts: dict[str, int] = {}
    for d, row in zip(chunk_doc_ids, W):
        doc_weights[d] = doc_weights.get(d, np.zeros(k)) + row
        counts[d] = counts.get(d, 0) + 1
    out = {}
    for d, w in doc_weights.items():
        w = w / counts[d]
        s = w.sum()
        out[d] = w / s if s > 0 else w
    for t in topics:
        t.n_papers = sum(1 for w in out.values() if int(np.argmax(w)) == t.topic_id)
    return topics, out


def cluster_papers(doc_ids: list[str], vectors: np.ndarray, max_k: int = 8, seed: int = 0):
    """K-means with k chosen by silhouette; returns (labels, k, silhouette, 2-D coordinates)."""
    from sklearn.cluster import KMeans
    from sklearn.decomposition import PCA
    from sklearn.metrics import silhouette_score

    n = len(doc_ids)
    if n == 0:
        return np.array([], dtype=int), 0, float("nan"), np.zeros((0, 2))
    X = vectors / np.clip(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12, None)
    if n < 2:
        coords = np.zeros((n, 2))
    else:
        coords = PCA(n_components=2, random_state=seed).fit_transform(X)
    if n < 4:
        return np.zeros(n, dtype=int), 1, float("nan"), coords
    best = (None, 1, -1.0)
    for k in range(2, min(max_k, n - 1) + 1):
        km = KMeans(n_clusters=k, n_init=10, random_state=seed).fit(X)
        if len(set(km.labels_)) < 2:
            continue
        sc = float(silhouette_score(X, km.labels_, metric="cosine"))
        if sc > best[2] + 1e-9:
            best = (km.labels_, k, sc)
    if best[0] is None:
        return np.zeros(n, dtype=int), 1, float("nan"), coords
    return np.asarray(best[0]), best[1], best[2], coords


def keyword_trends(doc_texts: dict[str, str], doc_years: dict[str, int], top_n: int = 10):
    """Share of papers per year mentioning each top term, plus regression slopes."""
    from scipy import stats

    docs = [d for d in doc_texts if doc_years.get(d)]
    if len(docs) < 2 or len({doc_years[d] for d in docs}) < 2:
        return pd.DataFrame(columns=["year", "term", "share"]), [], []
    vec = _vectorizer(len(docs))
    try:
        X = vec.fit_transform([_clean(doc_texts[d]) for d in docs])
    except ValueError:
        return pd.DataFrame(columns=["year", "term", "share"]), [], []
    terms = np.array(vec.get_feature_names_out())
    top = terms[np.argsort(-np.asarray(X.sum(axis=0)).ravel())[: max(top_n * 3, top_n)]]
    years = np.array([doc_years[d] for d in docs])
    rows, slopes = [], {}
    present = (X > 0).toarray()
    term_index = {t: i for i, t in enumerate(terms)}
    for term in top:
        col = present[:, term_index[term]]
        per_year = pd.Series(col, index=years).groupby(level=0).mean()
        for y, share in per_year.items():
            rows.append({"year": int(y), "term": str(term), "share": float(share)})
        if per_year.size >= 2:
            slopes[str(term)] = float(stats.linregress(per_year.index.astype(float), per_year.values).slope)
    df = pd.DataFrame(rows)
    rising = [t for t, s in sorted(slopes.items(), key=lambda kv: -kv[1]) if s > 0][:top_n]
    declining = [t for t, s in sorted(slopes.items(), key=lambda kv: kv[1]) if s < 0][:top_n]
    keep = set(rising[: top_n // 2 + 1]) | set(declining[: top_n // 2]) | set(map(str, top[:top_n]))
    return df[df["term"].isin(keep)].reset_index(drop=True), rising, declining


def compute_insights(app: "Citense", n_topics: int = 0) -> Insights:
    docs = app.documents()  # only what this visitor can see
    allowed = {d.doc_id for d in docs}
    chunks = [c for c in app.db.list_chunks() if c.doc_id in allowed]
    ins = Insights(n_papers=len(docs), n_chunks=len(chunks))
    if not docs or not chunks:
        ins.warnings.append("Add papers to see insights.")
        return ins
    try:
        import sklearn  # noqa: F401
    except ImportError:
        ins.warnings.append("Install scikit-learn for topic modelling and clustering: pip install scikit-learn")
        return ins
    meta = {d.doc_id: d for d in docs}
    texts = [c.text for c in chunks]
    doc_ids = [c.doc_id for c in chunks]

    # topics
    topics, doc_topic = topic_model(texts, doc_ids, n_topics)
    ins.topics = topics
    if doc_topic:
        rows = []
        for d, w in doc_topic.items():
            row = {"doc_id": d, "title": meta[d].title if d in meta else d, "year": meta[d].year if d in meta else None,
                   "dominant_topic": int(np.argmax(w))}
            row.update({f"topic_{i + 1}": round(float(x), 4) for i, x in enumerate(w)})
            rows.append(row)
        ins.doc_topics = pd.DataFrame(rows)
        dated = ins.doc_topics.dropna(subset=["year"])
        if not dated.empty and dated["year"].nunique() >= 2:
            cols = [c for c in dated.columns if c.startswith("topic_")]
            ins.topic_trends = dated.groupby("year")[cols].mean().reset_index()

    # clusters (mean chunk embedding per paper)
    ids, mat = app.db.load_embeddings(app.embedder.name)
    if len(ids):
        by_doc: dict[str, list[np.ndarray]] = {}
        chunk_doc = {c.chunk_id: c.doc_id for c in chunks}
        for cid, v in zip(ids, mat):
            if cid in chunk_doc:
                by_doc.setdefault(chunk_doc[cid], []).append(v)
        order = [d.doc_id for d in docs if d.doc_id in by_doc]
        vecs = np.vstack([np.mean(by_doc[d], axis=0) for d in order]) if order else np.zeros((0, 1))
        labels, k, sil, coords = cluster_papers(order, vecs)
        ins.n_clusters, ins.silhouette = k, sil
        rows = []
        for i, d in enumerate(order):
            rows.append({"doc_id": d, "title": meta[d].title, "year": meta[d].year, "cluster": int(labels[i]) + 1,
                         "x": float(coords[i, 0]), "y": float(coords[i, 1]),
                         "topic": (topics[int(np.argmax(doc_topic[d]))].label if doc_topic.get(d) is not None
                                   and topics else "")})
        ins.clusters = pd.DataFrame(rows)
        # name each cluster by its most common topic
        if not ins.clusters.empty:
            names = ins.clusters.groupby("cluster")["topic"].agg(lambda s: s.mode().iat[0] if len(s.mode()) else "")
            ins.clusters["cluster_label"] = ins.clusters["cluster"].map(
                lambda c: f"Cluster {c}" + (f": {names[c]}" if names.get(c) else ""))

    # keyword trends (per paper text)
    doc_text: dict[str, str] = {}
    for c in chunks:
        doc_text[c.doc_id] = doc_text.get(c.doc_id, "") + " " + c.text
    years = {d.doc_id: d.year for d in docs if d.year}
    ins.keyword_trends, ins.rising_terms, ins.declining_terms = keyword_trends(doc_text, years)
    if len(years) < len(docs):
        ins.warnings.append(f"{len(docs) - len(years)} paper(s) have no year and are excluded from trends.")
    return ins
