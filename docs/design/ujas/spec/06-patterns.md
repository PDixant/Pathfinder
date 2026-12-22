# 6. Patterns

## Navigation hierarchy

1. **Places** (rail or bottom bar): 3 to 6 destinations. The current place has the zero pointer.
2. **Views** inside a place: tabs, or a segmented control for two to four layouts of the same data.
3. **Detail:** a drawer for quick inspection that keeps context, or a full page for editing.
4. **Escape hatches:** settings and help at the end of the rail, apart from places.

On mobile, places move to a bottom bar of up to 5 items, views stay as tabs, and detail becomes a full screen with Back.

## Search and filtering

- The search field leads the toolbar, with its placeholder naming what can be searched ("Name, accession or origin").
- Filters are chips beside the search. An applied filter shows the leaf dot and tint.
- The result count is always visible in text ("Showing 12 of 248").
- No results shows the empty state naming the search and filters, with one action to clear them.
- Search filters as you type (debounced 150 ms). Heavy searches run on Enter and say so.
- Keep filters in the URL or in storage so they survive a reload.

## Workflows

- One primary action per step. Back is a quiet button at the start; Continue is primary at the end.
- Show the step with the meter and words ("Step 2 of 3").
- Never lose input: going back keeps what was typed.
- End on a done state that names what happened and gives a reference.

## Bulk actions

1. Each row has a checkbox, and the header has select-all with an indeterminate state.
2. Selecting shows a bulk bar above the table: the count, then actions, then Clear selection at the end. The bar uses the selection tint and line.
3. Reversible actions (archive, move) act immediately and offer Undo in a toast.
4. Irreversible actions (delete) open a confirmation dialog that names the count.

## Forms and validation

- Labels sit above fields, help below, and the field marks optional parts ("Optional"), not required ones.
- Validate on submit first, then live as the person fixes each field.
- An error states the problem and the fix in one sentence ("Use a whole number of 10 or more."), with an icon and `aria-invalid`, and is linked to the field.
- On a failed submit, focus moves to the first invalid field. Forms with more than 5 fields also show a negative banner listing the problems as links.
- Never disable the submit button to signal invalid input; let the person press it and explain.

## Confirmations

- Confirm only what can't be undone. Everything else acts and offers Undo.
- The dialog title asks the exact question ("Delete 12 rejected frames?"), the body says what happens and what is kept, and the button repeats the action ("Delete 12 frames"). Cancel comes first, the destructive button last.

## Data display

- Key figures appear as `numeral` with a `readout` label and a `caption` of context ("212 · of 248 accessions").
- Tables are the default for comparison. Use cards for heterogeneous items, and charts for trends with their table alongside.
- Show units and time windows. Never show a percentage without its base when the base is small.
- Mark the zero: charts start at zero unless the label says otherwise, and timelines mark "now" and the start.

## Responsive behaviour

| Width | Behaviour |
|---|---|
| ≥ 1440 | rail, main, optional docked detail panel |
| 1100 to 1440 | rail and main; detail as a drawer |
| 760 to 1100 | rail and main; side-by-side panels stack |
| < 760 | rail becomes a bottom bar or menu; tables scroll in their container or switch to stacked rows |
| 320 | everything reflows; no horizontal page scroll |

## Keyboard

| Key | Action |
|---|---|
| Tab / Shift+Tab | move between controls in reading order; focus is always visible |
| Arrow keys | move within tabs, menus, radio groups, segmented controls and sliders |
| Enter / Space | activate; Space toggles checkboxes, switches and chips |
| Escape | close menus, dialogs and drawers; focus returns to the opener |
| / | focus search (optional, announced in help) |
| Shift+click | range-select rows (optional) |

Every pointer interaction has a keyboard equivalent. Reveal on approach includes `:focus-within`, so keyboard users see the same detail as pointer users.

## State without colour

| State | Non-colour cue |
|---|---|
| current place | zero pointer and weight 600 |
| current tab | underline |
| selected row or card | leading 3 px line and `aria-selected` |
| filter on | dot before the label and `aria-pressed` |
| switch on | thumb position and On/Off text |
| status | word and icon |
| invalid field | message text and icon |
| chart series | markers, dashes or direct labels |
| focus | ring shape |
