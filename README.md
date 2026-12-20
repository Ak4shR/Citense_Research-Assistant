<p align="center"><img src="app/assets/logo.svg" width="76" alt="Citense logo"></p>

<h1 align="center">Citense</h1>

<p align="center"><b>A research assistant that answers only from your papers, and shows you the page every sentence came from.</b></p>

<p align="center">
  <a href="https://citense-web.vercel.app"><b>Open the live app</b></a> ·
  <a href="#what-you-can-do">Features</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#run-it-yourself">Run it yourself</a> ·
  <a href="docs/WEB_APP.md">Deployment guide</a>
</p>

<p align="center">
  <a href="https://citense-web.vercel.app"><img src="https://img.shields.io/badge/live-citense--web.vercel.app-2f45c8?logo=vercel&logoColor=white" alt="Live app"></a>
  <a href="https://github.com/Ak4shR/Citense_Research-Assistant/actions/workflows/ci.yml"><img src="https://github.com/Ak4shR/Citense_Research-Assistant/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/Next.js-16-18203a?logo=nextdotjs" alt="Next.js 16">
  <img src="https://img.shields.io/badge/FastAPI-Python%203.12-18203a?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/Supabase-pgvector-18203a?logo=supabase&logoColor=white" alt="Supabase">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-18203a" alt="MIT license"></a>
</p>

<p align="center"><img src="docs/images/workspace.png" width="900" alt="A Citense paper report beside the PDF, with the cited sentence highlighted on its page"></p>

