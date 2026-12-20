# Project overview · Second design checkpoint

[Compare screenshots](gallery.html) or [open the local prototype](index.html). Use the project menu for the five states and the no-review variation. The footer links to optional views. No network requests, production data writes, application code changes or hosted model runs are required. Open in PDF uses the existing ignored files in `evals/corpus`. The prototype illustrates behavior and does not perform uploads, generate answers or change account settings.

## Evidence and coverage

Captured the current Next.js app on the local fake stack with the five PDFs pinned in [the corpus manifest](../../../evals/papers.json). Titles and author metadata were normalized for the preview. The Attention PDF parser otherwise picks up a permission notice as its title. Years represent original publication or first preprint year, not later PDF revisions. RAG's venue and year are in DPR's references on page 10. The other displayed venues are on the title pages.

The local evaluation session generated reports for Self-RAG, DPR and RAG and cited answers for two questions. Counts are workspace records, not research findings. Each count opens its underlying list. For a real project counts must use complete authorized records, exclude failed or incomplete jobs and use ready papers as the denominator.

The example research notes are manually curated from the five PDFs. For production, reuse a saved, in-scope review only when the underlying verified spans still resolve. Label gaps when a source is unavailable. A shared theme requires evidence in at least two papers. Open problems come from explicit limitations or future work. One-paper projects show only evidence about that paper. No saved review means no speculative synthesis.

The large scenario uses five indexed PDFs and 32 titles drawn from RAG's bibliography. Metadata-only references cannot contribute evidence or become eligible for report generation until indexed. The imports scenario uses illustrative file names and statuses. The reading activity preview uses illustrative opens.

## Costs and proposed defaults

Count logical model calls, including query embedding and reranking, separately from account jobs and HTTP retries. These are measurements with scripted model adapters using the current cloud service, not a guarantee of provider requests, neuron consumption or wall time.

| Action | LLM | Embed | Rerank | Total |
|---|---:|---:|---:|---:|
| Reopen saved notes or show the dashboard | 0 | 0 | 0 | 0 |
| Generate notes, two completed sections | 9 | 2 | 2 | 13 |
| Both sections use both rounds | 17 | 4 | 4 | 25 |
| Uncached report, seven completed sections | 15 | 7 | 7 | 29 |
| Uncached report, every section retries | 29 | 14 | 14 | 57 |

Use the existing [review](../../../citense/agents/review.py) with two sections. A first pass has one planning call and per section a rewrite, hypothetical passage, writer and verifier. Each section also has one embedding batch and one rerank request. The proposal needs a constrained outline for themes and open problems. The current planner chooses its headings. A [report](../../../citense/agents/paper_intel.py) skips expansion and uses one structured extraction if uncached. Evidence refusals can skip calls. Provider fallback or transport retries can add requests.

Generate the rest opens a selection and cost preview. Require a quota check before sequential jobs, preserve completed work and stop on quota exhaustion. The two missing demo reports represent two jobs and 58 logical calls on complete first passes, or 114 if every section retries. Never run the batch on page load.

- **Include** Ask with suggestions derived from titles, existing evidence and templates. Zero extra calls to display. A fresh paper question under current defaults can use one router, two search transformations, one embedding, one reranker, one writer and one judge. Follow-ups can add history condensation.
- **Include for larger projects** optional method grouping from already supported method statements, with unclassified papers kept visible. Zero additional calls. Do not infer a family from a title alone.
- **Include** a chronological list from metadata. Unknown dates remain in a separate group. Zero model calls.
- **Include** report and cited-question activity from existing authorized records. Defer opened history unless the user wants device-local tracking. Zero model calls. Cross-device opening history would need a separate data design and approval.
- **Offer on demand** citation paths with a keyboard-accessible relationship list. Zero model calls. With existing Semantic Scholar IDs, the current [reference client](../../../citense/cloud/discovery.py) can request one page per paper. Five known IDs would mean five initial external requests. Missing IDs or pagination may add requests. Cache results, avoid sending private text and use only confirmed identities. Require an exact bibliography passage for every displayed edge. The mockup uses PDF references alone, not a live API crawl.

## Preview checks

The 17 captures at each of 360, 768 and 1280 pixels passed the local automated axe and viewport-width checks. Enter opened a source, Escape restored focus, and the PDF path resolved. Screenshots include the current page and paired comparisons separately. No application-level accessibility, Lighthouse, visual regression or integration result is claimed for the prototype.
