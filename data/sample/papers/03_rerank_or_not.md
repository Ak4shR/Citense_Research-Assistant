# Rerank or Not? Cross-Encoder Reranking for Retrieval-Augmented Generation

Authors: Sofia Marchetti, Kwame Mensah
Year: 2023

## Abstract

Cross-encoders jointly encode a query and a passage and are known to be strong rerankers, but their effect on retrieval-augmented generation (RAG) is less studied. We add a MiniLM cross-encoder on top of a hybrid retriever and measure answer accuracy, faithfulness and latency. Reranking the top 20 candidates improves exact match on Natural Questions from 45.8 to 48.2 and raises answer faithfulness from 72.4 to 81.5, at a cost of about 120 ms per query on a CPU.

## 1 Introduction

Language models tend to copy from whatever context they receive. When irrelevant passages appear in the prompt, the model either ignores them or, worse, blends them into the answer. We hypothesise that better ranking of the context therefore improves not only accuracy but also faithfulness, defined as the share of answer statements supported by the provided sources.

## 2 Method

We start from the HyRAG hybrid retriever, which fuses BM25 and dense results with reciprocal rank fusion. The top 20 fused passages are scored by a cross-encoder (ms-marco-MiniLM-L-6), and the six highest-scoring passages are given to a Llama 3 8B generator. Faithfulness is judged by three annotators on 300 answers.

## 3 Results

With reranking, HyRAG with cross-encoder obtains 48.2 EM on Natural Questions and 42.3 EM on HotpotQA. On SciFact the reranked system achieves an nDCG@10 of 74.6. Answer faithfulness rises from 72.4 without reranking to 81.5 with reranking.

| Method | NQ (EM) | HotpotQA (EM) | SciFact (nDCG@10) | Faithfulness |
|---|---|---|---|---|
| HyRAG | 45.8 | 38.9 | 70.2 | 72.4 |
| HyRAG + cross-encoder | 48.2 | 42.3 | 74.6 | 81.5 |

The gains are largest for multi-hop questions, where the first-stage ranking often places the second supporting passage below position ten. Reranking more than 30 candidates gives no further benefit but increases latency linearly.

## 4 Discussion

Reranking is a cheap way to improve grounding: the median added latency is 120 ms on a laptop CPU for 20 candidates, which is small compared with generation time.

## 5 Limitations

Annotation covered only 300 answers. We evaluated a single cross-encoder; larger rerankers may change the trade-off.

## References

[1] Nogueira and Cho. Passage re-ranking with BERT. 2019.

---
Note: synthetic demo paper written for testing Citense; the numbers are illustrative.
