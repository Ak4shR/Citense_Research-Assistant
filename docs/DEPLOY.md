# Deploying Citense as a public web app (free)

Citense runs as a Streamlit web app. In **public mode** one deployment serves everyone:

- every visitor gets a **private, temporary library** (their uploads, reports, reviews and history are invisible
  to other visitors and deleted automatically after `CITENSE_UPLOAD_TTL_HOURS`, 24 by default);
- the **demo library** is shared and read-only;
- **preferences are per visitor** and never change the app for anyone else;
- no server paths, CLI hints or maintenance actions are shown.

Everything durable lives in a **free Postgres database** (PDFs included), so nothing depends on the host's disk
and uploads survive restarts and redeploys.

## Where to host it for free

| Host | Works for Citense? | Notes |
|---|---|---|
| **Streamlit Community Cloud** | **Yes, recommended** | Free; your app gets an address like `citense.streamlit.app` (you pick the name). One container: up to 2 CPUs, about 2.7 GB RAM. Apps sleep after 12 hours without visitors and wake on the next visit. |
| Vercel / Netlify | No | Built for static sites and short serverless functions; they can't keep a Streamlit server and its WebSocket sessions running. |
| Hugging Face Spaces | Not free any more | Streamlit runs as a Docker Space, and creating Docker or Gradio Spaces now needs a paid plan. |
| Render / Railway / Fly free tiers | Too small | 512 MB RAM or time-limited credits, not enough for the search and fact-checking models. |

A custom domain such as `citense.ai` has to be bought (.ai domains cost around $70+ a year) and Community Cloud
doesn't serve apps on custom domains. A free `*.streamlit.app` address is the practical choice.

## 1. Create the free database (2 minutes)

Either works; both have free tiers without a card:

- **Supabase**: New project → *Project Settings → Database → Connection string → URI* (use the *Session pooler*
  string, port 5432).
- **Neon**: New project → *Connection details* → copy the `postgresql://…?sslmode=require` URL.

Citense creates its tables on first start.

## 2. Get free AI keys (hosted models only, no local models)

No hosted model is free *and* unlimited, so Citense chains free tiers and fails over automatically when one is
rate-limited or out of daily quota:

| Order | Provider | Model | Free allowance | Secrets |
|---|---|---|---|---|
| 1 | Cloudflare Workers AI | Llama 3.3 70B | 10,000 neurons/day, resets 00:00 UTC | `CITENSE_LLM_ACCOUNT_ID`, `CITENSE_LLM_API_KEY` |
| 2 | Groq (optional) | GPT-OSS 120B | ~1,000 requests/day, 30/min | `CITENSE_GROQ_API_KEY` |
| 3 | Google Gemini (optional) | Gemini Flash | free tier, rate-limited | `CITENSE_GEMINI_API_KEY` |

One provider is enough; adding the other two roughly triples the daily capacity. With none, the app still works
in quote mode.

## 3. Streamlit Community Cloud

1. Sign in at [share.streamlit.io](https://share.streamlit.io) with GitHub.
2. **Create app → Deploy a public app from GitHub**:
   - Repository: `Ak4shR/Citense_Research-Assistant`, branch `main`
   - Main file path: `app/Home.py`
   - **Advanced settings → Python version: 3.11**
3. **Advanced settings → Secrets** (see `.streamlit/secrets.toml.example`):

   ```toml
   CITENSE_PUBLIC = "1"
   CITENSE_DATABASE_URL = "postgresql://user:password@host:5432/postgres?sslmode=require"
   CITENSE_LLM_ACCOUNT_ID = "your-cloudflare-account-id"
   CITENSE_LLM_API_KEY = "your-cloudflare-workers-ai-token"
   CITENSE_GROQ_API_KEY = "optional"
   CITENSE_GEMINI_API_KEY = "optional"
   ```

4. **Deploy**. The first start downloads the search and fact-checking models (about a minute).
5. **App settings → General → Custom subdomain**: choose a name, e.g. `citense` → `https://citense.streamlit.app`.

## 4. Pre-generate the demo (recommended)

Run this once from your computer with the same secrets in your `.env` (`CITENSE_DATABASE_URL` pointing at the
production database). It writes the demo library, its paper reports and some comparisons into the database, so
the first visitors get instant results and spend no AI quota:

```bash
citense warm --samples --pairs 10
```

It is safe to re-run; finished results are skipped.

## Any Docker host

```bash
docker build -t citense .
docker run -p 8501:8501 -e CITENSE_PUBLIC=1 -e CITENSE_DATABASE_URL=... \
  -e CITENSE_LLM_ACCOUNT_ID=... -e CITENSE_LLM_API_KEY=... citense
```

## Environment variables

| Variable | Purpose |
|---|---|
| `CITENSE_PUBLIC` | `1` = public mode (private temporary library per visitor, shared read-only demo library) |
| `CITENSE_DATABASE_URL` | Postgres URL. Empty = a SQLite file (local use) |
| `CITENSE_UPLOAD_TTL_HOURS` | How long visitor uploads are kept (default 24, `0` = keep) |
| `CITENSE_LLM_ACCOUNT_ID`, `CITENSE_LLM_API_KEY` | Cloudflare Workers AI (primary model) |
| `CITENSE_GROQ_API_KEY`, `CITENSE_GEMINI_API_KEY` | Optional free fail-over providers |
| `CITENSE_AUTOLOAD_DEMO` | `1` = load the sample library when the shared library is empty (implied by public mode) |
| `CITENSE_QUESTIONS_PER_HOUR` | Per-visitor limit on new questions (default 40) |
| `CITENSE_JOBS_PER_HOUR` | Per-visitor limit on reports, comparisons and reviews (default 12) |
| `CITENSE_IMPORTS_PER_HOUR` | Per-visitor limit on arXiv imports (default 30) |
| `CITENSE_MAX_CONCURRENT_QUESTIONS` / `CITENSE_MAX_CONCURRENT_JOBS` | How many run at once (default 6 / 2) |

Visitors keep their library across reloads through the `?w=` token in the address; bookmarking the page brings
it back until it expires. Each visitor can upload up to 15 papers (25 MB each).

## Capacity

See [`LOAD_TESTING.md`](LOAD_TESTING.md). In short: with 500 simulated visitors at once on a 2-CPU machine,
nothing failed. Cached results stayed fast, and new AI work was capped at what the free model quotas allow,
with a clear "busy" message beyond that.

