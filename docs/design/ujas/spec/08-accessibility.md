# 8. Accessibility

Ujās targets WCAG 2.2 AA. Its tokens are built to guarantee the contrast floors. Its components and specimens were tested in a browser. Neither proves conformance: that needs testing with assistive technology and people.

## Floors built into the tokens

| Kind | Threshold | Where it is guaranteed |
|---|---|---|
| Normal text | 4.5:1 | every text token on canvas, surface, raised, sunken, selection and hover-washed grounds, both themes |
| Large text (≥ 24 px, or ≥ 18.66 px at weight 600+) | 3:1 | covered by the 4.5 guarantees |
| Non-text (input borders, unchecked boxes, selection lines, accent marks, chart marks, focus ring) | 3:1 | against every ground they sit on |
| Status text on its own tint | 4.5:1 | each status family, both themes |
| Text on fills | 4.5:1 | on-accent on accent default, hover and pressed; on-fill for each status |

Translucent tokens (washes, tints) are composited over their real ground before measuring. The 162 measured pairs are listed in `tokens/contrast.md`. The build fails if any pair drops below its floor.

**Exempt by design:** `text.disabled` (disabled controls), `border.subtle` (decorative dividers), `state.skeleton` and `data.grid` (decorative).

## Tests performed (`tools/validate.py`, headless Chromium)

| Check | Result |
|---|---|
| Token build current; every `var(--uj…)` used is defined; no colour literals in reference CSS | pass |
| Rendered contrast of every visible text node, 5 pages × 2 themes, composited backgrounds | pass (0 below threshold) |
| Visible focus on the first 40 tab stops of each page, both themes | pass |
| Reflow at 320 CSS px with no page-level horizontal scroll | pass, all pages |
| `prefers-reduced-motion` sets durations to 0 ms | pass |
| Interactions: search, filters, selection, bulk archive with undo, dialog validation, drawer and Escape, mobile flow, theme persistence | pass |

The full output is in `tools/validation-report.md`.

## Not tested (needs people and devices)

- Screen readers: VoiceOver, NVDA, JAWS and TalkBack reading order and announcements.
- Windows High Contrast and forced colours: the CSS keeps a transparent outline for focus and maps key indicators to `Highlight`, but this was not verified on Windows.
- Text spacing overrides (WCAG 1.4.12) and 200% or 400% zoom on real browsers.
- Colour-vision deficiency simulation of the chart palette. Markers and labels are required for that reason.
- Native mobile platforms. The specimens are web.

## Component behaviour that carries accessibility

- The focus ring is neutral and never relies on hue. A halo separates it from the control.
- Every state has a non-colour cue (see patterns).
- Dialogs and drawers use native `<dialog>` with `showModal`: focus is trapped, Escape closes them and focus returns to the opener.
- Reveal on approach uses opacity only, so content stays in the accessibility tree. It also triggers on `:focus-within`, and touch devices always show it.
- Toasts announce through a polite live region and never carry the only path to an action. Undo is also possible from the item.
- Status icons are `aria-hidden`; the word carries the meaning.
