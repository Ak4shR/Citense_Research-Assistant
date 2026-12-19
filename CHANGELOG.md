# Changelog

## Phase 2 — Research evaluation baseline

- Added a checksum-pinned public paper downloader, 55 core questions, 15 paraphrase families, 15 conversations and 52 labelled routing examples.
- Recorded the [offline baseline](evals/baseline/results.md) for the five demo papers, including report citation relevance and confidence intervals.
- Added six mandatory verification checks and a pull request evaluation job. All six checks currently fail on the audited application.

## Phase 1 — Audit

- Reviewed the deployed application and repository at `a3a1737` and ran existing tests against local fakes and PostgreSQL. No application code changed.
