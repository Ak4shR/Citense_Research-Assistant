# CiteCheck: Measuring Citation Faithfulness in LLM Research Assistants

Authors: Oliver Grant, Aisha Bello, Rafael Souza
Year: 2024

## Abstract

LLM research assistants increasingly attach citations to their answers, but a citation is only useful if the cited source actually supports the claim. We introduce CiteCheck, a benchmark of 1,200 annotated answers about scientific papers, and an automatic claim-level support metric. We find that Llama 3 8B reaches a citation precision of 76.4, while GPT-4 reaches 88.1. A simple lexical support check correlates with human judgments at r = 0.71, making it a practical guardrail for local deployments.

## 1 Introduction

A hallucinated citation is more dangerous than an uncited claim because it lends false authority. Citation precision measures the share of citations whose source supports the attached statement; citation recall measures the share of statements that carry a supporting citation.

## 2 Method

Annotators labelled each answer sentence as supported, partially supported or unsupported by its cited passage. Our automatic metric splits answers into sentences, removes citation markers, and computes the share of content words and numbers in the sentence that also occur in the cited passage. Numbers receive double weight because invented statistics are the most harmful error. A sentence is considered supported when the score exceeds 0.35.

## 3 Results

Llama 3 8B obtains a citation precision of 76.4 on CiteCheck, compared with 88.1 for GPT-4 and 70.9 for Mistral 7B. Citation recall is 69.8 for Llama 3 8B. The lexical support check reaches an agreement of 0.71 correlation with human labels, and flagging answers with support below 0.6 catches 83% of answers containing an unsupported numeric claim.

| Method | CiteCheck (precision) | CiteCheck (recall) |
|---|---|---|
| Mistral 7B | 70.9 | 64.2 |
| Llama 3 8B | 76.4 | 69.8 |
| GPT-4 | 88.1 | 84.5 |

Instructing the model to copy numbers verbatim and to answer "insufficient evidence" when sources are silent reduced unsupported numeric claims by 41%.

## 4 Limitations

The lexical metric cannot detect paraphrased contradictions, such as a claim that negates its source. Annotation was limited to English computer science papers.

## References

[1] Gao et al. Enabling large language models to generate text with citations. 2023.

---
Note: synthetic demo paper written for testing Citense; the numbers are illustrative.
