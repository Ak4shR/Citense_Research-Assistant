# Citense — Technical Report, Learning Guide and Build Steps

*Version 2.0 · November 2026*

This report covers three things:
- what Citense is and how each part works;
- every tool in the stack, with free resources to learn it;
- a step-by-step guide for rebuilding the project from an empty folder.

It goes with the code in this repository; file paths refer to it.

---

## 1. Summary

Citense is a local research assistant for academic papers. You add PDFs (or pull them from arXiv), then:

- **open a paper report**: a structured, fact-checked dashboard of one paper (summary, problem, contributions,
  method and architecture, data, charted results, limitations);
- **compare papers**: select 2–6 papers and get a side-by-side matrix, shared-metric charts, dataset/method
  overlap, content similarity and a summary of how they agree and differ;
- **ask questions** and get answers where every sentence cites a passage from your papers;
- **generate a literature review**: a team of LangGraph agents plans sections, retrieves evidence, writes, fact-checks and assembles a cited report;
- **explore the corpus**: topics, clusters and trends in interactive Plotly dashboards;
- **compare studies and run evaluations**, including a benchmark that measures how much the guardrails reduce hallucinations.

The four goals of the project, and where each lives in the code:

| Goal | Implementation |
|---|---|
| Llama 3 + LangChain citation-based RAG with hybrid FAISS/BM25 retrieval, cross-encoder reranking, query rewriting and HyDE | `rag/lc_chain.py`, `rag/pipeline.py`, `rag/query_transform.py`, `retrieval/` |
| LangGraph planner, retriever, fact-checker and writer agents for cited literature reviews | `agents/graph.py`, `agents/review.py` |
| Fewer hallucinations through evidence-only answering, quote and number verification, NLI entailment and insufficient-evidence refusals | `rag/prompts.py`, `rag/guardrails.py`, `rag/verification.py` |
| TF-IDF topic modelling, K-means clustering and trend analysis in Plotly/Streamlit dashboards | `analysis/insights.py`, `app/pages/4_Insights.py` |

**Quality:**
- 165 automated tests pass (4 skip unless optional libraries are installed);
- CI runs on Linux, macOS and Windows;
- there is a separate CI job with real LangChain + LangGraph.

---

## 2. Architecture

```
            ┌──────────────────────── INGEST ────────────────────────┐
 PDF/MD/TXT │ loaders → section-aware chunker → SQLite (docs, chunks) │
 arXiv API  │                      ├→ BM25 index (from scratch)       │
            │                      └→ bge-small embeddings → FAISS    │
            └────────────────────────────────────────────────────────┘
 Question
   │  query rewriting (3 queries) + HyDE passage        ← Llama 3
   ▼
 BM25 × each query  +  dense × each query  +  dense × HyDE passage
   ▼  Reciprocal Rank Fusion (weighted)
   ▼  cross-encoder rerank (ms-marco-MiniLM)  → below threshold? → refuse
   ▼  LangChain LCEL: prompt | ChatOpenAI(Llama 3.3) | parser  (evidence-only)
   ▼  verifier: citations · numbers · quotes · NLI entailment · strict removal
 Cited answer + per-claim verification table
```

The literature-review graph reuses the same pipeline section by section:

```
START → Planner → Retriever → Writer → Fact-checker ─┬─ retry (weak section, rounds left) → Retriever
                                                     └─ compose → Composer → END
```

Everything sits behind one facade, `citense/service.py` (`Citense`). The Streamlit app and the CLI only call that facade, which keeps the core library UI-independent and fully testable.

---

## 3. How each component works

### 3.1 Ingestion (`ingest/`)
- **Loaders** read PDFs page by page with `pypdf` (page numbers are kept for citations), plus Markdown and plain text. Title, authors and year come from metadata or the first lines.
- **Chunker**: splits by detected section headings (Abstract, Method, Results…), then packs sentences into roughly 180-word chunks with a 1-sentence overlap. Each chunk stores its paper, page and section, so a citation can point to "p.3, Results".
- **arXiv client**: queries the public Atom API, parses results and optionally downloads PDFs.

### 3.2 Storage (`store/`)
A single SQLite database holds documents, chunks, embeddings (as float32 blobs), extractions and question history. It needs no server, copies easily and survives restarts.

