# Citense offline baseline

Application revision `a3a173740aa8c725c821230ae5f66abd616e6f9f`. Hash embeddings, lexical reranking and quote mode.
See [measurement definitions](../README.md) for limitations. Scores are offline proxies.

| Metric | Score | 95% interval | n |
|---|---:|---:|---:|
| Recall@5 | 51.1% | 37.8% – 65.6% | 45 |
| Recall@6 | 57.8% | 43.3% – 72.2% | 45 |
| MRR@6 | 35.3% | 24.0% – 47.0% | 45 |
| Answer correctness | 42.2% | 29.0% – 56.7% | 45 |
| Over-refusal | 4.4% | 1.2% – 14.8% | 45 |
| Correct refusal | 0.0% | 0.0% – 27.8% | 10 |
| Citation precision | 90.3% | 85.2% – 94.8% | 207 |
| Faithfulness | 90.3% | 85.1% – 95.0% | 207 |
| Retrieval consistency | 5.6% | 2.2% – 10.0% | 15 |
| Answer consistency | 5.6% | 2.2% – 10.0% | 15 |
| Follow-up recall@5 | 20.0% | 7.0% – 45.2% | 15 |
| Follow-up correctness | 6.7% | 1.2% – 29.8% | 15 |
| Report citation relevance | 54.1% | 45.9% – 63.4% | 122 |
| Router accuracy | 23.1% | 13.7% – 36.1% | 52 |
| Paper questions sent away | 0.0% | 0.0% – 24.3% | 12 |

## Core answerable questions

| Group | n | Recall@5 | Correct |
|---|---:|---:|---:|
| easy | 15 | 40.0% | 53.3% |
| hard | 20 | 75.0% | 50.0% |
| multi | 5 | 20.0% | 0.0% |
| vague | 5 | 20.0% | 20.0% |

## Report citation relevance

35 of 35 sections contained citations.

| Section | Relevance matches | Cited |
|---|---:|---:|
| Summary | 10 | 18 |
| Research problem | 10 | 14 |
| Key contributions | 8 | 19 |
| Method & architecture | 7 | 17 |
| Data & experimental setup | 14 | 18 |
| Key results | 13 | 17 |
| Limitations & future work | 4 | 19 |

## Intent confusion

| Expected / observed | general | help | library | paper | rejected | small_talk | unclear |
|---|---:|---:|---:|---:|---:|---:|---:|
| general | 0 | 0 | 0 | 8 | 0 | 0 | 0 |
| help | 0 | 0 | 0 | 8 | 0 | 0 | 0 |
| library | 0 | 0 | 0 | 8 | 0 | 0 | 0 |
| paper | 0 | 0 | 0 | 12 | 0 | 0 | 0 |
| small_talk | 0 | 0 | 0 | 7 | 1 | 0 | 0 |
| unclear | 0 | 0 | 0 | 6 | 2 | 0 | 0 |

## Release checks

| Case | Result |
|---|---|
| C1 | BLOCKED |
| C2 | BLOCKED |
| C3 | BLOCKED |
| H1 | BLOCKED |
| H2 | BLOCKED |
| H3 | BLOCKED |

## Offline timing

| Core stage | p50 ms | p95 ms |
|---|---:|---:|
| ms | 20.725 | 60.702 |
| rewrite_ms | 0.006 | 0.007 |

Observed Ask model calls in measured cases were 0.
Core rewrite model calls were 0. No hosted models were called.
