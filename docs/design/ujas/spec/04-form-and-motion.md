# 4. Form and motion

## Space: whole and half stops

Spacing follows exposure stops. Each whole stop doubles (2, 4, 8, 16, 32, 64, 128) and each half stop sits between (3, 6, 12, 24, 48, 96). Tokens: `space.0, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64, 96, 128`.

| Use | Value |
|---|---|
| icon to label | 8 |
| inside controls (horizontal) | 12 small, 16 default, 24 large |
| between related controls | 8 |
| between fields in a form | 16 |
| inside cards | 24 (16 when dense) |
| between sections | 32 to 48 |
| page lead-in | 64 to 96 (reading), 32 (workspace) |

## Layout and grid

- **Desktop workspace:** a 232 px navigation rail, then a fluid main column with 32 px gutters. Content sits on a 12-column grid with 16 px gaps, and summary cards use 4-up or 2-up grids.
- **Reading:** a single 680 px column with full-bleed figures up to 1200 px.
- **Mobile:** one column with 16 px margins, a sticky footer action area, and touch targets of 44 px or more.
- **Breakpoints:** 480 (phone), 760 (small tablet: rail hides), 1100 (two-column panels stack), 1440 (wide).
- **Reflow:** every layout works at 320 CSS px without horizontal page scrolling. Wide tables scroll inside their own focusable container.

## Density

| Density | Row | Control | Card padding | Use |
|---|---|---|---|---|
| Relaxed | 56 | 48 | 32 | onboarding, consumer flows |
| Default | 44 | 40 | 24 | most screens |
| Dense | 36 | 32 | 16 | data workspaces, power users |

Density changes size and spacing, never colour, type family or shape, so identity survives every density.

## Shape

| Token | Value | Use |
|---|---|---|
| `radius.none` | 0 | full-bleed media, table cells |
| `radius.xs` | 3 | badges, tooltips, images, meters |
| `radius.s` | 5 | buttons, inputs, menu items, segmented |
| `radius.m` | 8 | cards, menus, banners, toasts |
| `radius.l` | 13 | dialogs, sheets, large panels |
| `radius.round` | 999 | chips, switches, avatars |

Radii stay modest so that tone, not shape, does the work. Nested radii follow *outer = inner + padding* where the padding is small.

## Borders

1 px for every border. `border.strong` marks edges that carry meaning (inputs, unchecked boxes, secondary buttons). `border.subtle` marks edges that only separate. The focus ring is 2 px. Indicators (selection line, tab underline) are 3 px.

## Depth

Depth comes from the zone step first and shadow second. Light mode adds a soft, low shadow. Dark mode adds rim light: an inset 1 px top highlight and a 1 px ring. Use no glows, no coloured shadows and no blur behind text, except the specimen bar's 8 px backdrop blur over the canvas, which is optional.

## Icons

See identity. Sizes are `icon-s` 16, `icon-m` 20 and `icon-l` 24, with stroke 1.5 at 20 and 24 and stroke 2 at 12 to 16. Icons use `currentColor`.

## Motion: shutter timing

| Token | Duration | Shutter | Use |
|---|---|---|---|
| `instant` | 67 ms | 1/15 s | hover, colour changes |
| `quick` | 125 ms | 1/8 s | toggles, menus, tooltips, reveal-on-approach |
| `base` | 250 ms | 1/4 s | dialogs, drawers, page sections, theme change |
| `slow` | 500 ms | 1/2 s | large layout changes |
| `long` | 1000 ms | 1 s | ambient loops (skeleton breathing runs a 2 s cycle) |

| Easing | Curve | Use |
|---|---|---|
| `settle` | cubic-bezier(0.32, 0, 0.15, 1) | entering and changing: prompt start, long gentle stop |
| `exit` | cubic-bezier(0.4, 0, 1, 1) | leaving, one step shorter than the entrance |
| `move` | cubic-bezier(0.5, 0, 0.15, 1) | position changes, sweeps |

Rules:

- Things move 4 to 8 px and fade. They never fly in or scale on press.
- Avoid bounce, spring overshoot, parallax and auto-playing motion.
- **Re-exposure:** switching theme cross-fades colours over `base`, the one moment the whole screen changes.
- **Reduced motion:** the token CSS sets every duration to 0 ms under `prefers-reduced-motion: reduce`. Loops (skeleton, indeterminate meter) stop. Meaning never depends on motion.

## Feedback

| Event | Feedback |
|---|---|
| hover | `state.hover` wash in `instant` |
| press | `state.pressed` wash, no movement |
| success | a toast naming what happened, with Undo where it can be undone |
| error | inline text beside the field with an icon, plus a summary banner for multi-field forms |
| long task | the meter with a count ("Importing 62 of 100") |
| unknown duration | the indeterminate meter plus a sentence saying what Ujās is waiting for |
