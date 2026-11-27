<p align="center"><img src="app/assets/logo.svg" width="84" alt="Citense logo"></p>

<h1 align="center">Citense</h1>

<p align="center"><b>Research intelligence for academic papers.</b><br>
Structured paper reports, side-by-side comparison dashboards and cited answers, with every statement checked
against the page it came from.</p>

<p align="center">
<img src="https://github.com/Ak4shR/citense/actions/workflows/ci.yml/badge.svg" alt="tests">
<img src="https://img.shields.io/badge/python-3.10%E2%80%933.12-blue" alt="python">
<img src="https://img.shields.io/badge/license-MIT-green" alt="license">
</p>

Citense is not just a chatbot over PDFs. Its agents read papers the way a researcher does and produce
**dashboards**:

- a **paper report** for any single paper: summary, research problem, contributions, method and architecture,
  data and setup, results (with charts of every reported number) and limitations;
- a **comparison dashboard** for 2–6 papers: a fact-checked side-by-side matrix, shared-metric results charts,
  dataset and method overlap, content similarity, and a summary of similarities, differences and "which paper when".

It also answers questions across your library, writes referenced literature reviews, and maps themes and
trends. Under the hood: **Llama 3.3 70B** (Cloudflare Workers AI free tier, or local via Ollama), **LangChain**
and **LangGraph** agents, hybrid **FAISS + BM25** retrieval with **cross-encoder reranking**, **query rewriting +
HyDE**, and an **NLI-based fact checker**, in a **Streamlit + Plotly** web app.

---

## Contents
- [What it does](#what-it-does)
- [Architecture](#architecture)
- [Quick start](#quick-start)
- [Deploy for free](#deploy-for-free)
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
| **Paper reports** | LangGraph agents plan the report, extract structured facts (methods, datasets, every reported number with its evidence sentence), research and write each section from that paper only, fact-check it and research weak sections again. Results are charted; the report exports to Markdown or JSON. |
| **Compare papers** | Select 2–6 papers. Agents research every paper on the same six aspects (problem, approach and architecture, data and setup, key results, strengths, limitations), fact-check every cell, then synthesise similarities, differences and "best for" guidance from the verified table. Includes shared-metric charts, dataset/method overlap and a content-similarity heatmap. |
| **Cited Q&A** | Answers built only from retrieved passages, with `[n]` citations to paper, page and section. |
| **Literature reviews** | Planner → retriever → writer → fact-checker → composer agents write a sectioned, referenced review. |
| **Hybrid retrieval** | BM25 (implemented from scratch) + dense `bge-small-en-v1.5` embeddings in FAISS, merged with Reciprocal Rank Fusion, then cross-encoder reranking. |
| **Query rewriting + HyDE** | Llama 3 rewrites questions into several search queries and drafts a hypothetical passage that is embedded in document space. |
| **Hallucination guardrails** | Evidence-only prompting, citation validation, number and quote verification, NLI entailment and contradiction checks, removal of unverified statements, and insufficient-evidence refusals. Reports and comparisons always run in strict mode. |
| **Themes & trends** | TF-IDF + NMF topics, K-means paper clusters (k chosen by silhouette), PCA paper map, rising and declining terms. |
| **Evaluation suite** | Retrieval ablation (hit@k, recall@k, MRR, nDCG), answer faithfulness and citation metrics, and a hallucination benchmark comparing LLM-only with RAG and RAG + verification. |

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

**Paper report agents:**

```mermaid
flowchart LR
    S((start)) --> P[Planner<br/>report outline]
    P --> X[Extractor<br/>methods, datasets, numbers, keywords]
    X --> R[Retriever<br/>search within the paper]
    R --> W[Writer<br/>cited section drafts]
    W --> F[Fact-checker<br/>strict verification]
    F -->|weak sections| R
    F --> C[Composer<br/>dashboard + Markdown]
    C --> E((end))
```

**Comparison agents:**

```mermaid
flowchart LR
    S((start)) --> P[Planner<br/>papers x aspects]
    P --> X[Extractor<br/>structured facts per paper]
    X --> R[Retriever<br/>per paper, per aspect]
    R --> A[Analyst<br/>fills every cell, one call per paper]
    A --> F[Fact-checker<br/>verifies every cell]
    F -->|papers with gaps| R
    F --> Y[Synthesizer<br/>similarities, differences, best for]
    Y --> C[Composer<br/>matrix, charts, similarity]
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

## Deploy for free

Citense deploys to **Streamlit Community Cloud** straight from this repository (main file `app/Home.py`,
Python 3.11). Add your Cloudflare credentials as app secrets, plus `CITENSE_AUTOLOAD_DEMO = "1"` and
`CITENSE_DEMO_MODE = "1"` for a public demo. A `Dockerfile` is included for any container host. Full steps:
[`docs/DEPLOY.md`](docs/DEPLOY.md).

---

## Using the app

| Page | What you can do |
|---|---|
| **Overview** | Your library at a glance, shortcuts to reports and comparisons, and the demo library. |
| **Library** | Upload PDFs, import papers from arXiv, paste text, and manage your papers. |
| **Paper reports** | Generate (or reopen) a structured, fact-checked report on any paper; download it as Markdown or JSON. |
| **Compare papers** | Pick 2–6 papers for a side-by-side matrix, results charts, overlap and similarity, and a written summary. |
| **Ask** | Cited answers across your library, with **Sources** and **How this answer was checked** under each answer. |
| **Literature review** | A structured, referenced review on any topic. |
| **Themes & trends** | Main themes, groups of similar papers, and ideas gaining or losing attention over time. |
| **Settings** | Answer length, sources per answer, verification strictness, and your data. |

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

**187 tests** cover:
- the chunker and loaders;
- BM25, RRF and the retriever;
- query rewriting and HyDE;
- guardrails, NLI and the number/quote checks;
- the LangChain chain (with a fake `langchain_core`);
- the agent graphs (planner fallback, retry loop, max rounds, insufficient evidence, cross-section dedupe);
- paper report and comparison agents (strict verification removing invented claims, extractive fallbacks, caching, input validation);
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
  agents/         LangGraph agents: review.py (literature reviews), paper_intel.py (paper reports, comparisons)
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
app/              Streamlit app (Overview + 7 pages, assets/ with logo and favicon)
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
