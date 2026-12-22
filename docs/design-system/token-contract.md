# The token contract

Components in Pathfinder never name a colour. They read **roles**, and each design language fills every role in
light and dark. Switching theme changes attributes on `<html>`, and nothing else.

```
primitives (a language's own palette)
  → body and paint tokens, per theme and mode      ui/src/styles/kanso.css
    → roles, derived once                          the "roles" block in kanso.css
      → components read roles only                 every other stylesheet
```

## Where a theme comes from

| Attribute on `<html>` | Set by | Values |
|---|---|---|
| `data-theme-choice` | the server, from the saved appearance | `system`, `light`, `dark` |
| `data-theme` | `public/theme-boot.js` before first paint, then `theme.ts` | `light`, `dark` |
| `data-paint-choice` | the server, from the saved appearance | `screen` (Kanso), `structural`, `tiger-eye`, `infrared`, `nori`, `sumi`, `sandhya`, `utthana` |
| `data-density` | `localStorage` | `comfortable`, `compact` |

In Kanso (`screen`), each page also carries `data-paint` (Structural on Jobs, Nori on Applications, Sumi in Settings).
The paint tokens are redeclared there, so anything that reads the paint must read it where it is used, not cache it.

## Body tokens (every theme defines all of them, in light and dark)

`--canvas`, `--surface`, `--surface-raised`, `--surface-sunken`, `--surface-highlight`, `--text`,
`--text-secondary`, `--text-tertiary`, `--text-disabled`, `--line-hair`, `--line-strong`, `--line-character`,
`--steel`, `--edge`, `--scrim`, `--positive`, `--negative`, `--caution`, `--caution-text`, `--info`, `--st-*`
(source-health chart), `--e1` to `--e3`, the radii, the motion steps and the three font families.

## Paint tokens

`--paint` (a fill), `--on-paint` (text on that fill), `--paint-text` (the paint as readable text or lines),
`--paint-soft`, and `--light`. `--light` is the signature: the active line, the focus ring and the L-bracket. In
dark it is always the readable paint text, never the raw fill.

## Roles

| Role | Means | Kanso | Sandhyā | Utthāna |
|---|---|---|---|---|
| `--action` / `--on-action` | the primary button | ink / canvas | structural light / on-paint | paint / on-paint |
| `--hover-bg` | the wash under a pointer | ink at 6% | same | same |
| `--pressed-bg` | a pressed wash | ink at 10% | same | same |
| `--selected-bg` / `--selected-line` | a chosen row, filter, toggle or option | surface-highlight / ink | same | same |
| `--control-on` / `--on-control-on` | a ticked box, a switch that is on | ink / canvas | same | same |
| `--negative-fill` / `--on-negative-fill` | a destructive button | negative / white (dark: canvas) | `#B91315` / white, `#E5484D` / `#0E0C0A` | negative |
| `--positive-soft`, `--negative-soft`, `--caution-soft`, `--info-soft` | status badge and notice grounds | 12% over the surface (light), 10% over the canvas (dark) | same | same |

Rules:

1. **Status is status.** Positive, negative, caution and info mark outcomes. Never use them to mean "selected",
   "on" or "important".
2. **Paint is light.** It appears as a line, a ring, a bracket, an active-tab mark or one filled moment, never as
   the colour of a body surface.
3. **Workflow is not status.** A rejected application is a stage, drawn with a label. Rejected is not a software
   error, so it doesn't shout red. Applied is the one stage drawn in positive, as before.
4. **One accent.** In Kanso, one paint per screen. A hover is ink, not a second accent.

## Pairings the contract guarantees

Checked in every theme and mode by `tests/browser_gate.py::test_every_theme_resolves_every_role_to_a_readable_pair`:

| Foreground | On | Minimum |
|---|---|---|
| text, text-secondary | canvas, surface, raised, sunken, highlight | 4.5 |
| text-tertiary | canvas, surface, raised (on sunken or selected grounds, captions switch to secondary) | 4.5 |
| paint-text | canvas, surface, raised | 4.5 |
| positive, negative, info, caution-text | surface and their own soft ground | 4.5 |
| on-action, on-paint, on-negative-fill | their fills | 4.5 |
| line-strong, light, control-on, selected-line | the grounds they sit on | 3 |

The exceptions are listed, with their reasons, in `existing-theme-audit.md`.

## Guards

- `tests/test_design_tokens.py` covers four things. Colours appear only in the theme files. No component reads a
  retired tint. Every `var()` a stylesheet reads is defined. Kanso's and Sandhyā's bodies match their books
  value for value.
- `tests/browser_gate.py` checks the role pairs, rendered, and that switching theme while the app runs leaves no
  value behind.

## Adding a theme

1. Declare the body and paint tokens for light and dark under `:root[data-paint-choice="<id>"]`.
2. Override a role only where your language's own rules differ.
3. Add the id to `PaintChoice` in `ui/src/theme.ts`, to `PAINTS` in `jobwatcher/server.py`, and to the picker in
   `ui/src/screens/settings/appearance.tsx` (with its preview colours).
4. Add it to `THEMES` in the browser gate, and run both suites.
