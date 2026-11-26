# Long Context Is Not Enough: RAG versus 128k-Context Models for Literature Review

Authors: Ethan Moore, Yuki Tanaka, Fatima Zahra
Year: 2025

## Abstract

Language models with 128k-token context windows can read many papers at once. Does this make retrieval unnecessary? We compare long-context prompting with retrieval-augmented generation on QASPER and HotpotQA using Llama 3.1 8B. RAG reaches 44.9 F1 on QASPER versus 39.4 F1 for long-context prompting, while costing about nine times fewer input tokens. Long-context models suffer from the lost-in-the-middle effect when the relevant passage sits in the centre of the prompt.

## 1 Introduction

Feeding whole papers to a model is attractive because nothing can be missed by the retriever. However, attention over very long inputs is diluted, inference cost grows with input length, and answers are harder to attribute to a specific page.

## 2 Method

For long-context prompting we concatenate all candidate papers up to 120k tokens. For RAG we use a hybrid retriever with cross-encoder reranking and pass the top six chunks. Both settings use Llama 3.1 8B with identical instructions to cite sources.

## 3 Results

On QASPER, RAG obtains 44.9 F1 and long-context prompting obtains 39.4 F1. On HotpotQA, RAG reaches 44.0 EM compared with 40.2 EM for long-context prompting. When the gold passage is placed in the middle third of the long prompt, long-context accuracy drops by 7.5 points. RAG uses on average 3,100 input tokens per question versus 28,000 for long-context prompting.

| Method | QASPER (F1) | HotpotQA (EM) |
|---|---|---|
| Long-context prompting | 39.4 | 40.2 |
| RAG | 44.9 | 44.0 |

Citations produced by RAG pointed to the correct page 87% of the time, versus 54% for long-context prompting.

## 4 Limitations

We tested one model family. Future long-context models with better positional robustness may narrow the gap.

## References

[1] Liu et al. Lost in the middle: How language models use long contexts. 2023.

---
Note: synthetic demo paper written for testing Citense; the numbers are illustrative.
