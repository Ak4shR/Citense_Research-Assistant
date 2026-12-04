# Citense evaluation on real papers

Corpus: 28 arXiv papers, 1674 passages. Questions: 60 LLM-written, paraphrased questions, each labelled with the one passage it came from. LLM: cloudflare/@cf/meta/llama-3.3-70b-instruct-fp8-fast → groq/openai/gpt-oss-120b → gemini/gemini-3.8-flash.

## Retrieval (passage level)

| Config | Passage hit@1 | Passage hit@5 | MRR@10 | nDCG@10 | Paper hit@5 | Latency ms |
|---|---|---|---|---|---|---|
| BM25 only | 0.633 | 0.900 | 0.737 | 0.782 | 0.967 | 0 |
| Dense only (bge-small + FAISS) | 0.283 | 0.567 | 0.404 | 0.464 | 0.817 | 14 |
| Hybrid (BM25 + dense, RRF) | 0.500 | 0.750 | 0.602 | 0.661 | 0.933 | 13 |
| Hybrid + cross-encoder rerank | 0.650 | 0.833 | 0.736 | 0.776 | 0.950 | 897 |
| Hybrid + rerank + rewriting + HyDE | 0.650 | 0.833 | 0.735 | 0.774 | 0.950 | 962 |

Paired bootstrap (5,000 resamples), difference and 95% CI:

- rerank_vs_dense (passage_hit@5): +0.267 [+0.133, +0.400]
- rerank_vs_dense (passage_mrr@10): +0.332 [+0.218, +0.443]
- hybrid_vs_dense (passage_hit@5): +0.183 [+0.083, +0.300]
- rerank_vs_hybrid (passage_hit@5): +0.083 [-0.033, +0.200]
- transforms_vs_rerank (passage_hit@5): +0.000 [+0.000, +0.000]

## Answers

| System | Grounded sentences | Unsupported numbers | Refused (answerable) | Refused (out-of-corpus) |
|---|---|---|---|---|
| LLM only | 0.073 | 0.158 | 0.000 | 0.000 |
| RAG (no verification) | 0.735 | 0.000 | 0.025 | 1.000 |
| RAG + verification | 0.806 | 0.000 | 0.100 | 1.000 |

RAG + verification: mean faithfulness 0.9167, cites the correct paper 0.9167, median latency 4.43 s.
- verified_vs_llm_only (grounded rate): +0.732 [+0.602, +0.852]
