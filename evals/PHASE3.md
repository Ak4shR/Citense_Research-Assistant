# Phase 3 evaluation

**Release blocked by C3.** Rejected draft text can still reach the client before final verification. All six checks stay mandatory. C1, C2, H1, H2 and H3 now pass. Pair C3 with progress stages in Phase 4.

## Paired results

[Per-question counts, ranks and aggregates](phase3.json) compare the original application with the Phase 3 candidate. The real panel uses the first 17 IDs fixed in [real.py](real.py) before changes, with 12 answerable questions and five unanswerables. The full offline set has 45 and ten respectively. Compare changes within each column pair. Offline support is an extractive proxy.

| Metric | Offline 55 before → after | Offline matched 17 before → after | Cloudflare 17 before → after |
|---|---:|---:|---:|
| Recall@5 | 51.1% → 51.1% | 37.5% → 37.5% | 45.8% → 45.8% |
| Recall@6 | 57.8% → 57.8% | 45.8% → 45.8% | 45.8% → 45.8% |
| MRR@6 | .353 → .353 | .264 → .264 | .333 → .333 |
| Answer correctness | 42.2% → 42.2% | 25% → 25% | 50% → 50% |
| Citation precision | 90.3% → 90.3% | 91.7% → 91.7% | 29/33 → 30/32 |
| Faithfulness | 90.3% → 90.3% | 91.7% → 91.7% | 28/31 → 29/30 |
| Over-refusal | 4.4% → 4.4% | 16.7% → 16.7% | 0/12 → 0/12 |
| Correct refusal | 0/10 → 0/10 | 0/5 → 0/5 | 5/5 → 5/5 |

Only R2 and C5 changed support counts. R2 gained an explicit supporting citation. C5 lost a compound statement where neither passage supported the whole claim. The sample is too small to establish a population gain. The [grading prompt](grade.py) uses Scout in a separate request per sentence and passage after batched grading proved inconsistent. Both sides use the same final grader. A supported sentence needs at least one passing citation. Correctness additionally requires the expected concepts from each target paper. Manual checks of A1 and R2 agreed on support and C5 showed the split-evidence issue. The grader shares the generator's model family and can make correlated errors.

## Stage checks and decisions

- The 52 labelled routing examples improved from 12 to 52 correct with zero of 12 research questions diverted. All candidate examples resolved locally. HTTP 429 stopped fresh router inference. The model fallback has fixture coverage only. There is no live estimate of its accuracy or latency.
- Real-model retrieval on the first paraphrase in each family gained one top-five hit (7/15 to 8/15). Nine follow-ups with recorded first turns retained 5/9 gold hits and improved intended-paper contexts from 37/54 to 50/54. Offline follow-up recall rose from 20% to 26.7% and correctness from 6.7% to 13.3%. Full offline paraphrase consistency stayed at 5.6%. Retain query hints pending stronger evidence.
- Narrowing two multi-paper questions to named papers retained only 1/4 gold hits. No restriction shipped. A proposed 0.02 single-paper cutoff would reject D7, S7 and A7. Keep current thresholds. Exact refusals now skip the judge.
- Across 35 report sections, relevant real retrieval contexts rose from 110 to 113 of 210. This measures retrieval only. Offline generated report citation relevance rose from 54.1% to 58.2%. Restrict section preference to overviews after broader changes hurt setup relevance.
- Ask used 102 → 97 logical provider calls and an estimated 2,148 → 1,910 neurons, excluding indexing and evaluation grading. The median sum of original provider request durations per question was 6.68 → 6.47 seconds. Parallel requests can overlap. These are replay estimates, not end-to-end timings.
- The hosted configuration retains Scout for answers, checking and ambiguous intent, BGE base English embeddings and BGE reranking. No alternate provider was benchmarked head to head. No new keys or schema changes. The hosted service requires explicit Groq ZDR confirmation and excludes Gemini. Saved result version cloud-4 triggers rebuilds on demand.

## Reproduction

Use the offline setup in [README](README.md), a repository-local .venv, and Node 22. Run the downloader first. Only use public demo inputs, a Workers Free account and one process at a time. Node loads the ignored root .env.eval and passes only CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN to Python alongside runtime settings. No production database is contacted. The index uses FakeSupabase with real Workers AI inference.

```sh
python -m evals.download
sh evals/real.sh candidate
for stage in routes search turns reports; do
    sh evals/real.sh candidate --probe "$stage" || break
done
sh evals/real.sh candidate --replay
```

Labels name output directories, **they do not switch application versions**. For a fresh baseline run the harness against the original application (commit ad86d4a introduced the metered runner, use the current evaluation code for identical grading). Use baseline in place of candidate first. The turns probe reads saved baseline answers. The offline field in summary.json always references Phase 2. Run python -m evals separately for current offline results.

Add --full for all 55 or --regrade for saved answers. Repeat the same command after a pause (exit 2). Cached successes in ignored evals/.meter are reused by request digest. Raw public examples and timing events stay in ignored evals/results. Replay refuses cache misses. Provider requests are serialized at least 1.1 seconds apart with a local 5,000-neuron UTC daily budget and a 500-neuron reservation per pending call. This local estimate cannot see other workloads. [Cloudflare pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/) gives a shared 10,000 free neurons per day. See [data handling](https://developers.cloudflare.com/workers-ai/platform/data-usage/) and [Groq controls](https://console.groq.com/docs/your-data).

The candidate reused recorded responses to identical requests. The 429 prevented completing a fresh full run. No measurements here cover deployed database ranking, real Groq fallback or generated real-model reports.
