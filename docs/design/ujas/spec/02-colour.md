# 2. Colour

All values come from `tools/build.py`; `tokens/ujas.resolved.json` lists every final value per theme, and `tokens/contrast.md` measures every guaranteed pair.

## Primitive palette

### Zones: the neutrals

True greys (no tint), named by CIE L\*. `zone-50` is the 18% grey card a light meter aims for.

| zone | 00 | 03 | 05 | 08 | 12 | 17 | 22 | 30 | 35 | 40 | 45 | 50 | 55 | 62 | 65 | 72 | 82 | 88 | 93 | 97 | 99 | 100 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hex | 000000 | 0B0B0B | 111111 | 181818 | 1F1F1F | 2A2A2A | 353535 | 474747 | 525252 | 5E5E5E | 6A6A6A | 777777 | 848484 | 969696 | 9E9E9E | B0B0B0 | CCCCCC | DDDDDD | EBEBEB | F6F6F6 | FCFCFC | FFFFFF |

*Why true grey:* a tinted neutral quietly colours every photograph and chart placed on it. A grey card shows colour as it is.

### Hue families

Each family is generated in OKLCH at a fixed hue and named by OKLCH lightness ×100 (`leaf-50` has lightness 0.50). The steps are 97, 93, 90, 86, 82, 80, 76, 70, 66, 62, 57, 50, 43, 36 and 28.

| Family | Hue | Role |
|---|---|---|
| **leaf** | 132 | The one light. A living, slightly yellow green. |
| tide | 195 | Positive outcomes |
| sky | 255 | Information |
| amber | 75 | Caution |
| ember | 28 | Errors and destructive actions |
| spectrum-savar / spectrum-rat | 28, 62, 95, 140, 185, 230, 275, 325 | Data series at one lightness (0.56 in light mode, 0.76 in dark mode) |

## Themes

| Role | Savār (light) | Rāt (dark) | Notes |
|---|---|---|---|
| `bg.canvas` | zone-97 `#F6F6F6` | zone-08 `#181818` | never zone-00 or zone-100 |
| `bg.surface` | zone-99 `#FCFCFC` | zone-12 `#1F1F1F` | cards, panels, table bodies |
| `bg.raised` | zone-100 `#FFFFFF` | zone-17 `#2A2A2A` | menus, popovers, dialogs |
| `bg.sunken` | zone-93 `#EBEBEB` | zone-05 `#111111` | wells, tracks, columns, code |
| `bg.inverse` | zone-12 | zone-93 | tooltips, toasts |
| `bg.scrim` | zone-12 at 44% | black at 62% | behind dialogs and drawers |
| `text.primary` | zone-12 `#1F1F1F` | zone-93 `#EBEBEB` | |
| `text.secondary` | zone-35 `#525252` | zone-72 `#B0B0B0` | labels, headers |
| `text.tertiary` | zone-45 `#6A6A6A` | zone-65 `#9E9E9E` | hints, metadata, placeholders; 4.5:1 everywhere |
| `text.disabled` | zone-72 | zone-35 | disabled controls only (exempt) |
| `border.subtle` | zone-88 | zone-22 | dividers (decorative) |
| `border.strong` | zone-55 `#848484` | zone-50 `#777777` | edges that must be seen; 3:1 everywhere |
| `accent.fill` | leaf-50 `#447202` | leaf-80 `#96D35F` | primary action, current, ticked |
| `accent.fill-hover` / `-pressed` | leaf-43 / leaf-36 | leaf-86 / leaf-76 | |
| `accent.on` | white | zone-08 | text on the accent fill |
| `accent.text` | leaf-43 `#355C00` | leaf-82 `#9DD966` | links, accent words |
| `accent.soft` = `state.selected` | leaf-57 at 12% over surface | leaf-70 at 14% over surface | selection ground |
| `focus.ring` / `focus.halo` | zone-12 / zone-99 | zone-93 / zone-08 | the AF frame |
| `positive.text` / `.fill` | tide-43 | tide-80 / tide-76 | |
| `negative.text` / `.fill` | ember-50 | ember-76 / ember-70 | |
| `caution.text` / `.fill` | amber-43 / amber-76 | amber-82 / amber-80 | caution text is darker than its fill in light mode |
| `info.text` / `.fill` | sky-50 | sky-80 / sky-76 | |
| `*.soft` | the status colour at 12% (caution 20%) over surface | at 12% over canvas | badge and banner grounds |
| `data.series-1..8` | spectrum-savar | spectrum-rat | |

