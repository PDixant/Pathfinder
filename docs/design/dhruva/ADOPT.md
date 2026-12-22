# Adopting Dhruva

Dhruva works with any stack. The token JSON is the source; everything else is a translation of it. This guide takes a product from nothing to a correct light and dark Dhruva, in order.

## 1. Bring in the values

Pick the route that fits your stack:

| Stack | Route |
|---|---|
| Any web app | Copy [`tokens/dhruva.css`](tokens/dhruva.css) and import it once, before your own styles. Read `var(--dh-…)` everywhere. |
| Tailwind v4 | Import `dhruva.css`, then map it in `@theme`: `--color-canvas: var(--dh-color-bg-canvas);` and so on, so `bg-canvas`, `text-primary` and the rest follow the theme. |
| Style Dictionary, Tokens Studio, Figma variables | Import [`tokens/dhruva.tokens.json`](tokens/dhruva.tokens.json). Colours and shadows sit under `theme.light` and `theme.dark`: make those two modes of one collection. Space, radius, duration, easing and type are shared. |
| iOS, Android, Flutter, desktop | Generate platform values from the JSON (Style Dictionary handles this), or read it at build time. Map `theme.light` and `theme.dark` to the platform's appearance. |

Shadows are CSS strings (marked `dev.dhruva.css` in the JSON). On other platforms, use: e1 a 1 px border in `line.hair`; e2 a 1 px border plus a soft 28 px shadow at 28% (light) or 60% (dark); e3 the same at 64 px.

## 2. Load the type

IBM Plex Sans (variable, weights 400 to 600) and IBM Plex Mono (400, 500), both under the SIL Open Font License. Bundle them with the product (for example `@fontsource-variable/ibm-plex-sans` and `@fontsource/ibm-plex-mono` on npm); don't load them from a third-party CDN at runtime. Turn on tabular numerals where numbers line up.

## 3. Wire light and dark

- Default to the system: with no `data-theme`, `dhruva.css` follows `prefers-color-scheme`.
- If the product offers a choice, set `data-theme="light"` or `"dark"` on `<html>` before first paint (a tiny inline script that reads the saved choice), so there is no flash.
- Store the user's choice; never pick one at random.
- Nothing else changes between themes. If you find yourself writing a dark-only rule for size, radius, spacing or motion, it isn't Dhruva.

## 4. Map your components to roles

Name every colour by what it does, never by its hue. The minimum contract a component library needs:

| Your role | Dhruva token |
|---|---|
| page background | `color.bg.canvas` |
| card / panel | `color.bg.surface` |
| menu / dialog | `color.bg.raised` |
| input well, code, column | `color.bg.sunken` |
| selected background | `color.bg.highlight` |
| selected line, active place | `color.accent.base` |
| primary action fill / label | `color.accent.base` / `color.accent.on` |
| control on (checkbox, switch) | `color.accent.base` / `color.accent.on` |
| focus ring | `color.focus.ring` |
| text: body, secondary, hint, disabled | `color.text.primary`, `.secondary`, `.tertiary`, `.disabled` |
| edges that matter / edges that separate | `color.line.strong` / `color.line.hair` |
| success, error, warning, info (text) | `color.status.positive`, `.negative`, `.caution-text`, `.info` |
| warning as a fill | `color.status.caution` |
| destructive button | `color.status.negative-fill` / `color.status.on-negative-fill` |
| status badge background | the status colour at 12% over `bg.surface` (light), 10% over `bg.canvas` (dark) |

Then follow [`components.md`](components.md) for each component's states.

## 5. Check it

- Run `python tools/build.py` after any value change. It refuses to write if a pair in [`tokens/contrast.md`](tokens/contrast.md) drops below its floor.
- Test both themes, at 200% zoom, with forced colours (Windows High Contrast), and with reduced motion.
- Keyboard through every view: the bronze ring must be visible on every focusable element and on every background.
- Count the emerald: one primary action or one "you are here" per view.
- Status never by colour alone: every badge has a word, every error has text.

## 6. What to keep and what to change

Keep: the values, the one-light rule, the bronze-only focus, the fixed geometry and motion, olive for success. Change freely: density (use 40 px rows if your product is data-heavy), layout, illustration, and copy voice. If you need a second accent, you need a different language: Dhruva has one light on purpose.

## Credit

MIT. Please credit "Dhruva design language by Dixant Patel" in your about screen, README or design docs.
