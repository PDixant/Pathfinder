# 3. Typography

## Typefaces

| Role | Family | Why | Licence and source |
|---|---|---|---|
| Interface, reading and display | **Anek Gujarati** (variable: width 75 to 125, weight 100 to 800) by Ek Type | One family for Latin and Gujarati, so a screen can change script without changing voice. The width axis gives condensed display and readout styles without a second family. | SIL OFL 1.1; Google Fonts, npm `@fontsource-variable/anek-gujarati`; bundled in `fonts/` |
| Code, IDs, technical values | **Martian Mono** (variable: width 75 to 112.5, weight 100 to 800) by Evil Martians | A narrow, instrument-like mono; its width axis makes the compact `exif` style | SIL OFL 1.1; npm `@fontsource-variable/martian-mono`; bundled in `fonts/` |

Fallbacks: `"Anek Gujarati Variable", "Anek Gujarati", "Noto Sans Gujarati", system-ui, sans-serif` and `"Martian Mono Variable", "Martian Mono", ui-monospace, SFMono-Regular, Menlo, monospace`. Bundle the fonts with the product; never load them from a third-party CDN at runtime.

**Limitation:** Anek has no italic. Emphasise with weight (`type.weight-strong`). Quote titles in quotation marks. Never let the browser fake an oblique (`font-synthesis: none` is recommended).

## Scale

| Token | Size / line | Weight | Width | Tracking | Use |
|---|---|---|---|---|---|
| `display` | 48 / 52 | 620 | 86% | −0.012em | one per page at most: hero titles |
| `title` | 34 / 40 | 600 | 90% | −0.01em | page titles |
| `heading` | 24 / 30 | 600 | 94% | −0.006em | section titles, dialog titles |
| `subheading` | 18 / 24 | 600 | 100% | 0 | card titles, groups |
| `body` | 16 / 24 | 400 (Rāt 380) | 100% | 0 | interface default |
| `body-long` | 18 / 30 | 400 (Rāt 380) | 100% | 0 | articles, long help |
| `body-small` | 14 / 20 | 400 (Rāt 380) | 100% | 0.005em (Rāt 0.012em) | dense tables, side notes |
| `label` | 14 / 20 | 540 | 100% | as small | buttons, field labels, tabs |
| `caption` | 12 / 16 | 520 | 100% | as small | metadata, help |
| `readout` | 11 / 16 | 600 | 118% | 0.08em, capitals | section labels, overlines |
| `numeral` | 40 / 44 | 520 | 84% | −0.01em | key figures; tabular and lining |
| `code` | 13 / 20 | 400 | 87.5% mono | 0 | code |
| `exif` | 12 / 16 | 450 | 75% mono | 0.02em | IDs, timestamps, technical lines |

Every style is exposed as `--uj-type-<name>` (a `font` shorthand) with `--uj-type-<name>-stretch` and `-tracking` beside it, so a style is applied in three lines.

## Rules

- **Tabular numerals** (`font-variant-numeric: tabular-nums`) in tables, counters, prices, times and anything that updates in place. Right-align numbers in columns.
- **Optical alignment:** hang punctuation and bullets outside the text edge in reading layouts. Align icons to the cap height, not the line box. Optically centre the zero pointer on the label's x-height.
- **Measure:** reading text runs 60 to 72 characters (`size.measure` is 680 px). Interface text has no fixed measure, but no paragraph runs wider than 80 characters.
- **Hierarchy by size and weight before colour:** use secondary and tertiary text for de-emphasis. Never use the accent to emphasise text.
- **Capitals** only in `readout`, never in body or buttons.
- **Dense data:** `body-small` in rows of 36 to 44 px, with `exif` for IDs. Do not go below 12 px for anything a person must read.
- **Long-form reading:** `body-long` at 18 / 30, paragraph spacing 24 px, headings 48 px above and 0 below plus their own line height.
- **Dark theme:** the theme sets the weight and tracking itself through `type.weight-body` and `type.tracking-small`. Do not override them per component.

## Localisation

- **Gujarati:** set with `lang="gu"`. Line height grows to 1.6 in the interface and 1.7 in reading, for the vowel signs above and below. Don't track Gujarati (tracking 0). Don't set it in capitals or in the `readout` style; use `label` instead.
- **Devanagari and other Indic scripts:** Anek has sibling families (Anek Devanagari, Anek Bangla and others) with the same metrics; substitute the family and keep every other token.
- **Other scripts:** fall back to Noto Sans for the script, keep sizes, and raise line height by 0.1 to 0.2 for tall scripts.
- **Numbers and dates:** format with the locale (`Intl.NumberFormat`, `Intl.DateTimeFormat`), keep tabular figures, and keep units in the person's language.
- **Expansion:** allow 30% text growth in buttons, tabs and chips. Prefer wrapping to truncation, and when you must truncate, show the full text on focus and hover.
- **Right-to-left:** use logical properties. The zero pointer and selection line flip to the inline-start edge.
