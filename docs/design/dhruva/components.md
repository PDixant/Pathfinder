# Dhruva components

Each component lists its anatomy, sizes, states and the tokens it reads. Names are the `--dh-*` custom properties from [`tokens/dhruva.css`](tokens/dhruva.css); in the token JSON, `--dh-color-bg-canvas` is `theme.<light|dark>.color.bg.canvas`. A component never reads a raw colour, and never needs a separate dark rule: the theme swaps the values underneath it.

## Shared rules

| Rule | Value |
|---|---|
| Rhythm | Every size and gap is a multiple of 4 px (`space.1` to `space.10`). |
| Control heights | 32 px small, 40 px default, 48 px large. Touch targets are never under 40 px. |
| Corners | `radius.xs` 2 px for marks and tags, `radius.s` 6 px for controls, `radius.m` 10 px for cards and menus, `radius.l` 16 px for dialogs and sheets, `radius.pill` only for chips. |
| Borders | 1 px. `line.strong` where the edge carries meaning (inputs, unchecked boxes, secondary buttons), `line.hair` where it only separates. |
| Focus | 2 px `focus.ring` outline, 2 px offset, following the element's own radius. Shown on keyboard focus (`:focus-visible`) only. Never removed, never replaced by a colour change. |
| Hover | A wash of the accent at 7% (`color-mix(in srgb, accent.base 7%, transparent)`), or the fill 6% toward the canvas on filled buttons. |
| Pressed | The accent wash at 12%, or the fill 12% toward the canvas. No scale or bounce. |
| Disabled | `text.disabled` on the resting background, no border change, `cursor: not-allowed`. Never the only carrier of meaning. |
| Motion | Enter with `easing.settle`, leave with `easing.exit` at the next shorter duration. Respect `prefers-reduced-motion` (durations become 0). |
| Numbers | Tabular figures (`font-variant-numeric: tabular-nums`) in tables, counters, prices and times. |

## Button

| Variant | Rest | Hover | Pressed | Use |
|---|---|---|---|---|
| Primary | `accent.base` fill, `accent.on` label | fill 6% toward canvas | fill 12% toward canvas | The one action on the view. One per view. |
| Secondary | transparent, 1 px `line.strong`, `text.primary` label | accent wash 7% | accent wash 12% | Everything else that is still a button. |
| Quiet | transparent, no border, `text.primary` label | accent wash 7% | accent wash 12% | Toolbars, rows of small actions. |
| Destructive | `status.negative-fill`, `status.on-negative-fill` label | fill 6% toward canvas | fill 12% toward canvas | Only inside a confirmation that names what will be lost. |

Label: `type.label` (14/20, 500). Padding: 0 16 px (small 0 12 px). Icon: 16 px, 8 px gap. Radius `radius.s`. A loading button keeps its width and swaps its label for a 16 px spinner in the label colour.

## Text field and select

Rest: `bg.surface` fill, 1 px `line.strong`, `text.primary` value, `text.tertiary` placeholder, 40 px high, 12 px side padding, `radius.s`. Hover: border `text.secondary`. Focus: border `text.primary` plus the bronze ring. Invalid: border and message in `status.negative`, with an icon and words; never colour alone. Label above in `type.label` `text.secondary`, help below in `type.caption` `text.tertiary`.

## Checkbox, radio and switch

Unchecked: 18 px box (radio 18 px circle, switch 36 by 20 px track), 1.5 px `line.strong`, `bg.surface` fill. Checked: `accent.base` fill, `accent.on` tick or dot; the switch thumb is `accent.on` on an `accent.base` track. Indeterminate: `accent.base` fill with an `accent.on` bar. The whole row (control plus label) is the hit target.

## Tabs and segmented control

Tabs: `type.label` in `text.secondary`; the current tab is `text.primary` with a 2 px `accent.base` line under it. A 1 px `line.hair` runs under the whole row. Segmented control: `bg.sunken` track, the current segment is `bg.raised` with `shadow.e1` and `text.primary`.

## Navigation

The current place has a 2 px `accent.base` line on its leading edge and `text.primary` label; no fill. Other items are `text.secondary`, hover adds the accent wash. Badges and counts are `type.caption` in `text.tertiary`.

## Chip and filter

Pill, 32 px high, 1 px `line.strong`, `text.primary`. Set (a filter is on): `bg.highlight` fill with an inset 1 px `accent.base` line. A chip that shows a status uses the status pair below, not the accent.

## Status badge

`type.caption`, 2 by 8 px padding, `radius.xs`. Text in the full status colour, background the same colour at 12% over `bg.surface` (light) or 10% over `bg.canvas` (dark). Always with a word; an icon is welcome. Positive is olive, never the emerald accent.

## Card

`bg.surface`, `radius.m`, 24 px padding (16 px dense). Light: no border on the canvas; add `shadow.e1` only where cards touch. Dark: `shadow.edge` gives a lit top edge. A selected card is `bg.highlight` with a 2 px `accent.base` leading line.

## Table and list

Header in `type.caption` `text.secondary`, 1 px `line.strong` under it. Rows 48 px (dense 40 px), 1 px `line.hair` between. Hover row: accent wash 7%. Selected row: `bg.highlight` with a 2 px `accent.base` leading line. Numbers right-aligned and tabular.

## Menu and popover

`bg.raised`, `radius.m`, `shadow.e2`, 4 px inner padding, items 36 px with `radius.s`. Enters in `duration.quick` with `easing.settle` from 4 px away; leaves in `duration.instant`.

## Dialog

`bg.raised`, `radius.l`, `shadow.e3`, over `color.scrim`. 32 px padding, title in `type.heading`. Primary action at the trailing end; destructive dialogs put Cancel first and name the loss in the button ("Delete 3 notes"). Enters in `duration.base`.

## Toast and banner

Toast: `bg.raised`, `shadow.e2`, `radius.m`, leading icon in the status colour, text in `text.primary`. Banner: full width, the status soft background, text in the full status colour, one action at most.

## Empty and loading states

Empty: one sentence in `type.subheading` saying what is missing, one in `text.secondary` saying what to do, one primary button. Loading: skeleton blocks in `bg.sunken` at `radius.xs`, a slow (1.6 s) opacity pulse between 60% and 100%, no shimmer; static when motion is reduced.

## The mark

A square turned on its point (◆), 8 to 12 px, in `accent.base`. Use it as a bullet for the one important line, as a brand glyph, or at the centre of an empty state. Never as decoration in rows, and never more than one on screen.
