# Chunking Strategies for Scientific Retrieval-Augmented Generation

Authors: Hannah Becker, Luis Ortega, Mei Chen
Year: 2023

## Abstract

How documents are split into chunks strongly affects what a retriever can find. We compare fixed-size token windows, paragraph chunks and sentence-aligned chunks with overlap on QASPER, a question-answering benchmark over full NLP papers. Sentence-aligned chunks of about 200 words with 15% overlap achieve the best answer F1 of 41.7, compared with 36.2 for fixed 512-token windows. Adding section headings to chunks gives a further gain of 2.3 F1.

## 1 Introduction

Scientific papers are long, structured documents. A fixed-size window often cuts a sentence or a results paragraph in half, so the retrieved evidence is incomplete and citations point to fragments. Very small chunks lose context, while very large chunks dilute the embedding with unrelated content.

## 2 Method

We test four strategies: fixed 512-token windows, fixed 256-token windows, paragraph chunks, and sentence-aligned chunks of roughly 200 words with 15% overlap that never cross a section boundary. All strategies use the same hybrid retriever and the same generator. We also test removing the References section before indexing.

## 3 Results

On QASPER, sentence-aligned chunking reaches an answer F1 of 41.7, while fixed 512-token windows reach 36.2 F1 and paragraph chunks reach 39.0 F1. Fixed 256-token windows obtain 37.5 F1. Prepending the paper title and section heading to each chunk raises F1 by 2.3 points. Removing the References section reduces irrelevant retrievals by 18% because bibliographies contain many keyword matches.

| Method | QASPER (F1) |
|---|---|
| Fixed 512 tokens | 36.2 |
| Fixed 256 tokens | 37.5 |
| Paragraph chunks | 39.0 |
| Sentence-aligned chunks | 41.7 |

## 4 Discussion

Chunk boundaries that respect sentences and sections produce evidence that humans can read and verify, which matters for citation-grounded assistants.

## 5 Limitations

QASPER contains only NLP papers; other fields such as clinical medicine use different document structures.

## References

[1] Dasigi et al. A dataset of information-seeking questions and answers anchored in research papers. 2021.

---
Note: synthetic demo paper written for testing Citense; the numbers are illustrative.
