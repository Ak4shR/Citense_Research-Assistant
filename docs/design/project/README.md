# Project overview proposal

[Open the interactive mockup](overview.html) in a browser from this checkout. It uses the existing local fonts. It does not call the API. The filter, notes disclosure, evidence links and count details are interactive. Navigation and selection controls only preview where actions would go. This is the read-only demo state. An editable project would retain Add papers and project editing.

| Width | Before | Proposed | Open passage |
|---|---|---|---|
| 1280 | [Current](before-1280.png) | [Overview](proposed-1280.png) | [Evidence](passage-1280.png) |
| 768 | [Current](before-768.png) | [Overview](proposed-768.png) | [Evidence](passage-768.png) |
| 360 | [Current](before-360.png) | [Overview](proposed-360.png) | [Evidence](passage-360.png) |

The before captures use the local fake stack. The proposal uses the same eight synthetic sample PDFs with additional local activity to show coverage. The offline service built four reports and returned three cited answers. A saved report can have sections with insufficient evidence. These counts describe activity, not scientific quality.

## Evidence and cost

- Source metadata opens the title page. Show an unavailable state for missing fields. Identify imported metadata separately from claims found in a PDF.
- Counters open the matching paper, saved report or answer records under the current user's existing access rules. Count answers with citations once per assistant message. Exclude chat, refusals and errors. Do not infer counts from a truncated history.
- Shared themes require checked passages from different papers. Open problems must trace to an explicit limitation or future direction. Frame them as questions about the cited work. No claim about an entire field follows from one paper.
- The mockup uses hand-selected excerpts from the sample PDFs. In production, group existing verified report or review evidence and link the actual supporting spans. If the evidence is missing, offer the existing report action or show a gap. Do not generate reports in the background.
- Target incremental cost is zero hosted calls per paper for opening the overview. User-requested report generation retains its existing cost.
- Keep the existing project actions available. The proposed compact navigation frees room for notes. On phones the first theme stays visible, and remaining notes expand on demand.

## Verification boundary

The standalone preview passed automated axe checks at the three widths and a keyboard test for opening the first passage with Enter and dismissing with Escape. These checks do not establish WCAG conformance. Production components, Vitest, Playwright, accessibility checks, snapshots and Lighthouse comparisons are pending design approval.
