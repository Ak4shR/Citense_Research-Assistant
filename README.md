# Citense

**Citation-grounded research assistant for academic papers.** Citense answers questions and writes literature reviews **only from the papers in your library**. Every sentence carries a numbered citation, and each one is checked against its source before you see it.

It uses **Llama 3.3 70B** in the cloud (free tier of Cloudflare Workers AI, or locally via Ollama), orchestrated with **LangChain** and **LangGraph**, with hybrid **FAISS + BM25** retrieval, **cross-encoder reranking**, **query rewriting + HyDE**, and an **NLI-based fact checker**. A **Streamlit + Plotly** dashboard adds topic modelling, clustering and trend analysis over your corpus.

![tests](https://github.com/Ak4shR/citense/actions/workflows/ci.yml/badge.svg)
![python](https://img.shields.io/badge/python-3.10%E2%80%933.12-blue)
![license](https://img.shields.io/badge/license-MIT-green)

---

## Contents
- [What it does](#what-it-does)
- [Architecture](#architecture)
- [Quick start](#quick-start)
- [Using the app](#using-the-app)
- [CLI](#cli)
- [How hallucinations are reduced](#how-hallucinations-are-reduced)
- [Evaluation](#evaluation)
- [Testing](#testing)
- [Configuration](#configuration)
- [Project layout](#project-layout)
- [Tech stack](#tech-stack)
- [Limitations](#limitations)

---

## What it does

| Feature | Details |
|---|---|
| **Cited Q&A** | Ask a question and get an answer built only from retrieved passages, with `[n]` citations that link to the paper, page and section. |
| **Multi-agent literature reviews** | A LangGraph graph of **Planner → Retriever → Writer → Fact-checker → Composer** agents writes a sectioned review. Weak sections go back to retrieval with a wider search. |
| **Hybrid retrieval** | BM25 (implemented from scratch) + dense `bge-small-en-v1.5` embeddings in FAISS, merged with Reciprocal Rank Fusion. |
| **Reranking** | Cross-encoder `ms-marco-MiniLM-L-6-v2` rescoring of the fused candidates. |
| **Query rewriting + HyDE** | Llama 3 rewrites the question into several search queries and drafts a hypothetical passage, which is embedded in *document* space. All rankings are fused. |
| **Hallucination guardrails** | Evidence-only prompting, citation validation, number and quote verification, NLI entailment/contradiction checks, strict mode that removes unsupported sentences, and refusal when the evidence is insufficient. |
| **Research insights** | TF-IDF + NMF topic modelling, K-means paper clustering (k chosen by silhouette), PCA paper map, and rising/declining term trends with linear regression, in Plotly dashboards. |
| **Study comparison** | Structured extraction of methods, datasets and metrics; leaderboards and SciPy statistics (Welch t, Mann–Whitney, Cohen's d, bootstrap CIs). |
| **Evaluation suite** | Retrieval ablation (hit@k, recall@k, MRR, nDCG), answer faithfulness and citation metrics, and a hallucination benchmark comparing *LLM-only* with *RAG* and *RAG + verification*. |
| **Observability** | Every step is traced to local JSONL, with optional LangSmith mirroring. |

---

## Architecture

```mermaid
flowchart LR
    subgraph Ingest
        A[PDF / TXT / MD / arXiv] --> B[Section-aware chunker]
        B --> C[(SQLite store)]
        B --> D[BM25 index]
        B --> E[FAISS index<br/>bge-small embeddings]
    end

    Q[Question] --> QT[Query rewriting<br/>+ HyDE - Llama 3]
    QT --> D & E
    D & E --> F[Reciprocal Rank Fusion]
    F --> G[Cross-encoder rerank]
    G -->|score below threshold| R[Insufficient-evidence refusal]
    G --> H[LangChain LCEL chain<br/>evidence-only prompt - Llama 3]
    H --> V[Verifier<br/>citations - numbers - quotes - NLI]
    V --> O[Cited answer + per-claim checks]
```

**Literature review agents (LangGraph `StateGraph`):**

```mermaid
flowchart LR
    S((start)) --> P[Planner<br/>outline sections]
    P --> RT[Retriever<br/>hybrid search per section]
    RT --> W[Writer<br/>cited draft per section]
    W --> FC[Fact-checker<br/>NLI + number checks]
    FC -->|weak section and rounds left| RT
    FC -->|all verified or max rounds| C[Composer<br/>renumber, dedupe, gaps, references]
    C --> E((end))
```

Sections run in parallel inside each node. A retried section searches deeper (`top_k + 3 × attempt`) and forces query rewriting. Routers are pure functions of state, so the same graph runs on real LangGraph or on the built-in `MiniStateGraph` fallback.

---

## Quick start

**Requirements:** Python 3.10+ ([python.org](https://www.python.org/downloads/)), about 2 GB free disk and a free [Cloudflare account](https://dash.cloudflare.com/sign-up) for Workers AI. No GPU is needed.

### macOS / Linux

```bash
git clone https://github.com/Ak4shR/citense.git
cd citense
bash setup.sh            # installs everything, runs the tests, loads the demo papers
bash run.sh              # opens http://localhost:8501
```

`setup.sh` creates `.venv`, installs the packages, downloads the embedding, reranker and NLI models, runs the test suite, indexes the bundled demo library and then runs `citense configure`, which asks for your AI service credentials once and saves them to the local `.env` file (git-ignored). Credentials are never entered in the web app. Until they are set, Citense answers in quote mode, showing the most relevant passages.

**Prefer a fully local model?** `LOCAL_LLM=1 bash setup.sh` installs Ollama and pulls Llama 3.1 8B instead.

### Windows

Double-click `setup.bat`, then `run.bat`.

### Manual install

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && pip install -e . --no-deps
citense configure        # connect the AI service (saved to .env)
citense samples && streamlit run app/Home.py
```

> **No LLM available?** Set the provider to *Extractive* on the Settings page. Answers are then built from verbatim evidence sentences, so the pipeline still works end to end.

---

## Using the app

| Page | What you can do |
|---|---|
| **Overview** | See your library at a glance and what Citense can do; load the demo library. |
| **Library** | Upload PDFs, import papers from arXiv, paste text, and manage your papers. |
| **Ask** | Ask questions and get cited answers; open **Sources** and **How this answer was checked** under any answer. |
| **Literature review** | Enter a topic to get a structured, referenced review; download it as Markdown. |
| **Insights** | Main themes, groups of similar papers, and ideas gaining or losing attention over time. |
| **Compare studies** | Methods, datasets and results from every paper in one table, with charts and simple statistics. |
| **Settings** | Answer length, sources per answer, fact-checking strictness, and your data. |

Developer tools (retrieval ablations, answer-quality metrics and the hallucination benchmark) are available through `citense eval` and the hidden `/Evaluate` page; service configuration lives in `.env` (`citense configure`), not in the UI.

---|---|
| **Home** | Health check of every component; load the demo library. |
| **Library** | Upload PDFs, search arXiv, inspect chunks, delete papers. |
| **Ask** | Cited Q&A with streaming output, toggles for rewriting/HyDE, retrieved passages, rewritten queries and a per-claim verification table (entailment, numbers, reason). |
| **Review** | Generate a literature review. Tabs show the report, section checks and the agent trace. Download as Markdown. |
| **Insights** | Topics (top terms + paper weights), interactive paper map coloured by K-means cluster, and term/topic trends over publication years. |
| **Compare** | Extracted study data, metric leaderboards and statistical tests. |
| **Evaluate** | Retrieval ablation, answer quality and the hallucination benchmark. |
| **Settings** | Models, retrieval depth, rewriting/HyDE, NLI model, entailment threshold, strict mode, refusal threshold. |

---

## CLI

```bash
citense configure                                  # connect the AI service (one-time)
citense doctor                                     # what is installed / reachable
citense samples                                    # index the demo corpus
citense ingest ~/papers -r                         # add PDFs / .txt / .md recursively
citense arxiv "retrieval augmented generation" --max 5 --download
citense ask "Does cross-encoder reranking improve faithfulness?"
citense review "hybrid retrieval for question answering" --sections 4 --rounds 2 --out review.md
citense insights --topics 5
citense extract --all
citense compare --metric "exact match"
citense eval --answers                             # retrieval ablation + answer quality
citense eval --hallucination                       # LLM-only vs RAG vs RAG + verification
```

---

## How hallucinations are reduced

Every generated answer goes through `citense/rag/guardrails.py` and `citense/rag/verification.py`:

1. **Evidence-only prompting.** The model sees only numbered passages and must cite one in every sentence. Passage text is sanitised against prompt injection.
2. **Insufficient-evidence refusal.** If the best rerank score is below `min_rerank_score`, or nothing relevant is retrieved, Citense says so instead of guessing.
3. **Citation validation.** Markers must point to passages that were actually retrieved.
4. **Number verification.** Every number in a sentence must appear in the passage it cites.
5. **Quote verification.** Quoted text must appear verbatim in the sources.
6. **NLI entailment.** `cross-encoder/nli-deberta-v3-xsmall` scores each claim against its best evidence window and flags contradictions. A lexical fallback is used when the model isn't available.
7. **Strict mode.** Unsupported sentences are removed (and listed in the UI). If nothing survives, the answer becomes an insufficient-evidence refusal.

The literature-review **Fact-checker agent** applies the same checks per section and sends weak sections back for another retrieval round.

---

## Evaluation

```bash
citense eval --answers          # retrieval ablation + answer metrics
citense eval --hallucination    # requires a generative LLM
```

- **Retrieval ablation:** BM25 vs dense vs hybrid (RRF) vs hybrid + rerank, scored with hit@5, recall@5, precision@5, MRR and nDCG@5 on a labelled question set (`data/sample/eval_set.jsonl`).
- **Answer quality:** faithfulness, citation coverage, citation precision, context precision, answer relevancy, keyword recall, answer F1, latency.
- **Hallucination benchmark:** the same questions answered by (a) the LLM with no retrieval, (b) RAG without verification and (c) RAG + verification. Each system is scored on *grounded-sentence rate* and *hallucinated-number rate* against the library.
- **Optional:** RAGAS adapter (`pip install -r requirements-integrations.txt`).

Reports are saved to `workspace/eval/` and shown on the Evaluate page. The demo corpus is small and synthetic, so it checks that the pipeline works; run the evals on your own library for meaningful numbers.

---

## Testing

```bash
bash test.sh          # or: .venv/bin/python -m pytest -q
```

**165 tests** cover:
- the chunker and loaders;
- BM25, RRF and the retriever;
- query rewriting and HyDE;
- guardrails, NLI and the number/quote checks;
- the LangChain chain (with a fake `langchain_core`);
- the agent graph (planner fallback, retry loop, max rounds, insufficient evidence, cross-section dedupe);
- insights (topics, silhouette-selected k, trend slopes, empty library);
- the evaluation metrics and the hallucination benchmark;
- the CLI and Streamlit page smoke tests.

Heavy models are replaced with deterministic fakes, so the suite runs in seconds without downloads. Tests for the real LangGraph and the NLI model run automatically when those packages are installed. CI runs on Ubuntu, macOS and Windows, plus a job with real LangChain and LangGraph.

---

## Configuration

Settings come from the defaults, then `workspace/settings.json`, then `CITENSE_*` environment variables (see `.env.example`), then the Settings page.

| Variable | Default | Purpose |
|---|---|---|
| `CITENSE_LLM_PROVIDER` | `openai_compatible` | `openai_compatible` (Cloudflare, OpenRouter, Groq, vLLM, LM Studio), `ollama` or `extractive` |
| `CITENSE_LLM_MODEL` | `@cf/meta/llama-3.3-70b-instruct-fp8-fast` | Model id for the provider |
| `CITENSE_LLM_BASE_URL` | Cloudflare Workers AI `/ai/v1` endpoint | `{ACCOUNT_ID}` is filled from the account ID |
| `CITENSE_LLM_ACCOUNT_ID` | — | Cloudflare account ID |
| `CITENSE_LLM_API_KEY` | — | API token (set with `citense configure`) |
| `CITENSE_EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | Dense retriever |
| `CITENSE_RERANKER_MODEL` | `cross-encoder/ms-marco-MiniLM-L-6-v2` | Reranker |
| `CITENSE_NLI_MODEL` | `cross-encoder/nli-deberta-v3-xsmall` | Fact-checking model (`lexical` = no download) |
| `CITENSE_USE_QUERY_REWRITING` / `CITENSE_USE_HYDE` | `true` | Query transformation |
| `CITENSE_STRICT_MODE` | `true` | Remove unsupported sentences |
| `CITENSE_WORKSPACE` | `./workspace` | Where the database, indexes, reviews and traces live |

---

## Project layout

```
citense/
  agents/         LangGraph review agents (graph.py: StateGraph / MiniStateGraph, review.py: agents)
  analysis/       insights.py (TF-IDF, NMF, K-means, trends), compare.py, stats.py
  evaluation/     metrics, ablation runner, hallucination benchmark, RAGAS adapter
  extraction/     LLM + rule-based structured study extraction
  ingest/         PDF/text loaders, section-aware chunker, arXiv client
  llm/            OpenAI-compatible (retries, rate-limit handling) + Ollama clients, extractive mode
  rag/            prompts, LangChain LCEL chain, query rewriting + HyDE, guardrails, NLI verification, pipeline
  retrieval/      embeddings, FAISS/NumPy index, BM25, RRF, rerankers, hybrid retriever
  store/          SQLite persistence
  observability/  JSONL + LangSmith tracing
  service.py      Citense facade used by the UI and CLI
  cli.py          command-line interface
app/              Streamlit app (Home + 7 pages)
data/sample/      8 synthetic demo papers (md + pdf) + labelled eval set
docs/REPORT.md    full technical report: stack, learning resources, build guide
tests/            pytest suite
```

---

## Tech stack

| Layer | Tools |
|---|---|
| LLM | **Llama 3.3 70B** on Cloudflare Workers AI (free daily quota) · Llama 3.1 8B via Ollama (local option) |
| Orchestration | **LangChain** (LCEL `ChatPromptTemplate │ ChatOpenAI │ StrOutputParser`), **LangGraph** (`StateGraph`) |
| Retrieval | **FAISS**, BM25 (from scratch), Reciprocal Rank Fusion, `sentence-transformers` |
| Models | `BAAI/bge-small-en-v1.5`, `cross-encoder/ms-marco-MiniLM-L-6-v2`, `cross-encoder/nli-deberta-v3-xsmall` |
| Data science | **scikit-learn** (TF-IDF, NMF, K-means, PCA, silhouette), pandas, NumPy, SciPy |
| UI | **Streamlit**, **Plotly** |
| Data / validation | SQLite, Pydantic v2, pypdf, arXiv API |
| Quality | pytest, GitHub Actions, LangSmith (optional), RAGAS (optional) |

The full write-up, with learning resources and a step-by-step build guide, is in [`docs/REPORT.md`](docs/REPORT.md).

---

## Limitations

- The free Cloudflare quota (10,000 neurons/day) covers roughly 40 questions or a handful of literature reviews per day; each question makes about 3 LLM calls (rewrite, HyDE, answer). Turn off rewriting/HyDE to stretch it.
- Scanned PDFs without a text layer need OCR first.
- The NLI checker verifies that a claim is supported by its cited passage. It cannot tell whether the paper itself is correct.
- Topic and trend analysis need a reasonably sized library (roughly 20+ papers across several years) to be informative.

## License

[MIT](LICENSE)
