# Engineering decisions

## v2.2 · ask-timings

The 21 December 61.8 s trace leaves 19.893 s outside the reported stages. Instrument the existing request record instead of adding a paid telemetry service. Record actual sleep time and provider-supplied usage only. A missing token count cannot be reconstructed from chunk boundaries.

The runtime omitted the hosted judge from verification and filtered out cloud retrieval timings. Measure these separately with a fixed numeric allowlist. Record time to checked output separately from private model startup. First process request is only a proxy for cold start.

## v2.1 · caption-attribution

The Self-RAG page break left the subject on page 1. A caption on page 2 supplied a misleading match. Separate interrupted captions, suppress the dangling clause in legacy Ask context and reject clearly mismatched named subjects even after a positive judge verdict. Splitting all captions reduced offline recall@5 to 47.8%, so indexing requires an unfinished relative clause. Full layout reconstruction remains out of scope.

## v2.2 · concurrent-search

Five independent read RPCs blocked sequentially. Run up to three at a time for at most two requests per process. Fall back to serial reads under contention. Keep the original authorization, query order, failure handling and fusion semantics. A batch RPC would require a migration.

## Phase 4

- Keep the existing free provider chain and manual evaluation schedule. Automated checks run on local fixtures and the checksum-pinned corpus. No live database, embedding index, authentication or provider configuration changes.
- Preserve the reviewed branch stack. Each pull request targets the previous phase. Production stays on main until the owner merges.
- v2.1 · Timing only the middleware return would miss streamed generation. Measure headers, final body and completion at the ASGI boundary with server-generated IDs. Record only registered route templates and allowlisted numeric stage durations, using existing logs without sending data to a third party.
- Progress events replace public drafts. Only the checked answer is saved and unsupported text stays out of public sentence metadata.
- v2.1 · The deployed mobile sign-in LCP sample was 3.47 seconds. The browser-only boundary forced a spinner while loading JS. Render static instructions with disabled controls and let the browser enable them once the session resolves. No server cookie processing or session caching is needed.
- Use the existing self-hosted serif and sans faces, semantic colors and system appearance by default. Remember explicit preferences locally. The original PDF page stays on a white sheet to preserve charts and scanned images, surrounded by the themed reader and evidence controls.
- v2.1 · Reuse session-scoped project metadata on navigation, key the provider by user and wait for a real paper scope before fetching activity. Direct links retain the RLS-protected lookup. Avoid a persistent cache because permissions can change. Fetch public identities once and skip the reports query only for a verified prepared library.
- Show existing reports and activity only within the authorized project. Never start model work from navigation. Treat account quotas as an upper bound since other users on a shared network may also consume its allowance.
- Research notes use two fixed sections, saving the planning call. The preview counts logical model operations for two passes, excluding provider retries. Report batches default to three and stop on error. Reading activity uses reports and cited answers because there is no persistent open event.
- The map is built on demand from readable bibliography titles, with at most five spaced Semantic Scholar corroborations for papers with public IDs. Never send uploaded text to Scholar. These are candidate references, with exact page evidence. Ambiguous titles are skipped. Method groups require matching text in a verified section and its passage, leaving other papers unclassified.
- v2.1 · Present the comparison before the timeline. Keep one semantic matrix and reflow it into labeled sections on smaller screens, avoiding a duplicated set of focusable sources. Sticky headers keep the desktop axes in view. Export the selected aspect with page references and quoted, formula-guarded fields.
- Keep chart scales local to the comparison route. Only chart exact, page-backed percentages from distinct papers with the same dataset, metric and direction. Show cited findings together for interpretation. Differences alone cannot establish a scientific contradiction. Omit unchecked free-form synthesis from comparison exports.
- v2.1 · The opening 400 characters can hide the exact result the user wants to inspect. Select the first verified passage for that marker and chunk when clipped, after checking it occurs in the source. Expanding every preview to the entire chunk would obscure short answers and transfer more text.
- Bump cached report and comparison results to cloud-5. Saved extracts are checked again against chunks. Regeneration can consume quota. Do not automatically reseed the live demo.
- Project-scoped digest IDs deduplicate new PDF uploads through the existing primary key. Avoid replaying ambiguous non-idempotent writes. Failed imports can be claimed again. Legacy rows have random IDs, and storage cleanup for abandoned uploads remains separate.
- v2.1 · The global session listener initialized account state even for privacy readers. Scope it to the login and workspace layouts. A pathname allowlist could drift and would still import the client. The callback already performs its own explicit exchange.
- The 120-page cloud limit now rejects long PDFs before extraction to avoid silently losing evidence. Parser isolation and fully automatic recovery of interrupted cloud imports remain release risks.

