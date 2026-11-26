# Domain-Adapted Hybrid Retrieval for Biomedical Question Answering

Authors: Grace Liu, Samuel Adeyemi, Clara Weiss
Year: 2024

## Abstract

Biomedical questions contain dense terminology such as gene names, drug names and trial acronyms. We study retrieval-augmented question answering on PubMedQA and BioASQ with sparse, dense and hybrid retrievers. A hybrid retriever with reciprocal rank fusion reaches 73.9 accuracy on PubMedQA, and adding a cross-encoder reranker raises accuracy to 76.8. General-domain dense retrievers alone underperform BM25 on rare entities.

## 1 Introduction

Clinicians and researchers need answers grounded in the literature. General-purpose embedding models are trained mostly on web text and often fail to match rare biomedical entities, which makes lexical signals especially valuable in this domain.

## 2 Method

We index 210,000 PubMed abstracts. We compare BM25, Contriever, a hybrid of the two fused with reciprocal rank fusion (HyRAG-style), and the hybrid followed by a cross-encoder reranker. The generator is Llama 3 8B prompted to answer yes, no or maybe with citations.

## 3 Results

On PubMedQA, BM25 achieves 68.2 accuracy and Contriever achieves 70.5 accuracy. HyRAG reaches 73.9 accuracy, and HyRAG + cross-encoder reaches 76.8 accuracy. On BioASQ, HyRAG + cross-encoder obtains an accuracy of 71.4, compared with 66.0 accuracy for BM25.

| Method | PubMedQA (accuracy) | BioASQ (accuracy) |
|---|---|---|
| BM25 | 68.2 | 66.0 |
| Contriever | 70.5 | 65.1 |
| HyRAG | 73.9 | 69.3 |
| HyRAG + cross-encoder | 76.8 | 71.4 |

Errors of the dense retriever concentrated on questions mentioning gene symbols; 61% of these were answered correctly once BM25 results were fused in.

## 4 Limitations

PubMedQA answers are short labels, so our accuracy numbers do not capture explanation quality. We did not test retrievers pre-trained on biomedical text.

## References

[1] Jin et al. PubMedQA: A dataset for biomedical research question answering. 2019.

---
Note: synthetic demo paper written for testing Citense; the numbers are illustrative.