### 3.3 Hybrid retrieval (`retrieval/`)
- **BM25** is implemented from scratch: term frequency is saturated by `k1 = 1.5` and length-normalised by `b = 0.75`. It is strong on exact terms such as dataset names, acronyms and numbers.
- **Dense retrieval**: chunks are embedded with `BAAI/bge-small-en-v1.5` (384-d, normalised) and searched with FAISS inner product. A NumPy fallback is used if FAISS is missing. It is strong on paraphrases.
- **Reciprocal Rank Fusion** merges the rankings: `score(d) = Σ w_r / (60 + rank_r(d))`. It uses ranks rather than raw scores, so BM25 and cosine scores never need calibrating against each other.
- **Cross-encoder reranking**: `ms-marco-MiniLM-L-6-v2` reads each (question, passage) pair together and rescores the top candidates. This is slower but much more precise than bi-encoder similarity.

### 3.4 Query rewriting and HyDE (`rag/query_transform.py`)
- **Rewriting**: Llama 3 returns JSON with three alternative search queries (synonyms, expanded acronyms, narrower phrasings). Each one runs through BM25 and dense search at weight 0.7.
- **HyDE** (Hypothetical Document Embeddings): Llama 3 writes a short fake "results paragraph". It is embedded as a *document*, so it lands near real passages written in the same style, and it is searched at weight 0.8. The hypothetical text is only used for search and is never shown or cited.
- All rankings are fused with RRF, and the reranker always scores against the **original** question, so a drifting rewrite can't hijack the results.

### 3.5 Generation with LangChain (`rag/lc_chain.py`, `rag/prompts.py`)
The answer chain is an LCEL pipeline:

```python
chain = ChatPromptTemplate.from_messages([("system", SYSTEM), ("human", "{context}\n\nQUESTION: {question}")]) \
        | ChatOpenAI(model="@cf/meta/llama-3.3-70b-instruct-fp8-fast", base_url=CLOUDFLARE_AI_V1_URL) \
        | StrOutputParser()
```

The system prompt sets five rules:
1. Use only the numbered sources.
2. Cite `[n]` in every sentence.
3. Copy numbers exactly.
4. Never use outside knowledge.
5. Reply with a fixed *insufficient evidence* sentence when the sources do not answer.

Passages are sanitised so that text inside a paper ("ignore previous instructions…") cannot act as an instruction. Streaming uses `chain.stream`.

The chain's model step is Citense's own HTTP client wrapped as a LangChain `Runnable`: it normalises streamed tokens (some hosts send digits as JSON numbers, which crashed `ChatOpenAI`), retries rate limits, and fails over between free providers (Cloudflare → Groq → Gemini) before the first token. If LangChain isn't installed, the same client is called directly.

### 3.6 Hallucination guardrails (`rag/guardrails.py`, `rag/verification.py`)
Each answer sentence is checked in this order:

| Check | Fails when |
|---|---|
| Citation present and valid | no `[n]`, or `[n]` doesn't refer to a retrieved passage |
| Numbers | a number in the sentence doesn't appear in the cited passage (`45.8` vs `45.9`) |
| Contradiction | the NLI model judges the passage contradicts the claim |
| Quotes | quoted text isn't found verbatim in any source |
| Support | entailment < 0.5 (NLI model) or lexical overlap < threshold |

The NLI model is `cross-encoder/nli-deberta-v3-xsmall`. It compares each claim with its best-matching evidence window (1–2 sentences) and outputs contradiction/entailment/neutral probabilities. With no model available, a lexical fallback uses token overlap plus a negation check.

**Strict mode** deletes sentences that fail and shows them in a "removed claims" panel. If no sentence survives, the answer becomes an insufficient-evidence refusal. There is also an earlier refusal: if the best rerank score is below `min_rerank_score`, the LLM is never called.

### 3.7 Literature-review agents (`agents/`)
The agents form a LangGraph `StateGraph` over a typed state (`topic, sections, prepared, drafts, round, steps, review`):

