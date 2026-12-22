# Ujās

**A design language of measured light. v1.0, by Dixant Patel.**

*Ujās* (Gujarati ઉજાસ, Hindi उजास; say *oo-JAAS*, /ʊˈdʒɑːs/) means light, brightness, radiance. The language treats an interface the way a careful photographer treats a scene. You decide what matters, measure the light, and place each element on the right step of a tonal scale. Nothing is clipped, nothing is muddy, and the detail that is not needed yet waits quietly until you come closer.

It has two themes, designed separately rather than inverted:

| | Savār (સવાર), morning | Rāt (રાત), night |
|---|---|---|
| Ground | true grey `#F6F6F6` | true grey `#181818` |
| Ink | `#1F1F1F` | `#EBEBEB` |
| The one light | leaf green `#447202` | leaf green `#96D35F` |
| Surface steps | close (canvas, surface and raised differ by 2 to 3 L*) | wide (4 to 5 L*), so they survive a bright room |
| Body weight | 400 | 380 (light type on dark reads heavier) |
| Depth | soft low shadow | rim light: a lit top edge and a 1 px ring |

Geometry, spacing, type sizes and motion are shared, so a component is designed once.

## What is here

| Path | What it is |
|---|---|
| `spec/` | The specification: identity, colour, type, form and motion, components, patterns, density, accessibility, rationale |
| `tokens/` | Generated tokens: DTCG JSON in three layers (primitive, semantic per theme, component), resolved JSON, CSS custom properties, contrast matrix, coverage, schema |
| `reference/ujas-components.css` | A framework-neutral implementation of every component, using tokens only |
| `specimens/` | Four runnable specimens (reading, dense workspace, mobile flow, every component and state) plus an index. Open `specimens/index.html` in a browser; no build step |
| `fonts/` | Anek Gujarati and Martian Mono, variable, under the SIL Open Font License |
| `tools/build.py` | The single source of every value. Builds `tokens/` and refuses to write if any pair fails contrast or any reference is missing |
| `tools/validate.py` | Browser validation: rendered contrast, focus, reflow, reduced motion, interactions. Writes `tools/validation-report.md` |
| `book/` | Source of the PDF book; the book itself is `Ujas-Design-Language.pdf` at the top level |
| `ADOPT.md` | How to adopt Ujās in any product |
| `AGENT_PROMPT.md` | A copy-ready prompt for coding and design agents |
| `MANIFEST.json` | Version, frozen file list and SHA-256 checksums |

## Quick start (web)

```html
<link rel="stylesheet" href="fonts/fonts.css">
<link rel="stylesheet" href="tokens/ujas.css">
<link rel="stylesheet" href="reference/ujas-components.css"> <!-- optional -->
<body class="uj">
  <button class="uj-button is-primary">Save</button>
</body>
```

The light theme is the default and follows the system. Put `data-theme="light"` or `data-theme="dark"` on `<html>` to choose, and store the person's choice. Read `--uj-*` (semantic) and `--ujc-*` (component) tokens. Never use `--ujp-*` primitives in a component.

## Status

v1.0 is frozen. Identity, foundations and the token contract change only through a versioned release (see `CHANGELOG.md`). Checksums of canonical files are in `MANIFEST.json`.

## License

The tokens, specification, reference CSS and specimens are MIT. The fonts are under the SIL Open Font License 1.1 (`fonts/OFL-*.txt`). Please credit "Ujās design language by Dixant Patel" when you use it.
