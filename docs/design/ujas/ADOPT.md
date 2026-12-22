# Adopting Ujās

Ujās works in any product, on any stack. `tools/build.py` is the source, the files in `tokens/` are its outputs, and `reference/ujas-components.css` shows how every component reads them. Follow these steps in order.

## 1. Bring in the tokens

| Stack | Do this |
|---|---|
| Any web app | Copy `fonts/` and `tokens/ujas.css`. Import `fonts/fonts.css` and then `ujas.css` before your own styles. Read `--uj-*` and `--ujc-*`. |
| Tailwind v4 | Import `ujas.css`, then map roles in `@theme`: `--color-canvas: var(--uj-bg-canvas); --color-ink: var(--uj-text-primary); --color-accent: var(--uj-accent-fill); ...` |
| Component library (React, Vue, Lit, Svelte) | Keep your components; point their colour, radius, spacing and motion props at Ujās tokens through one adapter file (see step 4). |
| Style Dictionary, Tokens Studio, Figma variables | Import `tokens/ujas.primitive.tokens.json`, `ujas.savar.tokens.json`, `ujas.rat.tokens.json` and `ujas.component.tokens.json`. Savār and Rāt are two modes of the `theme` collection. Mixed tints carry their recipe under `$extensions.org.ujas`, and their `$value` is already resolved. |
| iOS, Android, desktop | Generate platform values from the JSON (or read `tokens/ujas.resolved.json`). Map Savār and Rāt to light and dark appearance. Shadows are CSS strings: translate e1 to a 1 px ring, e2 and e3 to platform elevation, and dark rim light to a 1 px top highlight. |

## 2. Load the type

Bundle Anek Gujarati and Martian Mono (both OFL, in `fonts/`). Don't load them from a CDN at runtime. Set `font-synthesis: none`, because Anek has no italic, and use tabular numerals wherever numbers align.

## 3. Wire light and dark

- With no attribute, `ujas.css` follows `prefers-color-scheme`.
- If people can choose, set `data-theme="light"` or `"dark"` on `<html>` before first paint (an inline script that reads the saved choice). Store the choice, and never pick one at random.
- The theme also sets body weight and small-text tracking (`--uj-type-weight-body`, `--uj-type-tracking-small`). Don't override them.
- Only colour, weight and tracking change between themes. If you write a dark-only rule for size, spacing, radius or motion, it isn't Ujās.

## 4. Map your components to roles (an adapter)

Write one adapter that maps your app's existing variables to Ujās semantic tokens, so components don't need rewriting:

| Your app's role | Ujās token |
|---|---|
| page background | `--uj-bg-canvas` |
| card / panel | `--uj-bg-surface` |
| menu / popover / dialog | `--uj-bg-raised` |
| input rest, wells, columns, code | `--uj-bg-sunken` |
| primary, secondary, muted, disabled text | `--uj-text-primary`, `-secondary`, `-tertiary`, `-disabled` |
| strong / subtle border | `--uj-border-strong` / `--uj-border-subtle` |
| primary button fill / text / hover / pressed | `--uj-accent-fill` / `--uj-accent-on` / `--uj-accent-fill-hover` / `--uj-accent-fill-pressed` |
| link, accent text | `--uj-accent-text` |
| selected background / selected line | `--uj-state-selected` / `--uj-state-selected-line` |
| hover / pressed wash | `--uj-state-hover` / `--uj-state-pressed` (translucent; layer over the ground) |
| checkbox and switch on | `--uj-accent-fill` with `--uj-accent-on` |
| focus ring | `--uj-focus-ring` with a `--uj-focus-halo` gap |
| success, error, warning, info (text / fill / on-fill / tint / line) | `--uj-positive-*`, `--uj-negative-*`, `--uj-caution-*`, `--uj-info-*` |
| destructive button | `--uj-negative-fill` / `--uj-negative-on-fill` |
| tooltip, toast | `--uj-bg-inverse` / `--uj-text-inverse` |
| chart series, axis, grid, labels | `--uj-data-series-1..8`, `--uj-data-axis`, `--uj-data-grid`, `--uj-data-label` |

Where your app has a role Ujās lacks, alias it to the closest semantic token and record the decision in your adapter. Never add a new colour.

## 5. Apply the signatures

1. **One light per view:** the primary action or the current place, not both competing.
2. **The zero pointer** marks the current navigation item instead of a filled pill.
3. **The meter** for determinate progress, with a count in words.
4. **The AF frame** for keyboard focus everywhere.
5. **Readouts** (`readout` type) for section labels, and `exif` for IDs and technical values.
6. **Reveal on approach** for secondary row actions, including `:focus-within`, and always shown on touch.

## 6. Check

```
python tools/build.py --check   # tokens current; every pair passes
python tools/validate.py        # rendered contrast, focus, reflow, motion, interactions (adapt to your pages)
```

Then test by hand:

- both themes, at 200% zoom and at 320 px wide
- keyboard only: every control reachable, focus always visible
- forced colours (Windows High Contrast)
- a screen reader on the main flows
- reduced motion
- count the green: one primary action or one current place per view

## 7. Keep and change

**Keep:** the values, the zone scale, the one-light rule, the AF frame, true-grey neutrals, shutter timing, and the non-colour cues.

**Change freely:** layout, density, content, illustration and copy (in the Ujās voice).

**Propose upstream:** if you find a genuine defect in a value, open a versioned change with evidence instead of patching your copy.

MIT licence. Credit "Ujās design language by Dixant Patel".
