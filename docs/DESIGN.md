# Designing a reading workspace

A reader should be able to see a finding, follow its marker and check the source without losing their place. Reserve the strongest contrast for the next action. Use the yellow mark for source selection and a small number of primary actions.

## Shared vocabulary

The runtime definitions live in [globals.css](../web/src/app/globals.css). The later light-dark definitions override the initial theme defaults. Use the semantic name so the system theme and explicit overrides both work.

| Role | Existing tokens and conventions |
|---|---|
| Page, raised reading surface, dividers | `--color-paper`, `--color-sheet`, `--color-rule` and `--color-rule-2` |
| Text | `--color-ink`, then `--color-ink-2` and `--color-ink-3` for secondary text |
| Actions | `--color-pen` for links and focus, `--color-pen-wash` for quiet buttons, `--marker` with `--midnight` for emphasis |
| Evidence | `.cite` with an accessible source name and pressed state, `mark.evidence` in the passage. Use `--color-highlight` and its soft variant for text selections within content. |
| Status | ok, warn and bad color pairs plus a plain-language label. Announce progress and preserve checked partial output on interruption. |
| Type | UI sans 15px at 1.5 line height, reading serif 1.0625rem at 1.68, display serif at 1.12, tables 0.875rem with tabular figures |
| Layout | Use the 4px spacing scale. Start at 8px within a control group, 16px between related elements and 24–32px between sections. Leave room for wrapping long paper titles. |
| Depth | 6px control and 8px panel radii, `--depth` on raised surfaces. Use rules between rows. |
| Motion | 160ms controls, 200ms panel entry, reduced motion removes travel. Keep focus visible after a panel closes. |

## Review a change

Start at 360px with a long title and a missing year. Repeat at 768px and 1280px in both palettes. Check keyboard traversal and focus after dismissing evidence, text zoom, reduced motion and the reading order when rows become cards. Always offer text or a table alongside charts. Retain dataset, units, variant and source page. Withhold an axis comparison if the setups differ.

These conventions describe the shared styles and the intended spacing scale. Some page-specific styles still contain literals. Migrate them only alongside a reviewed change to that component.

## Reading room

- Use the project shelf for selection, the rail for direct jumps, and the switcher for search and creation. At 1100px the rail takes 14.5rem or 4.5rem collapsed. Below that width the switcher and command menu stay in the header. Keep the header opaque on small screens.
- Start with the project name and task tabs. Show project context once on Overview and leave space for the question on Ask. Bulk selection must be reversible before starting a comparison.
- Scope layout tokens to `.reading-room`. Use `--inset` for fluid padding, `--folio-edge` for separators and `--lift` on grouped content. A 48rem reading column limits line length. Keep the pane behind the rail opaque in both palettes.
- Ink marks navigation, blue identifies active tasks and yellow anchors the current location and cited evidence. Preserve visible keyboard outlines and text labels. Only animate hover transforms when motion is permitted.

## Source light

The static `--aura` washes only the top of the workspace. Keep the gradient out of the paper text surface. Limit blur to 8px on the desktop workbar, with opaque controls on small screens or when reduced transparency is requested. Paper spines are decorative, never status indicators. Readiness is always text. The Compare label toggles the same checkbox used by the bulk action. Ask opens one paper without submitting a question.
