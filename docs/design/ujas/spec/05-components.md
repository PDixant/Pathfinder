# 5. Components

Every component reads `--ujc-*` component tokens or `--uj-*` semantic tokens, never primitives or literals. `reference/ujas-components.css` implements all of them, and `specimens/components.html` shows every state in both themes. Unless a component says otherwise, the **focus** state is the AF frame (2 px `focus.halo`, then 2 px `focus.ring`), and **disabled** means `state.disabled-fill` with `text.disabled`, no border and a `not-allowed` cursor.

## Button

| | |
|---|---|
| Variants | **primary** (one per view), **secondary**, **quiet**, **destructive** (confirmations only), **icon** (square, needs `aria-label`) |
| Sizes | small 32, default 40, large 48 (touch-first flows) |
| Anatomy | optional leading icon (20 px, 8 px gap), label (`label` type), radius `radius.s`, horizontal padding 12 / 16 / 24 |
| Tokens | primary: `button.primary.bg / bg-hover / bg-pressed / fg`; secondary: `button.secondary.bg / border / fg`, hover and pressed as washes; destructive: `button.destructive.bg / fg` |
| States | default, hover (darker fill or wash), pressed (darker again), focus, disabled, loading (`aria-busy="true"`: the label stays in place but hidden, a 16 px spinner shows, width is kept) |
| Accessibility | a real `<button>`; the label names the outcome ("Delete 12 frames"); loading announces through `aria-busy`, and a status message says when it's done |

## Link

The link is `accent.text` with a 1 px underline at 55% that thickens to 2 px on hover. A visited link may use `text.secondary`. Links inside status text take the status text colour plus the underline. Never remove the underline in running text.

## Text input, select, textarea

| | |
|---|---|
| Anatomy | label above (`label`, `text.secondary`), field 40 px (`radius.s`, 12 px padding), help below (`caption`, `text.tertiary`), error below (icon plus words, `negative.text`) |
| Tokens | `input.bg / fg / placeholder / border / border-hover / border-focus / border-invalid / message-invalid` |
| States | default, hover (border darkens to `text.secondary`), focus (border becomes `text.primary` and the AF frame shows), filled, invalid (`aria-invalid`, ember border, message linked with `aria-describedby`), disabled, read-only (no border, sunken ground) |
| Behaviour | validate on submit first, then live as the person corrects; never on first keystroke |
| Select | native select restyled with the same field; a custom listbox, if built, follows the menu spec |

## Checkbox, radio, switch

| | |
|---|---|
| Anatomy | 18 px box (`radius.xs`) or circle with a 1.5 px `border.strong`; the label is part of the 44 px hit area |
| On | `accent.fill` ground with an `accent.on` tick or dot; indeterminate shows a bar |
| Switch | 40 × 24 track, thumb 15 px. Off: sunken track with a `border.strong` rim and a `text.secondary` thumb. On: an accent track with an `accent.on` thumb. An On/Off text beside it carries the state without colour. |
| Accessibility | native inputs; a switch uses `role="switch"`; groups use `fieldset` and `legend` |

## Slider: the meter

The slider is a 6 px track (`slider.track`) with the filled part in `slider.fill`, a 4 × 22 px needle thumb in `slider.thumb` and an optional `exif` scale underneath (−3 … +3). The arrow keys step it and Page Up and Page Down jump. The output value is shown in text beside it.

## Tabs and segmented control

- **Tabs:** `label` type in `tabs.fg`. The current tab is `tabs.fg-current` with a 3 px `tabs.indicator` underline on a 1 px `tabs.rule`. They use `role="tablist"` with roving tabindex, and the arrow keys move between tabs. Counts go in `text.tertiary`.
- **Segmented:** a sunken track with the current option on `bg.raised` and `elevation.e1`, set with `aria-pressed`. Use it for 2 to 4 mutually exclusive views.

## Navigation

| | |
|---|---|
| Item | 40 px, `label` type, `nav.fg`; hover adds `nav.bg-hover` |
| Current | `nav.fg-current` at weight 600, with the **zero pointer**: a 7 × 10 px triangle in `nav.pointer`, 8 px from the leading edge. There is no filled pill. |
| Count | `caption` in `text.tertiary`, tabular, aligned to the end |
| Accessibility | `<nav aria-label>`; the current item has `aria-current="page"` |
| Breadcrumbs | `caption` type, separators hidden from assistive technology, the last item has `aria-current="page"` |

## Chip and filter

A chip is a 32 px pill with a 1 px `chip.border` in `label` type. **On** (a filter is applied) shows `chip.bg-on` (the selection tint), `chip.border-on` (the leaf line) and a 6 px leaf dot before the label, which reads without colour as "dot equals on". It uses `aria-pressed`. A removable chip has a 18 px remove button with `aria-label="Remove …"`.

