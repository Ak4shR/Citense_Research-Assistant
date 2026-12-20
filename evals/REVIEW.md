# Router and answer review

Commit 327b2c1 freezes 74 new single-turn examples before classifier edits. They were authored in the same review that had seen the previous rules, so this is not a blind external validation. Do not tune prompts or rules on these messages. The project contains all five demo papers. A diversion is any of the 24 paper requests assigned another route. The offline fallback alone got 24/74 right (32.4%) with 0/24 diverted, since without a classifier it sent all 74 to paper. No accuracy claim for Scout follows from this.

Run sequentially from the repository root, stopping on any nonzero status. Repeat an interrupted command on the next UTC day after a quota pause. Use one checkout and keep its local metering database. The 5,000-neuron UTC ceiling includes all these experiments. Responses are reused by digest. The meter reserves 500 per in-flight call and reconciles reported usage. It cannot see site usage. Never use private inputs.

```sh
sh evals/real.sh revised --probe heldout &&
sh evals/real.sh revised --full &&
.venv/bin/python -m evals.diagnose revised &&
for variant in revised title context wide multilingual; do
    sh evals/real.sh "$variant" --probe retrieval || break
done
```

The confusion matrix and timings are in the ignored results directory for the selected label. Run the full evaluation before comparing individual changes. Each retrieval trial covers 45 answerable questions, bypassing intent classification and generation. It counts the expected snippet within the visible passage from the right paper, since a chunk can span multiple pages. Preserve the strict page-based historical metric separately.

## Manual error review of the original 17-question candidate

All six failed cases had missing page-based matches. Inspecting the actual first 1,800 characters of each supplied chunk plus removed sentences changes that diagnosis. Four lack required evidence, two involve verification or scoring, and none clearly shows a writer-only failure.

| ID | Required evidence in context | Diagnosis |
|---|---|---|
| D7 | No | The selected efficiency limitation was missing. Other limitations can answer this broad prompt. |
| S7 | No | Retrieved cost discussion instead of the target citation-support limitation. |
| M1 | Partial | DPR's HNSW appeared, but ColBERT's IVFPQ was absent. |
| R1 | Partial | BART was visible without the requested model size. |
| C4 | Yes, rank 2 | The draft named IVFPQ. A PDF extraction artifact broke exact quote checking, which removed the sentence. |
| C5 | Yes, rank 6 | Verification dropped the composite claim. The final supported sentences separately named both datasets, while the scorer required both in one statement. |

The [diagnostic](diagnose.py) flags generation or grading candidates for manual review. Exact text alone cannot establish the cause. A missing anchor can also reflect an alternate valid answer.

## Isolated trials

The current chunker already respects section boundaries and embeds the section. The title arm adds the paper title to that prefix. The context arm instead generates a short description per chunk using the opening and source passage. Both modify only the local embedding inputs. The wide arm changes the fused reranking pool from 20 to 40. The multilingual arm uses [BGE-M3](https://developers.cloudflare.com/workers-ai/models/bge-m3/) for document and query vectors. No test writes to Supabase. Context sentences are never presented as evidence.

| Offline sanity check | Visible recall@5 | MRR@6 |
|---|---:|---:|
| Original | 64.4% | .4615 |
| Title | 64.4% | .4652 |
| Wider pool | 64.4% | .4578 |

These fake-model results validate the harness only. No production retrieval change is justified yet. A live proposal would require paired results, capacity estimates, a versioned side-by-side index with matching RLS, cross-account schema tests, public demo and private re-indexing steps, a coverage check, cutover and rollback. Await explicit approval before any such work.