## v2.2 · api-region

The DPR trace included 4.044 seconds across nine database requests from Cleveland to Frankfurt. Place the API in fra1 and embed title and year through the project foreign key. The caller token still controls both reads. Keep the shallow projection separate from the full paper cache. Avoid a service-role shortcut or a write migration.

## v2.2 · demo-answers

Use short editorial claims only for exact first-turn public demo starters with all five ready papers. Match the current page text through the caller-scoped client and run strict local checks before emitting anything. Avoid cross-user answer caching. Missing pages, subsets and follow-ups retain normal generation.

## v2.1 · comparison-labels

Cached comparisons can return the same papers in a different order. Use the result order for the legend and links, keeping the matrix and similarity axes intact. Reset state on selection changes to avoid displaying a stale result. Reordering each matrix and export independently could detach values from their sources.

## Phase 5

- Keep CI on pull requests, main and manual dispatch. Cancel superseded runs to avoid duplicate work. The 85% gate measures aggregate lines across both Python packages. Publish every module, including those below 85%.
- v2.1 · A clean but premature EOF left checking active. A malformed answer could crash rendering. Accept only structurally complete answers, keep partial tokens private, preserve a completed result on trailing transport failure and offer an explicit retry only on the latest turn. Automatic retries could spend quota twice.
- Freeze the offline minimums in evals/regression.py with small tolerances for ranking variation. Zero paper diversions and all six blocker checks remain mandatory. These checks cannot establish hosted model quality.
- v2.1 · Exercise the real browser against local fakes through creation, two uploads, comparison, a Markdown review download and deletion. Checking the file contents catches empty exports that a button assertion misses. Cover both existing and fresh reports because the public fixture persists across viewport runs.
- Run browser tests against a local fake auth exchange and disposable users. Check the real web request and streamed response together. Use platform-specific Chromium snapshots with 2.5% pixel tolerance and size-specific baselines. Check serious and critical axe results with WCAG through 2.2 tags. Automated checks cover selected flows only.

## v2.2 · own-limitations

A chunk beginning on page 10 contained the authors’ own caveat on page 11. For unambiguous broad questions about one title stem, check first-person caveats on the actual visible pages and pass them through strict verification including the configured judge. Keep ordinary retrieval for ambiguous requests and instruct the writer to separate baseline limitations. No title-specific rule or re-index.

## v2.1 · direct-demo

Both demo calls to action inherited the general guest destination. Resolve the public seed by name after authentication, avoiding environment-specific UUIDs and private namesakes. Keep the general workspace action intact. Offer a projects link on lookup failure.

## v2.2 · verification-summary

After removing a preceding claim, drop a dependent example or transition prefix from the next retained sentence and its inspection text. Keep citation IDs. Set badge tone from visible claims and show removals neutrally. A second model rewrite would require another verification pass and add latency.

## Phase 6

- Keep the release on hold. A successful build does not exercise protected previews, hosted inference or production configuration. Vercel authentication redirects and the connector's unavailable deployment blocked application-level smoke checks. Keep protection intact.
- v2.1 · Review independent changes against v2.0 and preserve the distinction between hosted samples, local browser flows and in-process fake timings. Combining the numbers into a single release score would hide missing field data and unmeasured interactions. Keep integration testing as a release gate.
- Require the 13 GitHub Actions contexts on main via the Citense release checks ruleset. It applies only to main. Merge the stack into its preceding branches before the final main review so the final PR includes the workflow definitions. No branch was merged by the assistant.
- v2.1 · CI completed all assertions and then lost window during a scheduled React callback in citation-map.test.tsx. Vitest globals are disabled, leaving Testing Library without automatic cleanup. Register cleanup explicitly and await the map render. Enabling globals would affect every test module.
- Maintain separate Linux visual baselines after CI showed platform rendering differences. Preserve the 2.5% tolerance, include direct keyboard access to the PDF scroller and rerun browser checks on both platforms.
- v2.1 · Generic topic overlap accepted a checklist about compute when the user asked for a measurement. For direct English count questions, require the counted item in a cited statement. A broad increase in overlap thresholds risks rejecting valid paraphrases. No named unit, paper or benchmark is special-cased. The heuristic cannot resolve arbitrary aliases.
- Keep the 55-question hosted run manual. Use only the existing 17-case panel for the historical diagnosis. Four misses lacked visible gold passages and two had visible evidence but failed generation or grading.