> **Try it now:** [citense-web.vercel.app](https://citense-web.vercel.app). No sign-up needed. Press
> **Try it with example papers** to open a demo library of five well-known retrieval and RAG papers (Attention,
> RAG, DPR, ColBERT, Self-RAG). Create a project to add your own PDFs, or add an email to keep your work across
> devices.

## Why Citense

Language models write fluent summaries of papers, and some of what they write isn't in the paper. Citense is built
so that you never have to take its word for anything:

- **Every sentence carries a citation** to a passage, a page and a section of a paper in your project.
- **Every claim is checked before you see it.** Numbers must appear in the cited passage, quotes must match, and an
  LLM judge tests each sentence against its source. Sentences that fail are removed, and the checks stay visible.
- **Every citation opens the PDF** at the right page with the supporting sentence highlighted.

## What you can do

| | |
|---|---|
| **Ask across your papers** | Questions are answered only from the papers in a project, with numbered citations and a per-sentence check. Conversations are saved per project. |
| **Read a report on any paper** | Summary, research problem, contributions, method, data and setup, key results and limitations, written by agents and fact-checked section by section. Every reported number is matched to the text it came from. |
| **Compare 2–6 papers** | A side-by-side table on the same aspects, reported results lined up by dataset, content similarity, and a written synthesis of where the papers agree and differ. |
| **Write a literature review** | Planned, drafted and fact-checked from a project's papers, with numbered references you can follow. |
| **Find what to read next** | Search Semantic Scholar, or see similar papers, citing papers and references for any paper. arXiv and open-access PDFs are added in one click. |
| **Add papers your way** | Upload PDFs, paste arXiv links or ids, or paste text. |
| **Cite in any style** | BibTeX, APA, MLA, IEEE or RIS for one paper or a selection. |
| **Keep your work private** | Sign in by email link or as a guest; no passwords. Postgres row-level security means each query only ever sees your own papers, and you can delete your account and everything in it at any time. See [SECURITY.md](SECURITY.md) and the in-app [privacy page](https://citense-web.vercel.app/privacy). |

<table>
  <tr>
    <td width="50%"><img src="docs/images/ask.png" alt="A cited answer with sources and sentence checks"></td>
    <td width="50%"><img src="docs/images/landing.png" alt="The Citense landing page"></td>
  </tr>
  <tr>
    <td align="center"><sub>A cited answer across the demo library, with its sources and checks</sub></td>
    <td align="center"><sub>The landing page</sub></td>
  </tr>
</table>

## Release evidence

[Readiness and remaining work](docs/RELEASE.md) · [Screenshots and Lighthouse](docs/quality/README.md) · [Coverage by module](docs/quality/tests.md) · [Environment reference](docs/ENVIRONMENT.md) · [Rollback](docs/ROLLBACK.md)

| Metric | Current offline benchmark | Historical hosted candidate |
|---|---:|---:|
| Recall@5 | 51.1% | 45.8% |
| MRR@6 | 35.3% | 33.3% |
| Answer correctness | 42.2% | 50.0% |
| Citation precision | 90.3% | 30/32 |
| Faithfulness | 90.3% | 29/30 |
| Correct refusal | 0/10 | 5/5 |
| Report citation relevance | 58.2% | Unmeasured |

The [offline suite](docs/quality/offline.md) uses hashing, lexical ranking and quoted answers for 45 answerable questions and ten unanswerables. The [historical panel](evals/PHASE3.md) uses hosted models on 12 answerable questions and five unanswerables. Different questions and graders make these columns unsuitable for measuring a change. The six release cases pass locally. The current full hosted run remains outstanding.

## How it works

```mermaid
flowchart TD
    Browser[Next.js workspace] --> Auth[Supabase Auth]
    Browser -->|RLS and signed PDF access| Store[Supabase Postgres and Storage]
    Browser -->|Bearer session| API[FastAPI]
    API --> Limits[Account and IP checks]
    Limits --> Route[Route and resolve scope]
    Route -->|Paper question| Retrieve[Hybrid retrieval and reranking]
    Route -->|App and library| Help[Help and scoped metadata]
    Retrieve <--> Store
    Retrieve --> Writer[Answer or section writer]
    Writer --> Check[Sentence and citation checks]
    Check -->|Checked answer and progress| Browser
    Check --> Store
```

```
Browser (Next.js 16 on Vercel)
  │  signs in with Supabase Auth (email link or guest)  ─────────────▶  access token
  │  reads projects, papers, reports, chats directly (row-level security)
  │  uploads PDFs straight to Supabase Storage
  ▼
Citense API (FastAPI on Vercel) ── every DB call runs with the user's own token
  ├─ ingest    PDF → section-aware chunks → embeddings (Workers AI bge-base) → pgvector
  ├─ search    one SQL function: pgvector similarity + full-text rank, fused with RRF
  │            + query rewriting and HyDE, then a cross-encoder reranker (bge-reranker-base)
  ├─ agents    LangGraph: ask · paper report · comparison · literature review
  ├─ checking  batched LLM judge + number/quote checks + citation repair → unsupported sentences removed
  ├─ discovery Semantic Scholar · arXiv
  └─ models    Llama 4 Scout on Cloudflare Workers AI  →  Groq   (optional backup with confirmed zero data retention)
```

**The report agents**, as a LangGraph state machine. Sections are written in parallel; a section the fact-checker
rejects goes back to the retriever with a deeper search.

```mermaid
flowchart LR
    S((start)) --> P[Planner<br/>report outline]
    P --> X[Extractor<br/>methods, datasets, numbers]
    X --> R[Retriever<br/>hybrid search in the paper]
    R --> W[Writer<br/>cited section drafts]
    W --> F[Fact-checker<br/>every sentence vs. its source]
    F -->|weak sections| R
    F --> C[Composer<br/>report + evidence table]
    C --> E((end))
```

**How an answer is checked:**

1. **Evidence-only prompting.** The model sees numbered passages and must cite one in every sentence. Passage text is
   sanitised against prompt injection.
2. **Insufficient-evidence refusal.** If nothing relevant is retrieved, Citense says so instead of guessing.
3. **Citation validation.** Markers must point to passages that were actually retrieved; broken ones are repaired.
4. **Number and quote checks.** Every number must appear in the passage it cites, and quotes must match verbatim.
5. **LLM judge.** One batched call scores each claim against its cited passages.
6. **Strict removal.** Unsupported sentences are taken out and listed under the answer.

**Built to stay free and stay up.** Everything runs on free tiers (Vercel Hobby, Supabase Free, Cloudflare Workers
AI's daily allocation, Groq's free tier). A router fails over between model providers when one is rate
limited, times out or returns an empty answer, and never switches models mid-answer. Per-person hourly quotas
protect the shared allocation, demo reports and comparisons are cached for everyone, and a scheduled GitHub Action
keeps the database from pausing.

## Security and privacy

User data is protected by the database itself, not only by the app: row-level security on every table, least-privilege
roles, per-account storage limits and per-network rate limits enforced in Postgres, a strict Content-Security-Policy,
no passwords, and one-click account deletion. Papers only go to model providers that don't train on them. The schema
and API test suites try to break all of this (cross-account reads and writes, SQL injection, path traversal, forged
tokens, floods of guest accounts) on every commit. Details are in [SECURITY.md](SECURITY.md).

## Tech stack

| Layer | Tools |
|---|---|
| Front end | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS, react-pdf |
| API | FastAPI on Vercel (Python 3.12), server-sent events for live agent progress |
| Agents | LangGraph `StateGraph`, LangChain LCEL |
| Search | Supabase Postgres with pgvector + full-text search, Reciprocal Rank Fusion in SQL, cross-encoder reranking |
| Models | Cloudflare Workers AI (Llama 4 Scout, bge-base-en-v1.5, bge-reranker-base); Groq with confirmed zero data retention as fail-over |
| Data and auth | Supabase Auth, Storage and row-level security; Semantic Scholar and arXiv APIs |
| Quality | pytest, Vitest, Playwright with axe accessibility checks, GitHub Actions |

## Run it yourself

**Locally, with no accounts or keys.** A stand-in for Supabase and the real API run in one process, with the
bundled sample papers as the demo library:

```bash
git clone https://github.com/Ak4shR/Citense_Research-Assistant.git
cd Citense_Research-Assistant
pip install -r requirements.txt uvicorn
python scripts/e2e_stack.py                      # API + in-memory Supabase on :8787

cd web && npm install
NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:8787/sb \
NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=dev \
NEXT_PUBLIC_API_URL=http://127.0.0.1:8787 npm run dev   # http://localhost:3000
```

Without model keys, answers are built from verbatim evidence sentences (quote mode), so the whole flow still works.

**Your own deployment.** Two Vercel projects from this repository (the API from the root, the front end from
`web/`) and one Supabase project, all on free plans. Step-by-step setup, every environment variable and the
free-tier limits are in [`docs/WEB_APP.md`](docs/WEB_APP.md).

**The original Streamlit app and CLI.** Citense started as a Streamlit app with local embedding, reranking and NLI
models, a command-line interface and an evaluation suite. It still works: see [`docs/STREAMLIT.md`](docs/STREAMLIT.md).

## Testing

Use a clean checkout and disposable databases. In an isolated Python 3.12 virtual environment install the test extras and the project-local browser.

```bash
python -m pip install -e '.[analysis,cloud,dev]' uvicorn pip-audit
python -m pytest --cov=citense --cov=api --cov-fail-under=85
python -m evals && python -m evals.regression
python -m pip_audit -r requirements.txt
python scripts/loadtest.py --users 8 --duration 10
cd web
npm ci
npx playwright install chromium
npm run lint && npm run typecheck && npm test
npm audit
npm run e2e
```

The first offline evaluation downloads five public PDFs and verifies checksums. The [evaluation guide](evals/README.md) covers metrics. Hosted runs are manual only. The browser suite starts its own local fake services. For database checks, use a fresh local pgvector database. Apply supabase/tests/supabase_stub.sql followed by each SQL file in supabase/migrations in filename order. Point CITENSE_TEST_PG_DSN at this disposable database. Use a separate empty storage database for CITENSE_TEST_DATABASE_URL. The [workflow](.github/workflows/ci.yml) contains the exact database setup.

### Individual suites

```bash
pytest -q                                                # Python: agents, guardrails, API over in-memory Supabase fakes
CITENSE_TEST_PG_DSN="postgresql://..." pytest -q supabase/tests   # row-level security and search on real Postgres
cd web && npm test && npx playwright test                # unit tests, then the real app end to end in Chrome
```

The Playwright suite drives a production build on desktop and mobile: guest sign-in, a cited answer, a report whose
citation lights up in the PDF, upload, comparison, discovery, and axe accessibility checks. CI runs all of it, plus
the Python suite on Ubuntu, macOS and Windows.

## Repository layout

```
web/              Next.js app: pages, components, unit and end-to-end tests
api/index.py      FastAPI app (auth, streaming jobs)
citense/cloud/    the web API's services: Supabase client, Workers AI models, hybrid search, LLM judge,
                  Semantic Scholar discovery, citation formats
citense/agents/   LangGraph agents: reports, comparisons, literature reviews
citense/rag/      prompts, retrieval pipeline, query rewriting + HyDE, guardrails
citense/llm/      model clients and the free-provider fail-over router
supabase/         SQL migrations (schema, row-level security, hybrid search, quotas) and their tests
app/              the original Streamlit app (see docs/STREAMLIT.md)
docs/             WEB_APP.md (deployment), STREAMLIT.md, REPORT.md (technical write-up)
tests/            pytest suite
```

## Limitations

- **Free-tier capacity.** Cloudflare's free allocation is 10,000 Neurons a day. When it runs out, the app moves to
  Groq's free tier; heavy use on one day can still hit every limit.
- **Speed.** A full paper report takes two to four minutes on the free models. Demo reports are cached, so they open
  instantly.
- **Scanned PDFs** without a text layer need OCR first.
- **Checking has limits.** Citense verifies that a sentence is supported by the passage it cites. It can't tell
  whether the paper itself is right.

## Author

Built by **Akash Rajkumar** (MSc Artificial Intelligence, University of Surrey).

## License

[MIT](LICENSE)
