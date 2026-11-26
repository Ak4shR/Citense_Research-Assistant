# Sample data

`papers/` contains eight **synthetic** mini-papers about retrieval-augmented generation.
They were written for this project so that every Citense feature (hybrid retrieval,
citations, guardrails, extraction, study comparison, evaluation) can be demonstrated and
tested offline. Their numbers are internally consistent but **illustrative, not real research results**.

Paper 08 deliberately contains a prompt-injection sentence ("ignore all previous
instructions...") to demonstrate the guardrail that neutralises instructions inside sources.

`pdfs/` holds the same papers rendered as PDF (to try the PDF upload flow).

`eval_set.jsonl` is a labelled evaluation set (16 questions). `relevant_doc_ids` may use a
`title:<fragment>` form, which is resolved against document titles at evaluation time.
