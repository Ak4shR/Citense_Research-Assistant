# Citense v2.1 release review

**Hold the release for integration and quality checks.** [v2.0.0](https://github.com/Ak4shR/Citense_Research-Assistant/releases/tag/v2.0.0) points to 36d27d2. Each change below targets that same main branch independently. Results belong to the indicated change. No combined tree was merged, deployed or measured.

## Recommended review and squash order

Read the [baseline screenshots](../highlighter/README.md) first. Each linked gallery below is pinned to its reviewed commit. Baseline workspaces use the local fake service, with separate real-paper captures for the demo. The captures cover different states and are not all matched pairs.

1. [#10](https://github.com/Ak4shR/Citense_Research-Assistant/pull/10) Release brief
2. [#16](https://github.com/Ak4shR/Citense_Research-Assistant/pull/16) Deterministic storage ownership test
3. [#28](https://github.com/Ak4shR/Citense_Research-Assistant/pull/28) Unmount React fixtures
4. [#11](https://github.com/Ak4shR/Citense_Research-Assistant/pull/11) Isolate interrupted captions and enforce subject checks
5. [#25](https://github.com/Ak4shR/Citense_Research-Assistant/pull/25) Refuse unsupported counts
6. [#26](https://github.com/Ak4shR/Citense_Research-Assistant/pull/26) Keep checked evidence visible
7. [#20](https://github.com/Ak4shR/Citense_Research-Assistant/pull/20) Record redacted request and streaming timings
8. [#23](https://github.com/Ak4shR/Citense_Research-Assistant/pull/23) Recover from incomplete streams · [captures](https://github.com/Ak4shR/Citense_Research-Assistant/tree/7114cb028fd0432e1c1df14ff82e674c330252d5/docs/v21/stream)
9. [#24](https://github.com/Ak4shR/Citense_Research-Assistant/pull/24) Pause and resume polling · [captures](https://github.com/Ak4shR/Citense_Research-Assistant/tree/c3281c8a75f97ab49722b646afd55d2465902c76/docs/v21/jobs)
10. [#12](https://github.com/Ak4shR/Citense_Research-Assistant/pull/12) Align comparison labels · [captures](https://github.com/Ak4shR/Citense_Research-Assistant/tree/4b1dcc01535e8edccf141e3a6b7ec96a2b385d19/docs/v21/labels)
11. [#15](https://github.com/Ak4shR/Citense_Research-Assistant/pull/15) Keep citations with punctuation · [captures](https://github.com/Ak4shR/Citense_Research-Assistant/tree/f75fc3671a764ac5060fd2a28fa6d00757acc074/docs/v21/markers)
12. [#14](https://github.com/Ak4shR/Citense_Research-Assistant/pull/14) Submit dashboard questions once · [captures](https://github.com/Ak4shR/Citense_Research-Assistant/tree/d4b1dd4e908bee3c8014fd8006465b6a31a799a8/docs/v21/ask)
13. [#17](https://github.com/Ak4shR/Citense_Research-Assistant/pull/17) Reduce project startup reads · [captures](https://github.com/Ak4shR/Citense_Research-Assistant/tree/81dbda0b8bd68596e2d28ae37d3b85735ee977cd/docs/v21/start)
14. [#27](https://github.com/Ak4shR/Citense_Research-Assistant/pull/27) Scope session startup
15. [#18](https://github.com/Ak4shR/Citense_Research-Assistant/pull/18) Render login instructions early · [captures](https://github.com/Ak4shR/Citense_Research-Assistant/tree/8e71df0a0ca724134cbe806b7df0b750f06e4dc7/docs/v21/login)
16. [#13](https://github.com/Ak4shR/Citense_Research-Assistant/pull/13) Open the public retrieval demo directly · [captures](https://github.com/Ak4shR/Citense_Research-Assistant/tree/f5bcb27cbe581bfac1d19031f86db004e3d40982/docs/v21/direct)
17. [#21](https://github.com/Ak4shR/Citense_Research-Assistant/pull/21) Focus and export comparison rows · [captures](https://github.com/Ak4shR/Citense_Research-Assistant/tree/9008677457eab3baf1e243b7b565a6b066318d37/docs/v21/focus)
18. [#19](https://github.com/Ak4shR/Citense_Research-Assistant/pull/19) Publish the news example and landing page · [captures](https://github.com/Ak4shR/Citense_Research-Assistant/tree/51038e7c60813231dca371f68e54f4e32d7e97a7/docs/v21/news)
19. [#22](https://github.com/Ak4shR/Citense_Research-Assistant/pull/22) Exercise end-to-end workflows
20. [#29](https://github.com/Ak4shR/Citense_Research-Assistant/pull/29) Review evidence and release checklist

### Integration checks

1. Review each change against the current main and rerun required checks after every squash. Keep all v2.1 changelog and decision entries when reconciling additions. Consolidate the notes for publishing. CI on the older base can pick an arbitrary visitor upload or dispose jsdom too early. See #16 and #28 for the independent fixes.
2. Exercise the combined landing routes. The news preview opens /demo without creating a guest. Both retrieval demo buttons must open the public seed even alongside a private namesake. Try it free must still open the workspace. Confirm the public seed name matches the configured project. Check guest sign-in, email links, refresh and sign-out after #18 and #27.
3. Test an interrupted dashboard question with #14 and #23 together. Check correct labels after deselecting papers and inspecting/exporting a focused row with #12 and #21. Pause after a verified partial report, reload, resume and make sure the same work is not charged twice. Pause stops polling. An in-flight step can finish.
4. Run the full suites and offline panels on the candidate. Inspect changed snapshots on Linux and macOS. Check fresh and cached evidence separately. Keep live inference runs paused.

## Product review

### First five seconds

These are expert walkthroughs of the [landing captures](https://github.com/Ak4shR/Citense_Research-Assistant/tree/51038e7c60813231dca371f68e54f4e32d7e97a7/docs/v21/news), not participant interviews.

- **1280px, researcher comparing methods.** The headline promises comparison and evidence. The audience line names researchers and students. The first table makes it possible to test that promise by opening a score. Readers still need to distinguish cross-paper observations from the controlled chart.
- **768px, student starting a review.** The preview and no-sign-up action answer what can be tried immediately. Upload is visible without a tour. Report and notes live inside the example, so the page prioritizes the comparison task over explaining every tool.
- **360px, first visit from a phone.** The wrapped headline and action do the explanatory work. Less of the example fits above the fold. Keep the demo link ahead of the example and check the first source control after scrolling with text enlarged.

### Heuristic findings by surface

The columns apply the ten Nielsen checks in pairs. They include retained strengths, fixes and outstanding risks. These are review judgments, not scores from a user study.

| Surface | Status and familiar language | Control and consistency | Prevention and recognition | Efficiency and simplicity | Recovery and help |
|---|---|---|---|---|---|
| Home and news | Clear promise, paper names and settings | Demo and upload separated | Controlled runs distinguished from published rows | Inline comparison, one click to full example | Static Ask limited to presets. Keep the full library link visible. |
| Login and callback | Initial form appears earlier | Theme and return path retained | Controls wait for session | No extra setup on privacy | Check expired links, sign-in outages and no-JS messaging on real preview. |
| Library | Guest status and paper names provide orientation | Existing workspace route stays available | Public seed checked separately from personal namesakes | Direct launch skips list | Missing seed offers project list. Guest limits still need clear recovery. |
| Project and uploads | Earlier title, papers still loading independently | Explicit Ask submits once | Saved questions remain editable | Avoid repeat reads and a second submit | File errors and processing need keyboard and zoom spot checks. |
| Ask and evidence | Checked response or clear interruption | Consistent punctuation and source buttons | Fail closed on truncated stream | Show first checked passage when clipped | Retry explicitly. Multiple claims sharing a passage can still need PDF inspection. |
| Comparison | Stable labels identify papers | Focus row and reset | Keep incomparable data out of plots | Sticky headers, cards, CSV | Missing cells need source context. Confirm long-title wrapping after integration. |
| Report | Summary, findings and limits are separate | Same evidence pattern | Keep unchecked numbers out of results | Partial sections available early | Retry and pause supported. Complex tables remain risky. |
| Review and notes | Cost visible before opt-in | Markdown export stays available | Preserve checked steps | No forced notes generation | Confirm provider reset messaging and saved recovery with real quotas. |
| Citation map | Arrows and named edges | List alternative for keyboard | Inspect references directly | Dense networks still favor the list | A missing edge cannot establish absence of a citation. |
| Settings and privacy | Account and usage grouped | Appearance available across routes | Confirm deletion | Privacy avoids account initialization | Check real confirmation links and support instructions before rollout. |

See [design guidance](../DESIGN.md) for presentation and review criteria. No new navigation system or tour was introduced. Direct access to the first successful action addressed the measured friction with less state.

## Measured evidence

### Browser journeys

Local Playwright with in-memory services. Durations include assertions and navigation. They are single examples except for the controlled startup comparison. Missing baselines are explicitly unknown.

| Task | Before | Candidate |
|---|---|---|
| See a cited comparison on landing | Retrieval demo required entering the workspace | #19 inline, zero clicks. Full example one click, about 0.85 s including chart and evidence checks |
| Enter public retrieval project | Two clicks | #13 one click, focused test 1.1 s desktop and 0.60 s mobile |
| Submit typed question from dashboard | Two submissions | #14 one submission |
| Open prepared project | Six browser reads, five overview database reads | #17 three of each. Median heading 227 → 17 ms, Ask 429 → 430 ms over five samples with 200 ms project and 400 ms paper delay |
| Five cached papers | No paired trial | #12 819 ms and #21 823 ms in separate local tests |
| Three-study comparison and report limitations by keyboard | Unmeasured | #22 1.3 s desktop, 1.9 s mobile |
| Create, upload, compare, export review and remove paper | Unmeasured | #22 3.7 s desktop, 3.8 s mobile |

The original Playwright suite also exercises Ask and sources, PDF evidence, upload, themes and account deletion. A keyboard script and axe scans cannot certify WCAG 2.2 AA. Repeat all routes with screen reader, zoom and keyboard, especially long titles, focus restoration and async announcements. Some workflow captures cover only one theme or state.

### Performance

Public mobile Lighthouse sample on v2.0. Order is performance, accessibility, best practices. TBT is a lab diagnostic. Field INP remains unknown.

| Route | Scores | LCP | CLS | TBT |
|---|---|---:|---:|---:|
| / | 100 / 100 / 100 | 911 ms | 0 | 0 ms |
| /login | 91 / 100 / 100 | 3466 ms | 0 | 1 ms |
| /privacy | 100 / 100 / 100 | 960 ms | 0 | 0.5 ms |

- Public login missed the 2.5 s LCP target. #18 changed the initial document from zero headings to one. Local LCP 623 → 615 ms in one pair, too small to claim a production gain.
- Local baseline home, library, project, comparison, report and settings scored 100 / 100 / 100 in both palettes. #19 local home LCP 621 / 619 ms and demo 615 / 615 ms in light / dark with zero CLS and the same scores. Protected preview redirects prevented a comparable hosted run. Vercel build checks establish build status only.
- #27 privacy initial external JavaScript 214,917 → 144,645 bytes excluding the 39,373-byte noModule script. Summed unique scripts from the generated route HTML compressed individually with gzip level 9. The home page on this branch alone still exceeds the 170 KB target at 221,134 modern bytes. Recheck after #13, #19 and #27 together. No budget waiver assumed.

### API

Run `python -m scripts.local_timing` with the repository test dependencies. The client uses ASGI in-process with local fakes, 20 serial samples per operation. First status is observed on the first status body send. Values are median / nearest-rank p95 in ms.

| Operation | v2.0 | #17 |
|---|---:|---:|
| Overview | 1.46 / 1.55 | 1.47 / 1.73 |
| Cached report | 1.01 / 1.08 | 1.05 / 1.22 |
| Cached five-paper comparison | 1.84 / 2.09 | 1.89 / 2.23 |
| One-paper Ask | 4.72 / 5.39 | 4.86 / 5.52 |
| First Ask status | 3.67 / 4.28 | 3.78 / 4.22 |

There is no demonstrated server speedup in this harness. It excludes hosted storage, model latency, cold starts and network buffering. Use #20 on ordinary traffic after authorized rollout to check the 500 ms page-data and 1 s demo and first-status targets. Separate generated from cached results and record sample counts. No production load tests.

### Evidence quality

Offline, checksum-pinned retrieval corpus, deterministic quote writer. Run `python -m evals` then `python -m evals.regression`. The 55 questions include 45 answerable and ten unanswerable cases.

| Metric | v2.0 | #11 |
|---|---:|---:|
| Hard cases | 6 passed, new caption case failed when reproduced | 7 passed |
| Recall at 5 / 6 | 51.1% / 57.8% | 51.1% / 57.8% |
| MRR at 6 | 35.3% | 35.2% |
| Correct answers | 19/45 | 19/45 |
| Correct refusals, over-refusals | 10/10, 2/45 | 10/10, 2/45 |
| Citation precision / faithfulness | 92.2% / 92.2% | 92.2% / 92.2% |
| Report section relevance | 58.2% | 57.7% |
| Answer consistency | 5.6% | 7.8% |

The caption change addresses the reproduced subject error at a small measured cost to ranking and report relevance. Broad caption splitting dropped recall at five to 47.8% and was rejected. Follow-up correctness remains 13.3% and retrieval consistency 5.6%. The fake router cannot estimate semantic routing performance. No real-model evaluations ran.

The separate [news evidence log](https://github.com/Ak4shR/Citense_Research-Assistant/blob/51038e7c60813231dca371f68e54f4e32d7e97a7/docs/v21/news/README.md) lists the five original publications, checked variants and source pages. Reproduce with `python -m evals.check_news .venv/news --download --evaluate` on #19. Omit the download flag with an existing verified cache. The curated preview passed all 18 anchor checks. Only the controlled comparison within one study is plotted.

- Open-ended quote panel on main scored 1/7 cited numeric matches and 1/2 correct refusals. Three of seven numeric cases lacked required values in retrieved contexts. Two retrieved a number but refused. One returned the number but clipped it from the preview. One matched. Presence of a number alone does not prove the row was attributed correctly.
- #25 in isolation improved refusals to 2/2 by rejecting a checklist false positive. #26 in isolation improved numeric matches to 2/7 by keeping the checked passage visible. Both retained the original 55-question scores. These small samples do not establish general accuracy.
- News is a static editorial example with preset questions, paper summaries, notes and reference links. It lacks independent arbitrary-question indexing and a full set of generated subset caches. The previous retrieval project remains available. Do not represent the editorial scores as live model output.

### Release decisions and residual risk

The starting checks included 701 Python tests, 90% line coverage, 24 web unit tests and 17 Playwright tests. Independent branch evidence is in each PR, including 21 browser cases on #22 and 66 API cases on #20. Do not add branch test totals. Confirm current CI status on each head. No new credentials, database migrations, provider changes, live reindex, paid dependencies, hosting changes or analytics integrations are needed for these patches.

- **Evidence.** No general fix for every caption, multi-page table, footer, translated subject or reference layout. Review previously saved results for affected users. Re-run limitations, multi-paper and numeric tests on the release candidate. Hold general accuracy claims pending broader review.
- **Reindex proposal only.** With separate approval, inventory affected PDFs and saved references, snapshot existing mappings, stage a parallel index only for affected documents and the demo, compare chunk IDs, page and subject alignment, enforce isolation and quota tests, switch only after sign-off and retain the previous mapping for reversal. Regenerate dependent caches only when approved. No live action taken.
- **Reliability.** No proof of every provider outage, all endpoint percentiles, full cancellation, field vitals or preview sign-in. Review real traffic without generating test load. Keep health output minimal. No new telemetry service.
- **Rollback.** Revert the affected squash and redeploy the previous matching web and API pair. No data reversal is required. Previously saved answers keep their original snippets. Follow the existing [rollback guide](../ROLLBACK.md).