## v2.1 · dashboard-ask

The dashboard only passed a draft to Chat. Carry a one-shot submission from the explicit form through the existing stream, consuming it on mount and cancelling pending work on cleanup. Sending every initial question would spend quota when reopening history. Keep history and suggestions editable.

## v2.2 · news-landing

Follow one news summarisation example from a matched comparison to the exact source row. A labelled detail dot plot shows small differences without implying that truncated bars are proportional. Retain the keyboard-accessible table.

## Bounded research jobs
- v2.1 · Polling can start a new server step. Pause before the next request and reuse the exact scope, refresh flag and review settings on resume. Aborting an in-flight client request cannot guarantee cancellation on the server. Stop waiting is separate and explicitly leaves saved work available.
- A poll claims one paper or one report/review section. A FastAPI background task finishes that unit after the response. The browser drives subsequent polls, so closing it pauses scheduling after the current unit. Repeat the same action to resume. A 120-second lease recovers an interrupted worker. Checkpoints are pruned on new work after one day and removed on paper or account deletion.
- Hosted work requires the new SQL migration and existing service role. Only checkpoint and budget operations use elevated access. Paper access is rechecked with the caller's token. Deploy the migration to an isolated preview database before testing, then obtain operator approval before production rollout.
- Comparison cells share one fact-check batch per paper, with smaller context windows. Existing report references guide retrieval and are checked against the paper again. The worker uses one pass and deterministic synthesis to limit cost. This can reduce recall. Hosted evaluations are paused.
- A rolling database reservation estimates Groq tokens for these jobs only. Interactive traffic and provider token accounting can still result in limits. No provider retry sleeps in the worker. Per-request timeouts and a generation deadline bound normal work, but do not guarantee the latency target.
- v2.1 · Chose “Compare research papers. See the evidence.” over “Read five papers together”, “From question to source” and “Trace a result back to the page”. It names the task and the differentiator. The five ACL studies share a benchmark and explicit reuse terms. Different decoding setups make a single leaderboard misleading. Show their reported rows and chart only matched internal baselines. The shared static preview and full edition avoid a database seed and model calls. See docs/adr/news-edition.md.
- Run `python -m scripts.build_demo` after bumping RESULTS_VERSION with all five pinned PDFs available. Editorial captions have literal passage anchors. The bundle omits scores that require live embeddings. It covers all 26 subsets and the full library's notes. Custom review topics still run separately.

## v2.1 · citation-punctuation

The renderer put punctuation after the full touch target, creating a visible gap. Move punctuation into the word group before the buttons. Shrinking the targets would impair touch access. Stored answers and exports remain unchanged.

## Highlighter and rollout

- Use the existing self-hosted Source Serif 4 and Schibsted Grotesk. Reserve saturated yellow for evidence, the primary invitation and active controls. Use a darker marker under light text in dark mode. The animated connector tracks the citation button and the source line, with movement disabled on reduced motion.
- Capture the marketing visuals from working components with the public PDFs. Pair the previous and current local builds on identical browser fixtures, then add a second gallery showing the actual five-paper edition.
- Keep database access bounded in worker requests. Three failed attempts on the same step require a new quota check before another attempt. Keep the partial results when the check fails.

## v2.2 · answer-latency

The 21 December trace spent 26.258 seconds transforming a query. Search first and pay for one short rewrite only if needed. Speculating on every rewrite spends shared quota even on strong hits. Overlap a strict first-claim check with writing, reuse the verdict, then batch remaining claims. This can cost one more judge call. Retain the writer until production comparison data is available.

## v2.1 · shared-fixtures

A Windows CI run selected a private copy from the admin listing after two visitor uploads. Use a known public text and assert exact reuse, ownership and visibility. Sorting by time would still allow ties. This tightens a check that formerly allowed a duplicate.
