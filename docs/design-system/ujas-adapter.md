# Ujās in Pathfinder: the adapter

Ujās is a standalone design language, frozen at v1.0 in [`docs/design/ujas`](../design/ujas) (checksums in its `MANIFEST.json`). Pathfinder is its first adoption, not its definition. Pathfinder adapts to Ujās through one file, [`ui/src/styles/ujas.css`](../../ui/src/styles/ujas.css), which maps the frozen semantic tokens onto Pathfinder's shared roles ([token contract](token-contract.md)).

## Mapping

| Pathfinder role | Ujās token |
|---|---|
| `--canvas`, `--surface`, `--surface-raised`, `--surface-sunken` | `bg.canvas`, `bg.surface`, `bg.raised`, `bg.sunken` |
| `--surface-highlight`, `--selected-bg`, `--paint-soft` | `state.selected` (= `accent.soft`) |
| `--text`, `--text-secondary`, `--text-tertiary`, `--text-disabled` | `text.primary`, `text.secondary`, `text.tertiary`, `text.disabled` |
| `--line-hair`, `--line-strong` | `border.subtle`, `border.strong` |
| `--paint`, `--light`, `--action`, `--control-on`, `--selected-line` | `accent.fill` |
| `--on-paint`, `--on-action`, `--on-control-on` | `accent.on` |
| `--paint-text` | `accent.text` |
| `--focus` | `focus.ring` (neutral) |
| `--hover-bg`, `--pressed-bg` | `state.hover`, `state.pressed` |
| `--positive`, `--negative`, `--caution`, `--caution-text`, `--info` | `positive.text`, `negative.text`, `caution.fill`, `caution.text`, `info.text` |
| `--*-soft`, `--negative-fill`, `--on-negative-fill` | the matching Ujās status tokens |
| fonts, radii, durations, shadows | Ujās type families, `radius.*`, `duration.*`, `elevation.*` |

`tests/test_design_tokens.py::test_ujas_adapter_matches_the_frozen_language` checks every mapped value against `tokens/ujas.resolved.json` and verifies the frozen checksums.

## Application-level accommodations

These are Pathfinder decisions. They don't change the language.

- **`--steel`** has no Ujās equivalent; it aliases `text.disabled`.
- **Company result colours (`--st-*`)** stay Pathfinder's shared, colour-blind-checked set in every theme.
- **Blocked actions** (no AI key) keep Pathfinder's shared caution styling.
- **Spacing, control heights and page layout** stay Pathfinder's. Ujās's own sizes apply to new products.
- **The zero pointer** replaces the active-navigation line through a scoped `::after` rule. **The AF frame** replaces the focus outline with a canvas halo and a neutral ring.
- **Durations:** Pathfinder's `--considered` and `--grand` both map to Ujās `slow` (500 ms), because Ujās has no 1 s interface transition.
- **Dark body weight:** 380 is set on `body`, following `type.weight-body`.

## Verification

- The full Python suite and the browser gate pass. The browser gate resolves every role pair in Savār and Rāt and checks that switching themes leaves no value behind.
- A rendered audit of 14 routes plus the jobs panel in both themes found no enabled text under 4.5:1. The only flag is the known false positive where a field's border sits on its wrapper.
- Before and after: Pathfinder in Ujās is shown in `docs/screenshots/ujas-light.png` and `ujas-dark.png`. Every other theme is unchanged.
