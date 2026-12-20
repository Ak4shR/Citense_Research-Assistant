# Quote-mode refusal investigation

The offline failure came from the quote writer. The scorer correctly counted an answer as a refusal only when its status was `insufficient_evidence`. Every negative case instead returned `ok`, six retrieved chunks and two to four citations.

The fake reranker can amplify the problem. Even zero matching words produce a score of about 0.182, above the usual 0.02 cutoff. The single-paper Ask path also sets that cutoff to zero to avoid losing valid answers. Raising a global retrieval threshold would affect other paths and would miss the central failure. A sentence with enough shared words and a rank bonus can pass the quote selector's 0.15 threshold. Verifying the quoted sentence establishes that the paper contains it, without establishing that it addresses the requested conditions. For example, the English-to-Swahili question returned an English-to-German result.

## Isolating retrieval

The [recorded hosted panel](PHASE3.md) covered five of the ten negatives. All five had six retrieved chunks and a refusal. For each saved candidate record, I rebuilt the ranked contexts in `answer.contexts` order using the corresponding full chunk text in `evidence`, then passed the original question and those contexts directly to `extractive_answer`. The original writer returned quotes in all five cases. The revised writer declined all five. This control used previously recorded public paper passages only. No hosted calls or new hosted measurements were made.

## Paired offline results

Run `python -m evals && python -m evals.regression` on the checksum-pinned corpus. The baseline was 39fcf52 and the changed code was ea4cb0f. The dataset, retrieval, hosted generation and scorer stayed fixed.

| Metric | Before | After |
|---|---:|---:|
| Correct refusals | 0/10 | 10/10 |
| Refusals on answerable questions | 2/45 | 2/45 |
| Correct answers | 19/45 | 19/45 |
| Retrieval recall at 5 | 51.1% | 51.1% |
| MRR at 6 | 35.3% | 35.3% |
| Citation precision | 187/207 | 154/167 |
| Faithfulness | 90.3% | 92.2% |
| Report citation relevance | 58.2% | 58.2% |
| Follow-up correctness | 13.3% | 13.3% |
| Release blockers passing | 6/6 | 6/6 |

Only the ten negative cases changed status. Ranks, status, correctness, concept hits, claim counts and citation counts matched for each of the 45 answerable core items, 47 paraphrases and 15 turns. The citation denominator shrank because irrelevant quotes were withheld. The change provides no evidence of better citations on the answerable cases.

## Scope and limits

Ask now checks broad topic coverage for longer questions and looks for explicit constraints such as numbers, named versions and short trailing qualifiers in the cited passages. Report and comparison templates keep their separate section selection logic. No provider calls are added. The offline gate requires all ten refusals and allows at most two false refusals on the current 45 answerable items.

These are development examples. The 95% Wilson interval for 10/10 is 72.2% to 100%. The lexical check can miss paraphrases, unrelated mentions within a cited passage, or unstated constraints. The English tokenizer fragments accented words, so the broad coverage test skips questions containing non-ASCII letters. This is not a multilingual answerability benchmark. No conclusion about hosted performance on the other five questions follows from this run.
