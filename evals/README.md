# Citense research evaluations

See the [quote-mode refusal investigation](QUOTE_REFUSALS.md) for the paired offline results and the saved-passage control.

See the [Phase 3 paired results and opt-in real-model instructions](PHASE3.md).

From the repository root, use Python 3.12 with the existing API requirements and pytest installed. The recorded run used pypdf 7.4.1. Run the entire evaluation with one command.

```sh
python -m evals
```

The first run downloads five versioned public papers from arXiv. To prepare the corpus separately, run `python -m evals.download`. Each PDF must pass its signature and SHA-256 checks before being saved and on every reuse. The initial pins were calculated from the downloaded versions after inspecting the paper identities. They detect subsequent changes, not independent publisher authentication. Investigate a mismatch before changing a pin. Only the public PDF fetch requires network access. The local corpus and generated results are ignored by Git.

Read [the Phase 2 baseline](baseline/results.md) or [the machine-readable data](baseline/results.json). New runs write `evals/results/results.md` and `evals/results/results.json` without replacing the baseline. A completed red run exits 1. Exceptions, missing evidence anchors and missing outcomes also fail the command. The pull request workflow in `.github/workflows/evals.yml` publishes both files even on a red evaluation. GitHub must require the evidence job for branch protection to prevent merging.

## What is measured

The runner exercises the current cloud service, PDF parsing and indexing, retrieval, Ask events, conversation storage, checks and report agents. It injects the existing FakeSupabase, FakeModels, FakeScholar and ExtractiveClient. No API keys, live judge, external database or model downloads are used. Quota limits are disabled on the isolated fake runtime so a test run can exceed an hourly window. Application defaults are unchanged.

This is an offline regression baseline. The fake database approximates PostgreSQL ranking, embeddings are hashed and the reranker is lexical. Quote mode skips learned history condensation and uses deterministic query expansion. It does not predict production LLM quality. Before using these scores for free-form generated answers, add independently labelled semantic support cases. Do not compare a hosted run directly with this baseline.

- `papers.json` maps the five demo papers to arXiv versions and checksums. References use one-based PDF page numbers.
- `gold.psv` has 40 single-paper questions, short reference answers, reference sections and evidence phrases. `extra.json` combines two existing references per multi-paper case and supplies ten unanswerable questions. The expected response for each unanswerable case is an explicit insufficient-evidence refusal with no invented answer. The 45 answerable cases include five vague and five multi-paper questions.
- Single-paper questions use their selected paper. Multi-paper questions search the whole library. For each of 15 conversations, the first turn identifies the paper or pair, then the second uses the saved conversation and all five papers. The second turn must find the intended evidence and answer the referenced question. No target ID is passed to the retriever for follow-ups.
- `routes.json` contains 52 labelled messages. The harness uses returned route metadata when available, otherwise actual retrieval or validation rejection. A paper question diverted from search is counted separately. General questions should invite explicit opt-in for a labelled explanation. This run measures classification only.
- Timings are local wall-clock milliseconds. The runner records observed Ask generation and streaming calls, query transformation calls and latency, retrieval counts and optional route timing. No dedicated router exists at baseline, so route timing is null. The totals exclude conversation setup, synthetic blocker fixtures and report generation. They do not estimate hosted latency.

## Score definitions

| Metric | Calculation |
|---|---|
| Recall@5 and @6 | Fraction of required passages found among the first k returned contexts, averaged over questions. A match needs the paper, page and normalised phrase. Six is the current context limit. |
| MRR@6 | Mean reciprocal rank of the first matching passage, with misses scored zero. |
| Answer correctness | Each required paper must contribute a supported excerpt containing all concept groups in `concepts.json`. Alternatives within a group are separated by a pipe. This allows the right answer on a different page. |
| Citation precision | Fraction of individual marker–excerpt pairs where the normalised excerpt occurs in the cited full chunk. |
| Faithfulness | Fraction of output quote bullets supported by at least one citation. Uncited bullets fail. With one marker per bullet, precision and faithfulness coincide. |
| Refusal | Explicit insufficient-evidence status, reported separately for answerable and unanswerable cases. Errors fail the run. |
| Consistency | For each family of 4–5 prompts, take the fraction of unordered pairs where both retrieve all targets at five or both answer correctly. Average families equally. Consistently wrong answers earn no credit. |
| Report relevance | Of citations in visible report sections, fraction in the right paper and hand-labelled reference pages in `reports.json`, excluding incompatible headings in `metrics.relevant`. This is a location proxy, not semantic adjudication of every sentence. Empty sections are tracked separately. |

A quote may be supported but unrelated to the question. Normalisation folds case and punctuation, so this scorer cannot certify exact punctuation, mathematical notation, negation across excerpts or numerical fidelity in free-form prose. Missing alternative evidence pages can lower recall. Scores are most useful paired by case ID, keeping the paper versions and annotations fixed.

Intervals use Wilson bounds for binary observations and 3,000 seeded cluster-bootstrap samples for the remaining metrics. Resampling units are questions, conversations, paraphrase families or papers. With five papers and only ten unanswerable questions the uncertainty remains substantial. The intervals describe variation in this sample, not hosted model randomness.

## Required release checks

| Case | Required outcome |
|---|---|
| C1 | An explicit unsupported verdict cannot be overridden by word overlap. |
| C2 | Drop the unsupported short claim while retaining the supported one. |
| C3 | No rejected draft text reaches the public Ask token stream or the final answer. |
| H1 | Keep only the independently supporting citation. |
| H2 | Accept the supported low-overlap paraphrase. |
| H3 | Malformed judge items cannot crash verification or grant automatic support. |

These checks use scripted verdicts with the existing FakeLLM. No LLM judges the evaluation. All six must pass regardless of aggregate scores. Keep the failing baseline intact when fixing the application. Run `python -m pytest tests/test_evals.py` to test the harness without any PDFs.

For Phase 4, prioritise verification fixes, pair the C3 streaming change with real progress stages, and implement the split evidence workspace last.
