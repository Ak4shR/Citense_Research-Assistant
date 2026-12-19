# Citense release readiness

**Hold production.** The stack is open for review. No production merge, schema migration, reindex or provider change was performed. Evidence below distinguishes local verification from hosted verification. A row stays incomplete if any part still needs proof.

## Research jobs and visual refresh

[Visual comparison and smoke checks](highlighter/README.md) cover the new job and design branches. The migration in `supabase/migrations/20261220000000_work_items.sql` is required for hosted jobs. Apply only after review. Roll back both app deployments together if a preview fails. Leave the additive, access-restricted tables intact until queued work is no longer needed. No new credentials are required for installations that already have the service role. Hosted evaluation on the shared account is paused.

## Phase 4

| Requirement | Status | Evidence and gaps |
|---|---|---|
| C1–C3 and H1–H3 | Done locally | [Six mandatory cases](quality/offline.md). C3 streams progress and only emits checked text. |
| Every audit and security finding fixed with a regression | Incomplete | [Threat model](../SECURITY.md), quota, agent error, verification, import and access tests. A full finding-by-finding retest, parser isolation and adviser checks remain. |
| Isolation, quotas, headers and uploads | Incomplete | [20 local database tests](quality/tests.md), malformed quota, content signature, size, encrypted file and concurrent duplicate tests. Uploaded copies at different storage paths can leave redundant objects. Legacy paper IDs are outside digest deduplication. |
| External timeouts, backoff, fallbacks, health | Incomplete | API health and optional DB check, provider retries and browser timeouts. Ambiguous writes deliberately avoid replay. No live inference health probe. Verify all remote failure paths and protected fallback before production. |
| Job recovery | Incomplete | Interrupted report retry regression passes. There is no durable worker lease for an abruptly terminated PDF import. |
| Dashboard and research notes | Done locally | [Five demo papers](design/project-v2/implemented-1280.png), project Ask drafts, explicit costs and notes, activity counts from existing records, method grouping, timeline and filters. No invented reading history. |
| Reference graph | Incomplete | On-demand directed graph, accessible list, incoming matches, page evidence and optional public-ID corroboration. Bibliographies can be incomplete. The [demo graph](quality/projects/graph-1280.png) shows reciprocal matches. Live Scholar corroboration and large-library usability review remain open. |
| Comparison and reports | Incomplete | Cited cells, timeline, conditional percentage chart and keyboard table, citations and verified status. Numerical agreement is shown. General semantic agreement and contradiction detection remains unverified. |
| Design, keyboard and mobile coverage | Incomplete | [Screenshots across three widths](quality/README.md), self-hosted type, appearance switch, command menu, loading and feedback, PDF controls and split evidence. No timed onboarding study or complete manual WCAG 2.2 AA review. [Implemented scenarios](quality/README.md#implemented-dashboard-scenarios) cover all requested sizes with fixture metadata. |
| Lighthouse goals | Done locally | Six routes measured in light and dark. All scored 100/100/100 in [local runs](quality/README.md). Tests use fake data, simulated mobile and warm local services. Final accessibility adjustments postdate these runs. |

## Phase 5

| Requirement | Status | Evidence and gaps |
|---|---|---|
| Python integration, property and regression tests | Done locally | [669 passed](quality/tests.md), including agents, service, API, generated citation ranges and sanitizer inputs. |
| Coverage | Done locally | [Per-module results](quality/tests.md). Aggregate above 85%. Some modules remain below 85%. |
| Database and concurrent access | Done locally | 20 schema tests against PostgreSQL and pgvector. No migration needed. Concurrent import and quota cases use local fixtures. |
| Web unit, browser, accessibility and visual tests | Done locally | 24 Vitest and 16 Playwright passes. Guest, simulated email callback, deletion, upload, question, evidence, comparison, discovery, settings, report retry, notes, theme and keyboard. Serious and critical axe checks on sampled pages. |
| Request and response contracts | Incomplete | Browser assertions cover the Ask POST and its actual event stream. Broader endpoint schemas still need independent contracts. |
| Resilience, abuse and output safety | Incomplete | Local provider and validation tests, inert markup, untrusted PDF sanitization, cross-account tests and loopback load script. The injection PDF test checks sanitizer behavior, not every possible model response. |
| CI and dependencies | Incomplete | [Tests](../.github/workflows/ci.yml) and [research gates](../.github/workflows/evals.yml). Python runtime requirements and npm dependency audits passed locally. See [PR 4](https://github.com/Ak4shR/Citense_Research-Assistant/pull/4) and [PR 5](https://github.com/Ak4shR/Citense_Research-Assistant/pull/5) for live check status. |
| Block merges on failed checks | Done | Main branch ruleset 29985637 requires 13 GitHub Actions checks, including the OS/Python matrix, API, database, load, web, browser and evaluation jobs. The stack must reach main with these check names present. |
| Every fix developed test-first | Incomplete | Several failures reproduced before fixes. No complete red/green history for each individual edit. |

## Phase 6

| Requirement | Status | Evidence and gaps |
|---|---|---|
| Environment, rollback, architecture, run guide and changelog | Done | [Configuration](ENVIRONMENT.md), [rollback](ROLLBACK.md), [README](../README.md), [changelog](../CHANGELOG.md) and [decisions](../DECISIONS.md). |
| Protected preview verification | Incomplete | Vercel reported successful deployments on PRs 3 and 4. Preview redirects to Vercel sign-in. No deployment protection changed. See checklist below. |
| Remaining real-model benchmark | Incomplete | Manual runs only. No new quota consumed. See analysis below. |

## Preview smoke checklist

Use the web and API links attached to the same revision in GitHub. Confirm the web build targets the corresponding API and an isolated test database before write operations. Never use the production account for destructive checks.

| Check | Result |
|---|---|
| Web home, login and API health | Phase 4 preview returned HTTP 302 for each. Vercel login confirmed. Application response unverified. |
| Guest, email sign-in, settings, sign-out and deletion of a disposable user | Local fake pass. Protected preview pending. |
| Five demo papers, report, checked answer, exact PDF passage and compare | Local fixture flows pass. Protected preview pending. |
| New project, upload twice, interrupted import, report retry and notes cost | Local duplicate, failure and cost checks pass. Serverless termination recovery pending. |
| Light and dark layouts, keyboard, command menu and accessible chart fallback | Sampled locally. Manual preview review pending. |
| Quotas and isolation | Local fixtures only. Do not exhaust shared live quotas. Check Supabase Security Advisor and Performance Advisor in the target project. |
| Groq fallback | Pending operator confirmation of organization-wide Zero Data Retention and preview configuration. Use public demo material only. |
| Production decision | Hold pending authenticated smoke tests and unresolved evidence, resilience and CI checks. |

## Hosted error analysis

The stored Phase 3 candidate has 17 graded cases. Running the local diagnostic over the saved contexts identified six wrong answers. R1, D7, S7 and M1 lacked expected passages in visible context. C4 and C5 had the expected evidence at ranks 2 and 6 respectively, leaving generation or grading as the cause. These are four retrieval misses and two unresolved downstream errors. The baseline has the same breakdown. No causal conclusion about model quality follows from these six cases.

The revised full run has no completed core answers in this checkout. To resume manually, run `sh evals/real.sh revised --full` from the repository root. Repeat the same command after the daily allowance resets. Preserve the ignored meter and results folders. Run `python -m evals.diagnose revised` for the error breakdown. The 5,000-neuron local daily cap is shared by the evaluation modes. Do not automatically schedule runs. No live index or embedding migration is approved.
