# Local test record

Python 3.12 with disposable PostgreSQL. Coverage includes all statements in citense and api.

| Module | Lines | Missed | Covered |
|---|---:|---:|---:|
| api/index.py | 234 | 18 | 92.3% |
| citense/__init__.py | 2 | 0 | 100.0% |
| citense/__main__.py | 2 | 2 | 0.0% |
| citense/agents/__init__.py | 3 | 0 | 100.0% |
| citense/agents/events.py | 27 | 0 | 100.0% |
| citense/agents/graph.py | 57 | 1 | 98.2% |
| citense/agents/paper_intel.py | 484 | 24 | 95.0% |
| citense/agents/review.py | 254 | 7 | 97.2% |
| citense/analysis/__init__.py | 3 | 0 | 100.0% |
| citense/analysis/compare.py | 73 | 5 | 93.2% |
| citense/analysis/compare_insights.py | 152 | 3 | 98.0% |
| citense/analysis/insights.py | 184 | 11 | 94.0% |
| citense/analysis/stats.py | 140 | 10 | 92.9% |
| citense/cli.py | 316 | 74 | 76.6% |
| citense/cloud/__init__.py | 0 | 0 | 100.0% |
| citense/cloud/cite.py | 127 | 52 | 59.1% |
| citense/cloud/discovery.py | 160 | 24 | 85.0% |
| citense/cloud/judge.py | 103 | 2 | 98.1% |
| citense/cloud/models.py | 75 | 9 | 88.0% |
| citense/cloud/references.py | 31 | 3 | 90.3% |
| citense/cloud/retriever.py | 94 | 20 | 78.7% |
| citense/cloud/routing.py | 91 | 22 | 75.8% |
| citense/cloud/service.py | 795 | 160 | 79.9% |
| citense/cloud/store.py | 116 | 25 | 78.4% |
| citense/cloud/supabase.py | 131 | 28 | 78.6% |
| citense/config.py | 162 | 5 | 96.9% |
| citense/envfile.py | 39 | 3 | 92.3% |
| citense/evaluation/__init__.py | 3 | 0 | 100.0% |
| citense/evaluation/metrics.py | 64 | 1 | 98.4% |
| citense/evaluation/ragas_adapter.py | 42 | 29 | 31.0% |
| citense/evaluation/runner.py | 185 | 18 | 90.3% |
| citense/extraction/__init__.py | 3 | 0 | 100.0% |
| citense/extraction/extractor.py | 117 | 2 | 98.3% |
| citense/extraction/heuristics.py | 161 | 11 | 93.2% |
| citense/ingest/__init__.py | 0 | 0 | 100.0% |
| citense/ingest/arxiv_client.py | 100 | 13 | 87.0% |
| citense/ingest/chunker.py | 114 | 2 | 98.2% |
| citense/ingest/loaders.py | 131 | 10 | 92.4% |
| citense/ingest/text_utils.py | 60 | 0 | 100.0% |
| citense/integrations/__init__.py | 0 | 0 | 100.0% |
| citense/integrations/langchain_adapter.py | 16 | 0 | 100.0% |
| citense/limits.py | 142 | 5 | 96.5% |
| citense/llm/__init__.py | 2 | 0 | 100.0% |
| citense/llm/clients.py | 257 | 16 | 93.8% |
| citense/observability/__init__.py | 2 | 0 | 100.0% |
| citense/observability/tracing.py | 104 | 11 | 89.4% |
| citense/rag/__init__.py | 3 | 0 | 100.0% |
| citense/rag/guardrails.py | 283 | 6 | 97.9% |
| citense/rag/lc_chain.py | 65 | 17 | 73.8% |
| citense/rag/pipeline.py | 197 | 7 | 96.4% |
| citense/rag/prompts.py | 19 | 0 | 100.0% |
| citense/rag/query_transform.py | 61 | 1 | 98.4% |
| citense/rag/verification.py | 97 | 2 | 97.9% |
| citense/retrieval/__init__.py | 7 | 0 | 100.0% |
| citense/retrieval/bm25.py | 54 | 2 | 96.3% |
| citense/retrieval/embeddings.py | 72 | 0 | 100.0% |
| citense/retrieval/fusion.py | 11 | 0 | 100.0% |
| citense/retrieval/reranker.py | 51 | 1 | 98.0% |
| citense/retrieval/retriever.py | 191 | 2 | 99.0% |
| citense/retrieval/vector_index.py | 45 | 2 | 95.6% |
| citense/schemas.py | 250 | 1 | 99.6% |
| citense/service.py | 442 | 32 | 92.8% |
| citense/store/__init__.py | 2 | 0 | 100.0% |
| citense/store/database.py | 277 | 15 | 94.6% |
| Total | 7485 | 714 | 90.5% |

## Selected test output

The production web build used the local fake stack. Auth, storage, PDF ingestion, model responses and failures were isolated from production.

~~~text
669 passed in 20.85s
20 passed in 0.27s
> eslint src
> next typegen && tsc --noEmit
Test Files  10 passed (10)
Tests  24 passed (24)
✓   1 [desktop] › e2e/app.spec.ts:28:1 › landing page explains the product and its citation example works (711ms)
✓   2 [desktop] › e2e/app.spec.ts:36:1 › a guest gets a first project and the shared demo library (926ms)
✓   3 [desktop] › e2e/app.spec.ts:43:1 › asking the demo library streams a cited, checked answer (943ms)
✓   4 [desktop] › e2e/app.spec.ts:73:1 › a paper report cites passages that light up in the PDF (1.7s)
✓   5 [desktop] › e2e/app.spec.ts:89:1 › uploading a PDF to your own project makes it searchable (982ms)
✓   6 [desktop] › e2e/app.spec.ts:103:1 › comparing demo papers shows the side-by-side table and similarity (2.0s)
✓   7 [desktop] › e2e/app.spec.ts:120:1 › finding papers on Semantic Scholar and adding one @mobile (796ms)
✓   8 [desktop] › e2e/app.spec.ts:133:1 › signed-out visitors are sent to sign in @mobile (313ms)
✓   9 [desktop] › e2e/app.spec.ts:142:1 › email confirmation, settings and deletion on the local auth fake (870ms)
✓  10 [desktop] › e2e/app.spec.ts:158:1 › project controls and opt-in notes @mobile (1.4s)
✓  11 [desktop] › e2e/app.spec.ts:186:1 › a failed report can be retried after receiving progress (819ms)
✓  12 [desktop] › e2e/app.spec.ts:208:1 › main layouts and both palettes @mobile (4.4s)
✓  13 [mobile] › e2e/app.spec.ts:120:1 › finding papers on Semantic Scholar and adding one @mobile (865ms)
✓  14 [mobile] › e2e/app.spec.ts:133:1 › signed-out visitors are sent to sign in @mobile (356ms)
✓  15 [mobile] › e2e/app.spec.ts:158:1 › project controls and opt-in notes @mobile (1.4s)
✓  16 [mobile] › e2e/app.spec.ts:208:1 › main layouts and both palettes @mobile (4.0s)
16 passed (27.0s)
No known vulnerabilities found
npm audit {"info": 0, "low": 0, "moderate": 0, "high": 0, "critical": 0, "total": 0}
~~~

See [offline evaluation](offline.md) and [screenshots](README.md).
