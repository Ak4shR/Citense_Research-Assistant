# HyRAG: Hybrid Sparse-Dense Retrieval with Reciprocal Rank Fusion

Authors: Lena Okafor, Daniel Kim, Priya Natarajan
Year: 2022

## Abstract

We propose HyRAG, a simple hybrid retriever that merges BM25 and dense retrieval results with reciprocal rank fusion (RRF). HyRAG requires no score calibration and no additional training. Across Natural Questions, HotpotQA and SciFact, HyRAG improves both retrieval recall and end-to-end answer accuracy over either retriever alone. On Natural Questions, HyRAG reaches 45.8 EM, a gain of 4.3 points over DPR.

## 1 Introduction

Sparse and dense retrievers fail on different queries. Prior work combined them with a weighted sum of normalised scores, which requires careful tuning because BM25 scores are unbounded while cosine similarities lie between -1 and 1. Reciprocal rank fusion avoids this problem by combining ranks instead of scores: each document receives the sum of 1/(k + rank) over retrievers, with k = 60.

## 2 Method

HyRAG retrieves the top 50 passages from BM25 and the top 50 from a dense bi-encoder, fuses the two ranked lists with RRF, and passes the top 20 fused passages to the generator. We also prepend the document title and section heading to every passage before indexing, which we call contextual chunk headers.

## 3 Experiments

We evaluate on Natural Questions and HotpotQA with exact match, and on SciFact with nDCG@10. Baselines are BM25, DPR and Contriever.

## 4 Results

On Natural Questions, HyRAG reaches 45.8 EM, compared with 41.5 EM for DPR and 32.6 EM for BM25. Retrieval recall@20 on Natural Questions improves to 84.1 for HyRAG. On HotpotQA, HyRAG obtains 38.9 EM while Contriever obtains 35.2 EM. On SciFact, HyRAG achieves an nDCG@10 of 70.2, recovering the robustness of BM25 while keeping the semantic matching of dense retrieval.

| Method | NQ (EM) | HotpotQA (EM) | SciFact (nDCG@10) |
|---|---|---|---|
| BM25 | 32.6 | 30.1 | 66.5 |
| DPR | 41.5 | 34.0 | 31.8 |
| Contriever | 40.3 | 35.2 | 64.9 |
| HyRAG | 45.8 | 38.9 | 70.2 |

Contextual chunk headers add 1.6 EM on Natural Questions. Varying the RRF constant between 20 and 100 changes EM by less than 0.5 points, showing that the method is insensitive to this hyperparameter.

## 5 Limitations

HyRAG doubles first-stage retrieval cost because two indexes must be queried. We did not study multilingual corpora.

## References

[1] Cormack, Clarke and Buettcher. Reciprocal rank fusion outperforms Condorcet and individual rank learning methods. 2009.

---
Note: synthetic demo paper written for testing Citense; the numbers are illustrative.