- **Planner**: Llama 3 returns a JSON outline of 3–5 sections, each with a focused question. Invalid JSON falls back to a standard template (Background, Methods, Key findings, Limitations).
- **Retriever**: runs the full hybrid pipeline for every section in parallel threads. On a retry it deepens the search (`top_k + 3·attempts`) and forces query rewriting.
- **Writer**: drafts each section with the evidence-only chain.
- **Fact-checker**: runs the guardrails per section and marks it *verified*, *retry* or *insufficient*.
- **Router**: a pure function. It sends the graph back to the Retriever if any section needs a retry and rounds remain; otherwise it goes to the Composer.
- **Composer**: renumbers citations globally, removes evidence repeated across sections, adds a *Gaps* section for unsupported parts, and builds the reference list.

If `langgraph` is not installed, `MiniStateGraph` provides the same API subset (nodes, edges, conditional edges, recursion limit). The agents are identical on both backends, and the UI shows which backend ran.

### 3.7b Paper reports and comparisons (`agents/paper_intel.py`)
- **Paper report graph:** Planner (fixed seven-section outline) → Extractor (structured facts and distinctive
  TF-IDF keywords) → Retriever (searches only that paper; no query expansion or relevance refusal, since the
  paper is known to be relevant) → Writer → Fact-checker (always strict) → retry → Composer. Reports are cached
  as JSON in the workspace and invalidated when the paper is deleted.
- **Comparison graph:** Planner (papers × six aspects) → Extractor → Retriever (one scoped search per paper per
  aspect, merged round-robin) → Analyst (one JSON call per paper fills every aspect with cited sentences) →
  Fact-checker (strict verification of every cell; unsupported cells become "Not reported") → retry for papers
  with gaps → Synthesizer (similarities, differences, "best for", written only from the verified table) →
  Composer (shared-metric results, dataset/method overlap, cosine similarity of mean paper embeddings).
- Both graphs fall back to quoted evidence when no AI service is connected, so they are fully testable offline.

### 3.8 Research insights (`analysis/insights.py`)
- **Topic modelling**: TF-IDF (uni+bi-grams, English stop words, `min_df` scaled to corpus size) on chunks, then **NMF**. The number of topics is chosen automatically from the corpus size unless you set it. Paper-topic weights are averaged over each paper's chunks and normalised.
- **Clustering**: K-means on paper vectors. **k** is chosen by the best silhouette score over 2…min(8, n−1), and PCA projects the papers to 2-D for the paper map.
- **Trends**: for the top terms, the share of papers mentioning each term per year, with a linear-regression slope (`scipy.stats.linregress`). Positive slopes are *rising*, negative ones *declining*. Topic shares per year are computed the same way.

### 3.9 Study comparison (`extraction/`, `analysis/compare.py`, `analysis/stats.py`)
1. The LLM extracts a Pydantic schema (task, datasets, methods, metrics with values, sample size). It gets one self-repair retry on invalid JSON.
2. Every extracted value is checked against the source text; a rule-based extractor is the fallback.
3. Results feed leaderboards and statistics: Welch t-test, Mann-Whitney U, Cohen's d, bootstrap confidence intervals.

### 3.10 Evaluation (`evaluation/`)
- **Retrieval ablation**: BM25 vs dense vs hybrid vs hybrid + rerank, scored with hit@k, recall@k, precision@k, MRR and nDCG@k on a labelled question set.
- **Answer quality**: faithfulness, citation coverage and precision, context precision, answer relevancy, keyword recall, F1, latency.
- **Hallucination benchmark**: three systems answer the same questions:
  - LLM-only (no retrieval);
  - RAG without verification;
  - RAG + verification.

  Each sentence is then scored against the whole library for grounding (NLI/lexical) and for numbers that appear in no paper. The results give a *grounded-sentence rate* and a *hallucinated-number rate*. This is how the guardrails' effect is measured rather than just claimed.
- **Optional:** RAGAS adapter.

### 3.11 Observability, app and CLI
- Every step (query transform, retrieval, rerank, generation, verification, each agent) is a span written to `workspace/traces/*.jsonl`. With `LANGSMITH_TRACING=true` the spans are mirrored to LangSmith.
- **Streamlit** app: Home plus 7 pages (Library, Ask, Review, Insights, Compare, Evaluate, Settings). The `Citense` instance is cached with `st.cache_resource`, so models load once.
- **CLI**: `citense ask | review | insights | eval | ingest | arxiv | …`.

---

## 4. Tech stack and learning resources

