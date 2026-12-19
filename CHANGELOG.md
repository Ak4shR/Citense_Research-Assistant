# Changelog

## Phase 4 — Research workspace

- Stream progress before checked answers. Redact operational details and reject malformed quota responses.
- Add project activity, explicit notes, a reference map, appearance controls and a keyboard command menu.
- Connect result rows to passages and withhold unverified values. See [screenshots and measurements](docs/quality/README.md).

## Phase 3 — Verification and retrieval

- Added [metered Workers AI evaluations and paired results](evals/PHASE3.md) on public demo papers.
- Tightened source checks, routed non-research requests, improved follow-up and report ranking, and skipped unnecessary refusal checks.
- Restricted hosted inference to direct Workers AI and Groq with operator-confirmed zero data retention. Saved results rebuild on next use.
- Five mandatory cases now pass. C3 remains release-blocking until verified streaming ships.

## Phase 2 — Research evaluation baseline

- Added a checksum-pinned public paper downloader, 55 core questions, 15 paraphrase families, 15 conversations and 52 labelled routing examples.
- Recorded the [offline baseline](evals/baseline/results.md) for the five demo papers, including report citation relevance and confidence intervals.
- Added six mandatory verification checks and a pull request evaluation job. All six checks currently fail on the audited application.

## Phase 1 — Audit

- Reviewed the deployed application and repository at `a3a1737` and ran existing tests against local fakes and PostgreSQL. No application code changed.
