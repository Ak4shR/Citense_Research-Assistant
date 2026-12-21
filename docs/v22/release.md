# Citense v2.2 candidate review

Base `9412cdf`. Each pull request targets main independently. Nothing is merged. No migration, re-index, new provider, key or paid service. Deploy observability first and keep provider settings unchanged. Revert the relevant squash commit to roll back.

## Recommended order

1. [#30 Measure cloud search and verification stages](https://github.com/Ak4shR/Citense_Research-Assistant/pull/30)
2. [#40 Search first and progressively show a checked lead](https://github.com/Ak4shR/Citense_Research-Assistant/pull/40) · [Rollout](https://github.com/Ak4shR/Citense_Research-Assistant/blob/fix/answer-latency/docs/answer-latency.md)
3. [#32 Serve checked answers for public project starters](https://github.com/Ak4shR/Citense_Research-Assistant/pull/32)
4. [#31 Overlap bounded searches](https://github.com/Ak4shR/Citense_Research-Assistant/pull/31) only if residual fan-out warrants it.
5. [#34 Prefer explicit author caveats for named methods](https://github.com/Ak4shR/Citense_Research-Assistant/pull/34)
6. [#35 Separate verified sentences from discarded draft text](https://github.com/Ak4shR/Citense_Research-Assistant/pull/35) · [Screenshots](https://github.com/Ak4shR/Citense_Research-Assistant/tree/02c140658843c78b52c7a5cbbf67b33fcaec7c53/docs/v22/checks)
7. [#36 Plan the reading workspace in both themes](https://github.com/Ak4shR/Citense_Research-Assistant/pull/36) · [Mockups](https://github.com/Ak4shR/Citense_Research-Assistant/tree/db4063e224effe6518a8522558ab694856c7e898/docs/design/prism)
8. [#37 Lead with one source-linked comparison](https://github.com/Ak4shR/Citense_Research-Assistant/pull/37) · [Screenshots](https://github.com/Ak4shR/Citense_Research-Assistant/tree/fdb2c19b548dc1716da006444e9dcaace2ce2f23/docs/v22/landing)
9. [#38 Bring projects and evidence into one reading workspace](https://github.com/Ak4shR/Citense_Research-Assistant/pull/38) · [Screenshots](https://github.com/Ak4shR/Citense_Research-Assistant/tree/d378677cfb705b774b9f8aae14d990d5fc6cc56b/docs/v22/workspace)
10. [#39 Release evidence and remaining gates](https://github.com/Ak4shR/Citense_Research-Assistant/pull/39)

## Latency and quality

### Production baseline, 21 December

One operator-supplied ColBERT dataset question took 61,800 ms. Transforms occupied 26,258 ms (42.5%), generation 14,211 ms (23.0%), routing 1,259 ms, reranking 167 ms and local verification 12 ms. The remaining 19,893 ms (32.2%) includes unreported work. The hosted judge runs outside the 12 ms. Database search was not timed individually. API region cle1, database eu-central-1. The observation does not establish provider ranking, a cold-start penalty or p50/p95.

Release #30 in isolation and collect a new sample before #40. Skip #33, which spends both planner calls. On #40, strong interactive retrieval skips both. Weak retrieval waits for initial results before spending one rewrite call. Explicitly cited opening sentences may receive a separate strict judge call during writing. The remainder shares one batch. This may increase judge load. No writer switch or live measurement yet. GitHub and preview build checks passed for #30 and #40. Production log access still returns 403.

On #40 the local Python suite passed 725 tests with five skips, the web suite passed 37 unit and 31 browser tests, and all seven offline gates passed. The quote-mode quality figures below were unchanged. The fake writer can be paused until the first checked callback fires. This verifies event ordering only.

### Historical offline sensitivity tests

The following figures predate the production trace and do not predict deployed latency. They exclude #40.

Twenty serial first-turn requests for the same hybrid retrieval question per branch. Values in each cell are p50 / nearest-rank p95 milliseconds. Each experiment starts from main. The instrumentation column isolates added measurements. Search and planning use their own independent branches. Dashes mean the measurement was unavailable. Changes in an unrelated stage illustrate timing noise. Nested durations overlap.

| Stage | Main | #30 instrumentation | #31 search | #33 planning |
|---|---:|---:|---:|---:|
| checked | 276.45 / 283.49 | 278.36 / 283.88 | 205.04 / 211.05 | 233.24 / 237.27 |
| generate | 47.2 / 48.9 | 47.45 / 48.9 | 47.65 / 48.8 | 47.5 / 48.8 |
| generate_first | — | 18.8 / 18.8 | — | — |
| hyde | — | 30.0 / 30.0 | — | — |
| judge | — | 30.2 / 30.3 | — | — |
| query_transform | 58.65 / 60.2 | 58.75 / 60.2 | 58.2 / 60.1 | 30.2 / 30.2 |
| retrieve_embed | 0.2 / 0.3 | 0.3 / 0.3 | 0.1 / 0.1 | 0.1 / 0.1 |
| retrieve_metadata | — | 0.9 / 0.9 | — | — |
| retrieve_rerank | 0.1 / 0.1 | 0.1 / 0.1 | 0.0 / 0.1 | 0.0 / 0.0 |
| retrieve_search | 108.8 / 112.9 | 110.6 / 113.8 | 40.6 / 41.2 | 96.15 / 99.0 |
| retrieve_search_1 | — | 22.6 / 23.1 | 19.9 / 21.1 | — |
| retrieve_search_2 | — | 22.4 / 23.0 | 21.0 / 22.3 | — |
| retrieve_search_3 | — | 22.25 / 23.2 | 20.4 / 22.1 | — |
| retrieve_search_4 | — | 22.2 / 22.9 | 19.75 / 19.9 | — |
| retrieve_search_5 | — | 22.55 / 22.8 | 19.8 / 19.9 | — |
| rewrite | — | 30.1 / 30.1 | — | — |
| route | 30.04 / 30.09 | 30.05 / 30.08 | 30.02 / 30.03 | 30.02 / 30.04 |
| save | — | 0.33 / 0.37 | — | — |
| total | 276.84 / 283.82 | 278.75 / 284.28 | 205.14 / 211.14 | 233.33 / 237.36 |
| verify | 0.8 / 1.3 | 0.8 / 1.0 | 0.2 / 0.4 | 0.2 / 0.3 |

No follow-up condensation on these first turns. The first private fragment stays private. Checked measures a server event, before persistence, not browser paint. Prior to #40 the UI waited for the completed answer. The provider judge remains batched to avoid more calls and inconsistent cross-sentence verdicts. No partial model text, relaxed verification, speculative cache of user content or silent reduction in retrieval depth. Search preserves ordered results with at most three readers and two parallel groups per process. Planning overlaps two existing calls only with an eligible primary and available capacity. Watch concurrent fallback and rate limits on real traffic. Do not add the two savings.

### Special cases

| Local experiment | Before ms | After ms | Verification |
|---|---:|---:|---|
| Public starter path, 21 calls | 34.26 / 35.05 | 0.26 / 0.31 | Three exact first-turn prompts, reviewed answers and fresh page-text checks |
| Self-RAG demerits, 20 repeats | 58.09 / 58.53 | 3.33 / 3.66 | Expected caveat on page 11 found 0 → 20 times |

Both use real pinned demo PDFs with local fake storage. Full page transfer costs are unknown. The second row is one regression case repeated, not a general accuracy estimate. Direct answers cover explicit first-person limitations in a uniquely named paper. Other questions fall back to normal retrieval. No guarantee of exhaustive limitations or multilingual coverage.

### Guardrails

| Offline proxy | Main | Individual speed and answer branches |
|---|---:|---:|
| Correctness | 19/45 | 19/45 |
| Citation precision | 92.2% | 92.2% |
| Faithfulness | 92.2% | 92.2% |
| Correct refusals | 10/10 | 10/10 |
| Over-refusal | 2/45 | 2/45 |
| Report citation relevance | 57.7% | 57.7% |
| Blocking cases | 7/7 | 7/7 |

Hash embeddings and quotes do not test real model behaviour. Tied ranks varied with generated IDs (recall@5 50.0–51.1%, MRR@6 35.1–35.2%). Fixed UUID replay yielded 50.0%, 57.8% recall@6 and 35.1% MRR@6 for main, starters, planning, limitations and verification copy. The concurrent search branch matched its ordinary baseline. End-to-end API cases separately exercise paths bypassed by the core offline suite. Limited quote-mode correctness and weak follow-up correctness (13.3%) remain concerns. No quality claim for a combined build.

### How to verify after rollout

1. Run `python -m scripts.ask_benchmark`, `python -m evals` with local demo PDFs and `python -m evals.regression`. Rerun the full CI matrix on the combined release before enabling production traffic.
2. Collect ordinary traffic only. Follow `docs/request-timing.md`. Split first-process requests from warm requests, prepared hits from generated responses, and errors from successes. Pipe sanitized JSONL to `python -m scripts.ask_percentiles`. Report counts. Compare with host cold-start records and browser timings. The process flag excludes platform queue and imports.
3. Require first verified paint near 2 s, checked completion p50 ≤5 s and p95 ≤10 s. Inspect provider errors, database load and the share of checked answers. Roll back a concurrency change if saturation or failures increase. Keep re-indexing on hold.

## Interface

#38 now paints the full desktop rail, including the part of a long page below the initial viewport. The updated screenshots include this correction. The mobile Lighthouse numbers below are from the original workspace run. The second #36 design is a proposal only. Await approval before implementing it.

Local production build, fake API and bundled sample library. Screenshots at 360, 768 and 1280 pixels cover both palettes. The landing comparison uses vetted published scores. Workspace screenshots are test fixtures, not live project data.

| LCP ms | Light before → after | Dark before → after |
|---|---:|---:|
| Home | 625 → 622 | 621 → 618 |
| Featured demo | 616 → 616 | 617 → 617 |
| Library | 924 → 666 | 924 → 924 |
| Project | 1135 → 1087 | 1139 → 1086 |
| Paper | 1225 → 1224 | 1374 → 1224 |
| Compare | 1383 → 1388 | 1383 → 1391 |
| Settings | 901 → 933 | 624 → 933 |

All rows scored 100/100/100 for performance, accessibility and best practices in each run. Largest observed CLS 0.021 → 0.014, maximum TBT 3 → 0 ms. Home, project and compare scroll p95 17 → 17 ms with no sampled intervals above 50 ms in either theme. Recheck the slower dark settings load and the small comparison increase on hosted builds. No statistical trend from a single run.

Lighthouse figures are individual mobile lab runs. Paper and comparison reloads measure initial views. Ask is a tab, so a reload measures the project. No separate Ask navigation score, field Core Web Vitals, physical device measurements or INP. TBT cannot establish INP. A short automated scroll under 4× CPU slowdown samples rendering only. A perfect automated accessibility score does not certify WCAG conformance.

The rail reduces switching between visible projects from two clicks to one. Comparing five ready papers takes two clicks instead of six from Overview, with explicit confirmation via Compare. These are control counts, not timed usability studies. Project activation via keyboard and selection before starting work are covered. A 360px regression caught the title at y=40 behind a 64px header. The test now requires it to clear the header.

## Validation and open checks

Baseline 721 Python checks with 90% line coverage, 36 Vitest and 31 browser tests. See each PR for branch-specific tests. Local workspace checks include axe, visual comparisons and keyboard navigation. Screenshots and raw lab scores are linked above. GitHub Actions and Vercel previews have separate status. Vercel returned a deployment rate-limit notice on later branches. Recheck both previews after quota reset, confirm the intended deployment, and verify real-device interaction and live latency before declaring readiness.