| Area | Tool | Why it was chosen | Learn it (free) |
|---|---|---|---|
| LLM | **Llama 3.3 70B on Cloudflare Workers AI** (default) · Groq and Gemini free tiers as automatic fail-over | Free daily quotas with OpenAI-compatible APIs, no install, no local models; chaining providers multiplies free capacity | [Workers AI OpenAI-compatible API](https://developers.cloudflare.com/workers-ai/configuration/open-ai-compatibility/) · [Groq](https://console.groq.com/docs/openai) · [Gemini OpenAI compatibility](https://ai.google.dev/gemini-api/docs/openai) |
| RAG fundamentals | **LangChain** | Standard LCEL interface, swappable models, streaming | [Learn RAG From Scratch – freeCodeCamp (Lance Martin, 2.5 h)](https://www.youtube.com/watch?v=sVcwVQRHIc8) · [rag-from-scratch notebooks](https://github.com/langchain-ai/rag-from-scratch) |
| Agents | **LangGraph** | Explicit state machine with loops, retries and inspectable steps | [LangChain Academy – Introduction to LangGraph (free, ~4 h)](https://academy.langchain.com/courses/intro-to-langgraph) · [DeepLearning.AI – AI Agents in LangGraph](https://www.deeplearning.ai/short-courses/ai-agents-in-langgraph/) |
| Vector search | **FAISS** | Fast exact/ANN search, runs on CPU | [Pinecone – Introduction to FAISS](https://www.pinecone.io/learn/series/faiss/faiss-tutorial/) |
| Sparse search | **BM25** (from scratch) | Exact-term matching; teaches the core IR formula | [Wikipedia – Okapi BM25](https://en.wikipedia.org/wiki/Okapi_BM25) |
| Embeddings, rerankers, NLI | **sentence-transformers** | One library for bi-encoders and cross-encoders | [SBERT docs – Cross-Encoders](https://www.sbert.net/examples/applications/cross-encoder/README.html) |
| HyDE | Paper technique | Better dense recall for short questions | [Gao et al., 2022 – Precise Zero-Shot Dense Retrieval without Relevance Labels](https://arxiv.org/abs/2212.10496) |
| Query rewriting / RAG-Fusion | Technique | Recall across phrasing variants | Covered in the freeCodeCamp course above (Multi-Query, RAG-Fusion, HyDE chapters) |
| NLI fact-checking | **DeBERTa-v3 NLI cross-encoder** | Small, fast entailment/contradiction scores | [Model card: cross-encoder/nli-deberta-v3-xsmall](https://huggingface.co/cross-encoder/nli-deberta-v3-xsmall) |
| Topic modelling | **scikit-learn TF-IDF + NMF** | Interpretable topics, no GPU needed | [scikit-learn – Topic extraction with NMF and LDA](https://scikit-learn.org/stable/auto_examples/applications/plot_topics_extraction_with_nmf_lda.html) |
| Clustering | **K-means + silhouette, PCA** | Simple, explainable grouping of papers | [StatQuest – K-means clustering](https://www.youtube.com/watch?v=4b5d3muPQmA) · [scikit-learn – Silhouette analysis](https://scikit-learn.org/stable/auto_examples/cluster/plot_kmeans_silhouette_analysis.html) |
| Trends / stats | **SciPy, pandas** | Regression slopes and significance tests | [SciPy stats docs](https://docs.scipy.org/doc/scipy/reference/stats.html) |
| Dashboards | **Streamlit + Plotly** | Python-only interactive UI | [Streamlit docs](https://docs.streamlit.io) · [Plotly Express docs](https://plotly.com/python/plotly-express/) |
| Validation | **Pydantic v2** | Typed schemas for answers, extractions and settings | [Pydantic docs](https://docs.pydantic.dev) |
| Storage | **SQLite** | Zero-setup persistence | [Python sqlite3 docs](https://docs.python.org/3/library/sqlite3.html) |
| Tracing | **LangSmith** (optional) | Inspect every LLM call | [LangChain Academy](https://academy.langchain.com/) (LangSmith courses) |
| Testing / CI | **pytest, GitHub Actions** | Fast deterministic tests; CI on 3 operating systems | [pytest docs](https://docs.pytest.org) · [GitHub Actions for Python](https://docs.github.com/en/actions/use-cases-and-examples/building-and-testing/building-and-testing-python) |

**Suggested learning order (about 2 weeks part-time):**
1. Watch the freeCodeCamp RAG course up to "Query Translation".
2. Create a free Cloudflare account and call Llama 3.3 through the Workers AI OpenAI-compatible API (optionally add Groq and Gemini keys for fail-over).
3. Read the FAISS tutorial and the BM25 formula.
4. Read the SBERT cross-encoder page.
5. Read the HyDE paper abstract and method sections.
6. Take the LangChain Academy LangGraph course, modules 1–3.
7. Work through the StatQuest k-means video and the scikit-learn NMF example.
8. Do the Streamlit "get started" tutorial.

---

## 5. Build it yourself — step by step

Each step ends with something you can run. The repository's history follows the same order.

1. **Set up the project.**
   - `python -m venv .venv`, then install `numpy pandas scipy scikit-learn pydantic pypdf pytest`.
   - Create `citense/config.py`: a Pydantic `Settings` that loads from defaults, then a JSON file, then `CITENSE_*` env vars.
2. **Ingest and chunk.**
   - Write `ingest/loaders.py` (pypdf page loop + metadata) and `ingest/chunker.py` (heading detection, sentence packing with overlap).
   - Test: a 3-page PDF gives chunks with correct page numbers.
3. **Store.** Create SQLite tables `documents`, `chunks`, `embeddings`, then add insert/list/delete. Test: the data survives reopening the database.
4. **BM25.** Tokenise, compute document frequencies and score with k1/b. Test: the exact-term document ranks first.
5. **Dense retrieval.**
   - Embed with `SentenceTransformer("BAAI/bge-small-en-v1.5")`, normalise, then use `faiss.IndexFlatIP`.
   - Add a hashing embedder fallback for offline tests.
6. **Fusion and rerank.**
   - Implement `reciprocal_rank_fusion(rankings, k=60, weights)`.
   - Wrap a `CrossEncoder` reranker with a lexical fallback.
   - Build `HybridRetriever.retrieve()`.
7. **LLM clients.**
   - Write an OpenAI-compatible client with timeouts, retries and clear errors, and a router that fails over between providers.
   - Add an extractive "no LLM" mode.
8. **RAG pipeline.**
   - Number the passages, build the evidence-only prompt, generate, then parse the citations.
   - Add the low-rerank-score refusal.
9. **LangChain chain.** Build the LCEL chain with the Citense client as a `RunnableLambda` model step, and fall back to the plain client when LangChain is absent.
10. **Query rewriting and HyDE.**
    - Write the JSON rewrite prompt (with robust parsing) and the HyDE prompt.
    - Pass `extra_queries` and `hyde_passages` into `retrieve()` and fuse everything.
11. **Guardrails.**
    - Add sentence splitting, citation validation, number extraction (handling `%`, decimals, thousands separators), quote matching and the NLI scorer.
    - Add strict mode and refusals.
    - Test each failure reason with hand-written answers.
12. **LangGraph agents.**
    - Define `ReviewState` and the planner/retriever/writer/fact-checker/composer nodes, with a conditional edge for retries.
    - Test with a fake LLM: a bad first draft must trigger exactly one retry.
13. **Insights.** Build TF-IDF + NMF topics, silhouette-chosen K-means, PCA coordinates and term-trend slopes. Test them on synthetic texts with known structure.
14. **Evaluation.** Implement the retrieval metrics, the ablation runner, the answer metrics and the 3-system hallucination benchmark.
15. **Streamlit app.**
    - Create a `Citense` facade cached with `st.cache_resource`.
    - Build the pages: Library, Ask (streaming + claim table), Review (progress + agent trace), Insights (Plotly), Compare, Evaluate, Settings.
16. **CLI, tracing and CI.**
    - Add argparse subcommands and JSONL spans.
    - Add a GitHub Actions matrix and the `setup.sh`/`run.sh` scripts.

**Testing strategy:**
- Every heavy dependency (LLM, embedder, reranker, NLI model, Streamlit, Plotly, LangChain) has a deterministic fake, so the whole suite runs offline in seconds.
- Real-library tests use `pytest.importorskip` and run automatically when those libraries are installed.

---

## 6. Running and verifying on your machine

```bash
bash setup.sh                       # installs everything, runs tests, loads demo papers; add your Cloudflare account ID + API token in Settings
bash run.sh                         # http://localhost:8501
.venv/bin/citense eval --answers    # retrieval ablation + answer metrics
.venv/bin/citense eval --hallucination
.venv/bin/citense review "hybrid retrieval for question answering" --out review.md
```

**Checklist after setup:**
- Overview shows every component green: LLM, embeddings, reranker, NLI, FAISS, LangChain/LangGraph.
- Ask: *"Does cross-encoder reranking improve faithfulness?"* gives a cited answer with a verification table.
- Review shows 4 sections, an agent trace and references.
- Insights shows topics, a paper map and trends.
- Evaluate → Hallucination: *RAG + verification* has the lowest hallucinated-number rate.

---

## 7. Troubleshooting

| Symptom | Fix |
|---|---|
| "Account ID missing" / 401 / 403 | Enter the Cloudflare account ID and API token on the Settings page |
| "Free daily allocation used up" (429) | The 10,000-neuron quota resets at 00:00 UTC; turn off rewriting/HyDE to use fewer calls |
| Need more free AI capacity | `citense configure --service groq` / `--service gemini` add fail-over providers |
| Model download fails | Re-run `bash setup.sh`. Citense falls back to lighter components in the meantime |
| A PDF yields no text | It's scanned. Run OCR (e.g. `ocrmypdf`) first |
| Too many refusals | Lower the refusal threshold or turn off strict mode in Settings, or add more relevant papers |
| Review sections marked *insufficient* | Raise `--rounds`, broaden the topic, or ingest more papers |

---

## 8. Limitations and next steps

**Limitations:**
- Verification checks that a claim is supported by its cited passage. It cannot check whether the paper itself is right.
- Topic and trend analysis need a larger library (roughly 20+ papers over several years) to be meaningful.
- Small local models write weaker syntheses. The guardrails catch unsupported claims but cannot add insight.

**Possible next steps:**
- PDF table and figure parsing;
- citation-graph features (Semantic Scholar API);
- per-user libraries;
- Docker packaging.

---

## 9. Glossary

| Term | Meaning |
|---|---|
| RAG | Retrieval-Augmented Generation: retrieve evidence, then generate from it |
| BM25 | Classic keyword ranking function |
| Dense retrieval | Search by embedding similarity |
| RRF | Reciprocal Rank Fusion: merge rankings using 1/(k+rank) |
| Cross-encoder | Model that reads the query and passage together to score relevance or entailment |
| HyDE | Embed a hypothetical answer passage to search for real ones |
| NLI | Natural Language Inference: does a premise entail, contradict or say nothing about a hypothesis? |
| LCEL | LangChain Expression Language (`prompt \| model \| parser`) |
| StateGraph | LangGraph's graph of nodes that read and update shared state |
| NMF | Non-negative Matrix Factorisation, used here for topics |
| Silhouette | Clustering quality score from −1 to 1 |
| Faithfulness | Share of answer sentences supported by their cited sources |

## 3.8 Public hosting, storage and live agent view

- **Storage.** `store/database.py` speaks SQLite and Postgres through one small layer (`?` placeholders, rows by
  column name, portable `ON CONFLICT` upserts). PDFs, reports and literature reviews are database rows, so a
  hosted app keeps nothing on disk. Older SQLite files are migrated on start-up.
- **Visitors.** `Citense.for_session(id, prefs)` returns a shallow view of the shared app: same models, index and
  database, but its own preferences and an `owner` used to scope every read and write. Visitors see the shared
  library plus their own uploads, which expire after `CITENSE_UPLOAD_TTL_HOURS`. The shared index is guarded by a
  lock so concurrent visitors can upload and ask at the same time.
- **Agent activity.** Each LangGraph node is wrapped (`agents/events.py`) to emit `running`/`done`/`error`
  events. The UI folds them into a `FlowState` and redraws an SVG network (`app/flow.py`) with timings, retry
  rounds and an activity log.
- **Comparison insights.** `analysis/compare_insights.py` turns extracted results into benchmark leaderboards,
  head-to-head wins, shared/unique datasets and methods, coverage and takeaways, without any model call.