### How the dark theme was designed (not inverted)

- **Wider steps.** In light mode, canvas, surface and raised are 2 to 3 L\* apart. In dark mode they are 4 to 5 apart. At low luminance and in a bright room, small differences between dark greys disappear, so Rāt spends more of its range separating surfaces.
- **Rim light.** Dark elevation is a 1 px lit top edge (`elevation.edge`) plus a 1 px ring, because shadows vanish on dark ground.
- **Lighter type.** Body text drops from weight 400 to 380, and small text opens its tracking from 0.005em to 0.012em, because light text on dark ground spreads optically (irradiation).
- **Brighter, softer accent.** The accent moves from a deep leaf (L 0.50) to a light leaf (L 0.80) and puts dark text on it, keeping 9:1 on the canvas without glowing.
- **Tints over the canvas.** Status tints are mixed over the canvas, not the surface, so the full status colour keeps 4.5:1 on its own tint.

## Usage rules

| Colour | May | May not |
|---|---|---|
| Zones | build every surface, text and edge | be tinted per screen |
| `accent.*` | primary action (one per view), current place, selection line and tint, ticked controls, the meter fill, links | decorate, fill large areas, mean "success", appear twice as competing calls to action |
| `positive` | completed, healthy, gained | mean "selected" or "primary" |
| `negative` | errors, failures, destructive confirmation | ordinary workflow states (a declined request is a state, drawn with a label, not an error) |
| `caution` | needs attention soon | yellow text in light mode (use `caution.text`) |
| `info` | neutral notices, explanations | act as a second accent |
| `data.series-*` | chart marks, legends, small keys | UI chrome, status |
| `focus.ring` | keyboard focus only | hover or selection |

## States

| State | Token | How |
|---|---|---|
| Hover | `state.hover` | a 5% (light) or 6% (dark) wash of text colour over whatever is underneath |
| Pressed | `state.pressed` | 9% / 10% wash |
| Selected | `state.selected` + `state.selected-line` | a leaf tint plus a 3 px leaf line on the leading edge, or an inset ring for chips |
| Focus | `focus.ring` + `focus.halo` | 2 px halo, then a 2 px ring |
| Disabled | `state.disabled-fill` + `text.disabled` | flat, no border, `not-allowed` cursor; never the only cue |
| Loading | `state.skeleton` / `state.skeleton-glint` | a slow 2 s breathing between two zones; static under reduced motion |
| Text selection | `state.text-selection` | a pale leaf in light mode, a deep leaf in dark mode |

## Data visualisation

- **Categorical:** `data.series-1..8`, a spectrum at one lightness in wavelength order (red, orange, yellow, green, teal, blue, indigo, violet). Each mark has 3:1 against surface and raised.
- **Not colour alone:** add direct labels, distinct markers (circle, square, triangle) or dash patterns. Neighbouring hues can merge for people with colour-vision deficiency.
- **Sequential:** one hue family stepping in lightness (for example leaf-90 to leaf-36).
- **Diverging:** tide to zone-88 to ember.
- **Axes and labels:** `data.axis` for the baseline (3:1), `data.grid` for gridlines (decorative), `data.label` for tick labels (4.5:1).
- **Status in charts:** use the status families only when the chart encodes status.

## Overlays and elevation

| Level | Light | Dark | Use |
|---|---|---|---|
| e0 | none | rim light | flat surfaces |
| e1 | 1 px `border.subtle` ring | rim light + 1 px ring | cards that touch, segmented thumbs |
| e2 | soft 24 px shadow | rim + ring + deep shadow | menus, popovers, toasts |
| e3 | soft 56 px shadow | rim + lighter ring + deep shadow | dialogs, drawers |
