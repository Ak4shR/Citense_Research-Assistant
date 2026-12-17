# Citense web app: architecture and deployment

The web app is two Vercel projects built from this one repository, plus a Supabase project.

| Part | Where | What it does |
|---|---|---|
| `web/` | Vercel project 1 (Next.js) | The interface. Signs people in with Supabase, reads their projects, papers, reports and conversations directly (row-level security), uploads PDFs straight to Supabase Storage. |
| `api/index.py` + `citense/` | Vercel project 2 (FastAPI) | Everything that needs models: indexing papers, answering questions, the report / comparison / review agents, discovery and citation export. Long jobs stream progress as server-sent events. |
| `supabase/migrations/` | Supabase | Postgres schema with row-level security, pgvector + full-text hybrid search (`match_chunks`), per-person quotas (`consume_quota`), paper similarity, and the private `papers` storage bucket. |

All hosting is on free tiers: Vercel Hobby (non-commercial use), Supabase Free, Cloudflare Workers AI's daily free
allocation, and optionally Groq's free tier as fail-over.

## How a request flows

1. The browser signs in with Supabase (an email link, or a guest session) and gets an access token.
2. For anything that needs a model it calls the API with `Authorization: Bearer <token>`. The API checks the token
   with Supabase Auth, then makes every database call **with that same token**, so Postgres row-level security
   decides what the person can see. A bug in the API can't leak someone else's papers.
3. Search is one SQL call: `match_chunks` ranks passages by pgvector similarity and by full-text relevance and
   fuses the two rankings (RRF) inside Postgres. Query rewrites and HyDE run extra calls that are fused again,
   then Cloudflare's `bge-reranker-base` re-orders the candidates.
4. The answer is written by the model in `CITENSE_LLM_MODEL` (Llama 4 Scout on Workers AI in the live deployment),
   failing over to Groq if it errors, times out or returns nothing. One more call judges every
   claim against its cited passages, and the existing guardrails remove anything unsupported, check that every
   number appears in the source and repair citations.

The optional service-role key is used only for the shared demo library: building it, and saving its reports and
comparisons once so every visitor gets them instantly.

## Deploying

### 1. Supabase

The migrations in `supabase/migrations/` are already applied to the project. For a new project, run them in order
in the SQL editor (or with the Supabase CLI).

In the Supabase dashboard:

- **Authentication → Sign In / Providers:** turn on **Allow anonymous sign-ins** (the "Try it free" button) and keep
  **Email** on.
- **Authentication → URL Configuration:** set **Site URL** to the web app's address (for example
  `https://citense-web.vercel.app`) and add `https://citense-web.vercel.app/auth/callback` to **Redirect URLs**.
  Email sign-in links only work for addresses listed here.

### 2. The API (Vercel project from the repository root)

Import the GitHub repository in Vercel and keep the **root directory** as the repository root. Vercel detects the
FastAPI app from `pyproject.toml` (`[tool.vercel] entrypoint = "api.index:app"`) and installs the lean
dependencies; `vercel.json` gives the function 300 seconds and leaves the Streamlit app, tests and docs out of
the bundle.

Environment variables (Project → Settings → Environment Variables):

| Name | Required | Value |
|---|---|---|
| `SUPABASE_URL` | yes | `https://<project-ref>.supabase.co` |
| `SUPABASE_PUBLISHABLE_KEY` | yes | the publishable (anon) key |
| `CLOUDFLARE_ACCOUNT_ID` | yes | your Cloudflare account ID |
| `CLOUDFLARE_API_TOKEN` | yes | a token with **Workers AI** permission (embeddings, reranking, Llama) |
| `SUPABASE_SERVICE_KEY` | recommended | the service-role key, for the shared demo library |
| `GROQ_API_KEY`, `GEMINI_API_KEY` | optional | free fail-over when Workers AI's daily allocation runs out |
| `SEMANTIC_SCHOLAR_API_KEY` | optional | a dedicated discovery rate limit (works without one) |
| `CITENSE_ALLOWED_ORIGINS` | recommended | the web app's address, e.g. `https://citense-web.vercel.app` |
| `CITENSE_ALLOWED_ORIGIN_REGEX` | optional | e.g. `https://citense-web-.*\.vercel\.app` for preview deployments |
| `CITENSE_QUOTA_ASK` / `_JOB` / `_INGEST` | optional | hourly limits per person (60 / 12 / 40) |

Keys go only into Vercel's settings, never into the repository or the web project.

`GET /health` shows what is connected (AI model, embeddings, fact-check mode, demo key) without revealing any secret.

### 3. The web app (Vercel project from `web/`)

Import the same repository again as a second project and set the **root directory** to `web`. Environment variables:

| Name | Value |
|---|---|
| `NEXT_PUBLIC_SUPABASE_URL` | `https://<project-ref>.supabase.co` |
| `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | the publishable key (safe in the browser; row-level security protects data) |
| `NEXT_PUBLIC_API_URL` | the API project's address, e.g. `https://citense-api.vercel.app` |

### 4. The demo library

The first signed-in visitor triggers `POST /v1/demo/seed`, which imports five landmark retrieval and RAG papers
from arXiv into a public, read-only project (needs `SUPABASE_SERVICE_KEY`). It is idempotent: later calls return
at once.

## Keeping it free

Every service runs on a free plan that stops instead of charging when it runs out:

| Service | Free plan | What happens at the limit |
|---|---|---|
| Vercel Hobby | free, personal non-commercial use | usage pauses until the next 30 days; never billed |
| Supabase Free | 500 MB database, 1 GB files, 2 projects | pauses after 7 idle days, so `.github/workflows/keepalive.yml` queries it every two days |
| Cloudflare Workers AI (Workers Free plan) | 10,000 Neurons a day, reset at 00:00 UTC | requests fail; the app fails over to Groq and to keyword search |
| Gemini API (off by default) | Only used if you set `CITENSE_ALLOW_GEMINI=1`. Its free tier lets Google use inputs to improve its products, and its terms allow only the paid tier for users in the UK, EU and Switzerland, so leave it off for a public app | |
| Groq Free | per-model daily limits, no card | 429 errors |
| Semantic Scholar | shared public limit | "busy, try again" |

To stay at zero: don't upgrade Cloudflare to Workers Paid, don't link a billing account to the Gemini key's project
(and create the key with a personal Google account; some Workspace accounts are excluded from the free tier), and
keep Vercel on Hobby. The live API uses `@cf/meta/llama-4-scout-17b-16e-instruct` (`CITENSE_LLM_MODEL`): it costs far fewer
Neurons per answer than Llama 3.3 70B and, unlike reasoning models such as Gemma 4, it always returns its answer
in the normal content field.

## Limits

- Requests and responses on Vercel are capped at 4.5 MB, so PDFs never pass through the API: the browser uploads
  them to Storage (25 MB per file) and the API reads them from there.
- A function runs for at most 300 seconds on Hobby. A paper report takes two to four minutes on the free models;
  each paper is capped at 120 pages and 900 passages.
- Hourly quotas per person protect the free model allocations. Identical demo reports and comparisons are served
  from the shared cache without any model calls.

## Developing locally without any accounts

```bash
pip install -r requirements.txt uvicorn
python scripts/e2e_stack.py                         # API + an in-memory Supabase stand-in on :8787
cd web && npm install
NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:8787/sb \
NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=dev \
NEXT_PUBLIC_API_URL=http://127.0.0.1:8787 npm run dev
```

The stand-in seeds the bundled sample papers as the demo library and answers in quote mode (no AI keys). The
Playwright tests (`npx playwright test`) start this stack and a production build automatically.
