# Load testing and capacity

## What limits a free deployment

A public Citense on free hosting has three ceilings, in this order:

1. **Free AI quotas.** Every new answer, report or comparison needs hosted-model calls. Cloudflare's free tier
   gives 10,000 neurons a day, Groq's free plan about 1,000 requests a day, and Gemini's free tier is rate
   limited. Together that is roughly a few hundred to a couple of thousand *new* AI answers a day. Nothing
   on a free plan is unlimited.
2. **One small server.** Streamlit Community Cloud runs one container per app (up to 2 CPUs and about 2.7 GB of
   RAM), with no horizontal scaling. Every visitor holds a WebSocket session on it.
3. **The free database.** Supabase and Neon free tiers limit storage and connections; Citense uses one
   long-lived connection per server, so connections are not the bottleneck.

So "a million requests at once" is not reachable on free hosting. No free host gives you the hundreds of
servers and paid model throughput that would need. What Citense does instead is **degrade gracefully**: it
serves what it can from caches, queues a little, and tells everyone else plainly to try again, without
crashing or failing a request.

## How Citense protects itself (`citense/limits.py`)

| Mechanism | What it does | Default (env var) |
|---|---|---|
| Per-visitor rate limits | Sliding window per session | 40 questions/h (`CITENSE_QUESTIONS_PER_HOUR`), 12 reports, comparisons or reviews/h (`CITENSE_JOBS_PER_HOUR`), 30 arXiv imports/h (`CITENSE_IMPORTS_PER_HOUR`) |
| Concurrency caps | At most N heavy jobs at once; a short queue; overflow is told "busy" immediately | 6 questions (`CITENSE_MAX_CONCURRENT_QUESTIONS`), 2 agent jobs (`CITENSE_MAX_CONCURRENT_JOBS`) |
| Shared answer cache | The same question on the demo library is answered once for everyone (6 h) | 512 answers |
| Saved reports and comparisons | Generated once, stored in the database, reused by every visitor | always on |
| Single-flight | 20 visitors opening the same new report trigger one agent run | always on |
| Pre-generation | `citense warm --pairs 10` fills the demo library's reports and comparisons before launch | run once |
| Incremental indexing | An upload re-indexes only that paper; embedding happens outside the index lock | always on |

None of this applies to the CLI or to a copy running on your own machine.

## The load test (`scripts/loadtest.py`)

**Service mode** runs many simulated visitors against the real application in one process: sessions, hybrid
search, fact-checking, limits and caches. A simulated hosted model sleeps 1.5 s per call (±20%) and allows 8
calls at once. Each visitor loops over a weighted mix of actions with 0.5–2 s pauses:

* a new question (unique each time),
* a common question someone else may already have asked,
* browsing the library,
* opening a paper report,
* uploading a paper.

```bash
python scripts/loadtest.py --users 500 --duration 60
```

**HTTP mode** hits a running deployment's health check and page shell:

```bash
python scripts/loadtest.py --mode http --url https://your-app.streamlit.app --users 100 --duration 30 --mixed
```

Use HTTP mode against a **staging** copy, not someone else's infrastructure, and keep runs short: Community
Cloud may throttle an app that saturates its CPU.

## Results

Measured on a 2-CPU, 7 GB Linux machine (about the size of a Community Cloud container), 60-second runs, demo
library of 8 papers. Reports were generated during the run (no warm-up), which is the worst case.

| Visitors at once | Actions served | Throughput | Errors | New AI answers | Browse p95 | Cached answer p50 |
|---|---|---|---|---|---|---|
| 50 (30 s) | 288 | 4.7/s | **0** | 77 (none refused) | 72 ms | 2 ms |
| 200 | 4,924 | 71/s | **0** | 180 answered, 1,140 told "busy" | 7 ms | 2 ms |
| 500 | 13,608 | 197/s | **0** | 176 answered, 3,533 told "busy" | 102 ms | 4 ms |

How to read this:

- **Nothing crashed and no request failed** at any level. Browsing, cached answers, saved reports and uploads
  stay fast even at 500 simultaneous visitors.
- **New AI answers are capped at about 3 per second** by design. That is about what the free model quotas can
  sustain anyway. Above it, extra questions get an immediate "very busy, try again in a minute" message instead
  of a 30-second hang.
- **Reports** take about 30 seconds the first time (many model calls). After that every visitor gets the
  saved copy in milliseconds, which is why `citense warm` should be run before launch.

Realistically, a free deployment comfortably serves **dozens of people using it at the same moment**, and
**thousands of visitors a day** who mostly read the demo reports and comparisons. Free AI quotas, not the
server, cap new questions at a few hundred to a couple of thousand a day.

## Going beyond free

To serve far more than that, the architecture would change rather than the code paths:

- Run Citense's service layer behind an API (FastAPI) on an autoscaling container platform, with several
  replicas sharing Postgres. The answer cache and limits would move to Redis.
- Put the vector index in the database (pgvector) instead of each server's memory.
- Use paid model throughput, or self-host a model on GPUs.
- Put a CDN in front of the static pages and saved reports.
