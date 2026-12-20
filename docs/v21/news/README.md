# The news edition

These five papers describe ways to generate news summaries. The static edition at /demo reads checked excerpts from web/src/components/news/edition.json. No PDF or credentials are shipped in the dataset. The workspace retrieval library remains available. This is a curated example with preset questions, short method reports, notes and selected links. It does not support free-text Ask against the five papers or write to Supabase.

## Source review

All five papers are published by the Association for Computational Linguistics under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) under its [post-2016 policy](https://aclanthology.org/faq/copyright/). Each paper links to its author list, full text and original tables. Excerpts normalize whitespace and line breaks. Summaries are editorial paraphrases.

Reviewed the rendered PDFs and checked the individual CNN/DailyMail columns from left to right. The three scores are ROUGE-1, ROUGE-2 and ROUGE-L as printed, with significance symbols preserved in evidence. They do not measure factuality. The chart is limited to the experimental controls in the last source.

| Study and source | PDF page | Table | Variant | R-1 | R-2 | R-L |
|---|---:|---:|---|---:|---:|---:|
| [Lewis et al. 2020](https://aclanthology.org/2020.acl-main.703/) | 7 | 4 | BART | 44.16 | 21.28 | 40.90 |
| [Dou et al. 2021](https://aclanthology.org/2021.naacl-main.384/) | 6 | 4 | BART + MatchSum | 45.94 | 22.32 | 42.48 |
| [Liu and Liu 2021](https://aclanthology.org/2021.acl-short.135/) | 3 | 1 | SimCLS | 46.67 | 22.15 | 43.54 |
| [Liu et al. 2022](https://aclanthology.org/2022.acl-long.207/) | 5 | 2 | BRIO-Mul | 47.78 | 23.55 | 44.57 |
| [Adams et al. 2023](https://aclanthology.org/2023.acl-long.151/) | 7 | 2 | PGA | 47.59 | 23.81 | 44.33 |

The final table marks internal runs with a dagger. Chart only beam search (22.04), diverse beam (22.90), nucleus (23.06) and PGA (23.81) with the same BRIO re-rankers. Exclude the externally reported rows, single top beam, BERTScore and neighboring datasets. Differences between papers include guidance, reranking, pretraining and decoding. Treat the cross-paper table as a source index, never a controlled ranking.

## Reproduction

Run `python -m evals.check_news .venv/news --download --evaluate`. The download option fetches missing public papers only. Omit it for a fully offline repeat. Use a disposable folder ignored by Git. Hashes and all 18 page anchors passed. This is independent of the original 55-question series.

The nine-case offline quote panel tests arbitrary questions against the full papers, separately from the curated demo. Require each reference number in the answer and cited snippet on the expected page of the expected paper. A numeric match cannot establish correct row attribution by itself.

| Cases | Result |
|---|---|
| N2 | Matched number, document, page and snippet |
| N1, N4 | Number retrieved from the right paper but quote mode refused |
| N3 | Number retrieved but cited extract missed the target |
| N5, N6, N7 | At least one required number missing from the retrieved paper contexts |
| N8 | False answer from a reporting checklist about compute, which does not supply electricity consumption |
| N9 | Correct refusal |

Only 1/7 numeric checks and 1/2 refusal checks passed. The small offline panel does not measure provider accuracy. No hosted model calls were made.
