# Sparse Still Matters: Revisiting BM25 for Open-Domain Question Answering

Authors: Maya Lindqvist, Arjun Rao, Tomás Ferreira
Year: 2021

## Abstract

Dense passage retrieval has become the default first stage for open-domain question answering. In this paper we revisit the classic BM25 ranking function and ask when sparse retrieval is still competitive. We evaluate BM25 and DPR on Natural Questions, TriviaQA and the scientific claim-verification benchmark SciFact. We find that DPR clearly wins on in-domain open-domain QA, but BM25 is far more robust under domain shift: on SciFact, BM25 outperforms DPR by more than 30 nDCG@10 points. Our results suggest that sparse and dense retrievers make complementary errors.

## 1 Introduction

Retrieval is the first step of every retrieval-augmented system. If the right passage is not retrieved, no reader or language model can recover the answer. Dense retrievers such as DPR learn embeddings from question-passage pairs, while BM25 scores exact term matches weighted by inverse document frequency. Dense models capture paraphrases, whereas BM25 excels at rare terms such as dataset names, gene symbols and acronyms.

## 2 Experimental Setup

We use the December 2018 Wikipedia dump split into 100-word passages for Natural Questions and TriviaQA. For SciFact we index 5,183 scientific abstracts. The reader is a fixed extractive model so that differences come only from retrieval. We report top-20 recall for retrieval and exact match (EM) for end-to-end QA.

## 3 Results

On Natural Questions, DPR reaches a recall@20 of 78.4, while BM25 reaches 62.9. With the same reader, DPR obtains 41.5 EM on Natural Questions compared with 32.6 EM for BM25. On TriviaQA the gap is smaller: DPR achieves 56.8 EM and BM25 achieves 52.4 EM.

The picture reverses under domain shift. On SciFact, BM25 achieves an nDCG@10 of 66.5, whereas DPR scores only 31.8 nDCG@10. Error analysis shows that DPR fails on queries dominated by technical vocabulary, for example protein names and statistical terms that never appeared in its training data.

| Method | NQ (EM) | TriviaQA (EM) | SciFact (nDCG@10) |
|---|---|---|---|
| BM25 | 32.6 | 52.4 | 66.5 |
| DPR | 41.5 | 56.8 | 31.8 |

## 4 Discussion

We observed that 38% of the questions answered by BM25 but missed by DPR contain a rare named entity. Conversely, DPR wins on questions phrased very differently from the evidence. This complementarity motivates hybrid retrieval that combines both signals.

## 5 Limitations

Our study uses a single extractive reader and does not evaluate generative readers. We also did not tune BM25 parameters per dataset, which may underestimate its performance.

## References

[1] Robertson and Zaragoza. The probabilistic relevance framework: BM25 and beyond. 2009.
[2] Karpukhin et al. Dense passage retrieval for open-domain question answering. 2020.

---
Note: synthetic demo paper written for testing Citense; the numbers are illustrative.
