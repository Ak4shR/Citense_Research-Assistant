# Source light

Proposed second direction. Open [index.html](index.html) from the checkout for the motion study. Controls are illustrative. These are concept renders, not screenshots of the deployed product.

| View | Light | Dark |
|---|---|---|
| landing | [360](landing-light-360.png) · [768](landing-light-768.png) · [1280](landing-light-1280.png) | [360](landing-dark-360.png) · [768](landing-dark-768.png) · [1280](landing-dark-1280.png) |
| shell | [360](shell-light-360.png) · [768](shell-light-768.png) · [1280](shell-light-1280.png) | [360](shell-dark-360.png) · [768](shell-dark-768.png) · [1280](shell-dark-1280.png) |
| project | [360](project-light-360.png) · [768](project-light-768.png) · [1280](project-light-1280.png) | [360](project-dark-360.png) · [768](project-dark-768.png) · [1280](project-dark-1280.png) |
| comparison | [360](comparison-light-360.png) · [768](comparison-light-768.png) · [1280](comparison-light-1280.png) | [360](comparison-dark-360.png) · [768](comparison-dark-768.png) · [1280](comparison-dark-1280.png) |
| ask | [360](ask-light-360.png) · [768](ask-light-768.png) · [1280](ask-light-1280.png) | [360](ask-dark-360.png) · [768](ask-dark-768.png) · [1280](ask-dark-1280.png) |

A glass command strip floats over a cobalt horizon. The scholarly typography gets space to breathe. The answer sits on solid paper, with a short highlight sweeping into the exact row in a second sheet. The same shape carries through the comparison and the reading view. The yellow stays attached to evidence and the primary Ask action.

- Reuse the [featured library](../../../web/src/components/news/edition.json). The four rows are from Adams et al., table 2, page 7. They are matched runs in one study. The mock table abbreviates names and omits significance marks. Production evidence must preserve the original labels and footnotes.
- Keep the project switcher in reach when the rail folds away. The compact view places evidence directly below the answer. The full-height desktop frame should keep the rail background continuous on long pages.
- Proposed transition sequence for the hero is lift, highlight, then trace to source. In the app, use a short shared highlight transition when switching passages, no auto-advance and no continuous animation. Reduced motion should show the settled state immediately. Use opaque surfaces on slower devices.
- Before implementation, validate the hierarchy and amount of colour with the owner. Check contrast over each composited surface, focus return after closing evidence, keyboard navigation, scrolling on a throttled handset and both Lighthouse themes once implemented. No new backend calls or third-party assets required.

![Day](landing-light-1280.png)
![Night](landing-dark-1280.png)
![Comparison](comparison-light-1280.png)
![Ask](ask-dark-1280.png)