## Badge (status)

A badge is 22 px, `caption` type and `radius.xs`. Variants are neutral, positive, caution, info and negative, each a soft ground (`badge.*.bg`) with full-colour text (`badge.*.fg`). Every badge carries a word, and a status badge also carries its icon. A workflow badge (for example "Declined") is neutral unless it means failure.

## Card

A card is `card.bg` on the canvas with `radius.m`, 24 px padding and `elevation.e1`. An **interactive** card lifts to `elevation.e2` on hover and is one focusable element. A **selected** card takes the selection tint and a 3 px leaf line on its leading edge. Don't nest cards; use a `well` (sunken) inside a card.

## List and table

| | |
|---|---|
| Header | sticky, `caption` type in `table.header-fg`, 1 px `table.header-rule` underneath; sortable headers are buttons with `aria-sort`, and the arrow shows only on the sorted column |
| Rows | 44 px (dense 36), 1 px `table.row-rule`; hover `table.row-hover`; selected `table.row-selected` plus a 3 px leaf line on the first cell, with `aria-selected` |
| Cells | numbers right-aligned and tabular; IDs in `exif`; secondary actions use **reveal on approach** (shown on row hover, focus-within or selection, always shown on touch) |
| Overflow | the table scrolls inside a focusable container with a label; never truncate essential data without a tooltip or detail view |
| Empty | replace the body with the empty state (below) |

## Tooltip

A tooltip is `tooltip.bg / fg` (inverse) with `caption` type, `radius.xs`, a 300 ms delay on hover and none on focus. It is short and supplementary only: never put essential information or interactive content in a tooltip. It is linked with `aria-describedby`.

## Menu

A menu is `bg.raised` with `radius.m` and `elevation.e2`, a 4 px inner padding and 36 px items with `radius.s`. Hover and focus use `menu.item-hover`. A destructive item uses `negative.text`. Shortcuts sit in `exif` type at the end. The arrow keys move between items, Escape closes and returns focus, and focus moves to the first item on open. It enters in `quick` with a 4 px rise.

## Dialog and drawer

- **Dialog:** a native `<dialog>` with `showModal`, `dialog.bg`, `radius.l`, `elevation.e3` and a `dialog.scrim` backdrop. Padding is 32. The title is in `heading` type, and actions sit at the end with the primary last. A destructive dialog names the loss in its button. Focus is trapped, Escape closes it, and focus returns to the opener.
- **Drawer:** a full-height side sheet up to 440 px, with the same tokens and behaviour, entering 24 px from its edge in `base`.

## Toast and banner

- **Toast:** `toast.bg / fg` (inverse) with `radius.m` and `elevation.e2`, at the bottom right (bottom centre on mobile) in a `role="status"` live region. It names what happened, offers Undo when possible, and dismisses after 6 s. Never put errors that need action in a toast.
- **Banner:** a full-width notice with a status soft ground, a 3 px status line on the leading edge, an icon and a sentence, and at most one action.

## Progress, skeleton, loading

- **Meter (determinate):** an 8 px track (`progress.track`), segmented every 10%, with a leaf fill and a pointer underneath. The label says the count. It uses `role="progressbar"` with `aria-valuenow`.
- **Indeterminate:** a 30% fill sweeps the track over 1.6 s with no pointer, and a sentence says what is happening.
- **Skeleton:** blocks in `skeleton.bg` breathe to `skeleton.glint` over 2 s with no shimmer, and they are static under reduced motion. Show a skeleton only for loads longer than 300 ms.

## Empty, error and permission states

- **Empty:** an outline icon (40 px, `text.tertiary`), a one-line `subheading` saying what is missing, a sentence saying what to do, and one primary or secondary action.
- **Error (page or section):** a negative banner with a cause in plain words, what is kept ("Your changes are kept") and a Try again action. Never blame the person.
- **No results:** say which search and filters produced nothing, and offer to clear them.

## Charts

Charts use `chart.series-1..8` for marks, `chart.axis` for the baseline, `chart.grid` for gridlines and `chart.label` for tick labels. Lines are 2.5 px. Each series gets a distinct marker or dash. Prefer direct labels to a legend, and when there is a legend, its keys match the marks. Every chart has a text description stating the key finding, and the data is available as a table.

## Settings controls

Settings use labelled rows: the label and a one-line description on the left, the control on the right (a switch, select or segmented control), with rows divided by `border.subtle`. Changes apply immediately with a toast, or through an explicit Save bar for groups that must be saved together, but never both on one screen. Destructive settings sit apart at the end, behind a confirmation dialog.
