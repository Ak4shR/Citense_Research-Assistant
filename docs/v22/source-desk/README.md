# Source light verification

Use the before and after folders to compare Library, project, Ask, report, comparison and settings at 360, 768 and 1280 CSS pixels. The production build runs against local sample papers and a fake service. The screenshots illustrate interaction states. The sample paper counts and timings do not describe the hosted demo.

## Mobile lab results

Each entry shows one run before and after in milliseconds. All listed routes scored 100 for performance, accessibility and best practices in both palettes. Small changes may be noise. Ask shares the project URL and has separate screenshots only.

| Page | Light LCP | Dark LCP |
|---|---:|---:|
| Library | 924 → 923 | 924 → 923 |
| Project | 1135 → 1086 | 1139 → 1137 |
| Report | 1225 → 1224 | 1374 → 1224 |
| Comparison | 1383 → 1383 | 1383 → 1384 |
| Settings | 901 → 932 | 624 → 932 |

The largest observed slowdown was dark Settings, up 308 ms. Recheck it in the preview. The highest after CLS was 0.0165 and the highest total blocking time was 9 ms. Scroll frame intervals at 4× CPU slowdown had a 17 ms p95 for project and comparison, with no intervals over 50 ms. This is a simulated check. Physical phone testing, field INP and manual screen-reader review remain open.

## Integration check

Applied the six release diffs over 0830ce0 in a temporary index without changing main. The combined local build passed type checking, 39 Vitest tests and 34 Playwright cases with snapshot updates disabled. The Python run passed 492 functional cases, with five optional Postgres storage cases skipped. The temporary checkout was under .venv, which compatibility discovery excludes. Running those checks on the same tracked sources outside that directory passed 302 cases. The new capacity migration was tested separately against disposable Postgres only.

## Preview checklist

- Enter through the landing demo in each theme. Select a different decoding method and compare the highlighted score to the published table.
- Use the project switcher, keyboard rail collapse, narrow tabs and command menu. Scroll past the first viewport.
- Open a ready report. Ask from a single paper and confirm the selection before submitting. Toggle two Compare labels and check that no job starts before confirmation.
- Inspect the DPR training question with only one dataset cited. A complete list must never survive that check. Confirm that the first visible text has passed verification.
- Measure actual provider choice, time to first content, time to first verified sentence and checked duration by revision. The 73 s operator trace is one historical request. Production p50 and p95 are pending.
