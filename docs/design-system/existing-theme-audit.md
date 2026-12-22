# Kanso and Sandhyā in Pathfinder: colour audit and repair

December 2026. Baseline `main` at `8718055`. Evidence was taken in a real browser on the synthetic fixture
(`tests/browser_fixture.py`), never on real job-search data.

## How it was checked

- **Sources.** Kanso v1.0 (27 pages, its token JSON on pages 23 to 25) and Sandhyā v1.0 (20 pages, every value on
  pages 16 and 17). No `sandhya.json` exists in this repository or in the files supplied, so Sandhyā's values are
  taken from the PDF tables, which the book says match it.
- **Rendered audit.** Every theme (Kanso by screen, Structural, Tiger Eye, Infrared, Nori, Sumi, Sandhyā, Utthāna) ×
  light and dark × 14 screens, plus an open job panel. For each visible text node, its colour was composited over
  the real stacked backgrounds and checked at 4.5:1 (3:1 for large text). Every enabled form control's edge was
  checked at 3:1 against what is around it.
- **Role audit.** Every role token resolved by the browser, in every theme, and checked in the pairs the contract
  promises (below). This is now `test_every_theme_resolves_every_role_to_a_readable_pair` in the browser gate.

The baseline rendered audit found few plain contrast failures. The defects were mostly about using colours in the
wrong roles, which a contrast checker can't see. That was the concern behind this work.

## Defects found and fixed

| ID | Severity | What was wrong | Where | Fix |
|---|---|---|---|---|
| A-01 | High | One rule rewrote the text and line colours of **every** dark theme with computed mixes. Sūkṣma's starlight `#DCDBDA` and its hairline `#2E2925` were replaced. Kanso's Sumi body had drifted too: text `#E4E2D8` instead of `#FCFAF0`, secondary `#C2C6C4` instead of `#B6BFC1`, hairline `#3A4448` instead of `#2A2D2E`. | `kanso.css` "Dark ink and edges" and the Sumi block | The book values are restored, and the global override is removed. A test now rejects any dark rule that rewrites the body for all themes. |
| A-02 | High | A "complementary fill" layer mixed the paint into the canvas, cards, chips, badges, wells and lines (`--fill-*`, `--stroke-*`). Paint became body colour, which both books forbid ("paint is light, not body colour"; "no tints outside the token list"). Sūkṣma's board cards turned amber, and Kanso dark took a navy cast. | `kanso.css` `.shell` block, 49 consumers | The layer is gone. Every consumer now reads a body token or a role. A test rejects the retired names. |
| A-03 | High | Every primary button was filled with the paint. Kanso p.19 says the primary button is **ink** with canvas text, with a paint fill kept for the key moment. | `controls.css` `.shell { --action: var(--paint) }` | The new `--action` role is ink in Kanso and the structural light in Sandhyā and Utthāna, as their books say. **Run now** keeps the paint fill as the key moment. |
| A-04 | High | The positive green meant "selected" in many places: ticked checkboxes, switches that are on, a set filter, a pressed status toggle, a chosen skill and a chosen person. A tick read as "success", and Interested (meant to be "never green") turned green when pressed. | `controls.css`, `surfaces.css`, `today.css`, `responsive.css`, `outreach.css` | `--control-on` (ink) for ticks and switches, and `--selected-bg` with `--selected-line` for chosen filters, toggles and choices. Green now means positive status only. |
| A-05 | Medium | The active nav item was filled with paint-soft (a navy block in dark) and edged in the raw paint, which is 2:1 on the dark canvas. Kanso p.20 asks for ink text and a line of light, with no fill. The Settings rail did the same with a grey wash. | `shell.css`, `settings.css`, `today.css` | No fill, and a line in `--light` (the readable paint text in dark). |
| A-06 | Medium | Destructive buttons used `--negative` as the fill. In Sūkṣma that was the error-text colour `#F27A7E`, where the book keeps the fill `#E5484D` with dark text. | `controls.css` | The `--negative-fill` / `--on-negative-fill` roles, using each book's own pairs. |
| A-07 | Medium | Status tints were mixed separately in each component, at 8 to 22%. Nori dark's error badge came out at 4.19:1. | badges, notices, status pills | `--positive-soft`, `--negative-soft`, `--caution-soft` and `--info-soft`: 12% over the surface in light (Kanso p.19), 10% over the canvas in dark. Every dark body now clears 4.5:1. |
| A-08 | Medium | Variables that nothing defines: `--line` fell back to `#ddd`, a light grey that leaked into dark; `--border` left the resume separator invisible; `--r-sm` and `--dur-fast` also had no definition. | `responsive.css`, `tables.css`, `shell.css` | Each now points at a real token. A test rejects any undefined variable. |
| A-09 | Low | Raw colours in component styles: the menu shadow and the region swatch edge. | `shell.css`, `settings.css` | `--e2` and `--line-strong`. A test now rejects raw colours outside the theme files, with a short, reasoned allowlist. |
| A-10 | Low | Captions on sunken and highlighted grounds: Ekānta's tertiary ink is 4.36:1 on its sunken grey and 4.15:1 on its highlight. A per-component colour mix papered over this. | `today.css` | One documented rule: on sunken and selected grounds, captions use the secondary ink. |
| A-11 | Low | Two app-made whole themes had input edges under 3:1 on the raised tone: Structural dark 2.81:1 and Infrared dark 2.75:1. | `kanso.css` whole themes | `#5D6E8A` and `#9D625D`, the nearest values that reach 3.1:1. |
| A-12 | Low | The "New" nav badge drew on-paint text on an ink fill, which is white on near-white in dark. | `shell.css` | The canvas colour on ink. |
| A-13 | Low | The run progress bar drew the paint on paint-soft, navy on navy in dark. | `shell.css` | The light on a hairline track. |
| A-14 | Low | Every button's hover drew a paint ring and a paint tint, adding a second accent wherever the pointer went. | `controls.css` | An ink ring and the neutral `--hover-bg` wash. |
| A-15 | Low | Board lanes in dark used a one-off canvas/surface mix. | `pipeline.css` | Lanes are the surface; cards rise to the raised tone with the top-edge light (Kanso p.16, Sandhyā p.11). |

## Kept on purpose, and why

| ID | What | Why |
|---|---|---|
| E-01 | Kanso dark `--line-strong` `#64696A` is 2.82:1 on the raised tone. | This is the book's value: 3.35:1 on the canvas it was set for, and 3.12:1 on cards. Inputs sit on the canvas or a card. It is recorded in the browser gate's exceptions rather than retuned. |
| E-02 | Utthāna's light secondary ink is 4.40:1 on its sunken ground, and its dark input edge is 2.96:1 on the raised tone. | Utthāna is Mridul Sharma's design. He already patches a few containers with `#5E5C62`, and that patch now covers the board lanes, job groups and segmented controls too. His values are not changed here. |
| E-03 | Blocked actions (Tailor resume or Find recruiter without a key) are drawn in caution. | This is the Figma `Action/Blocked` decision: blocked is a real warning state, not a second accent. |
| E-04 | The Structural, Tiger Eye, Infrared and Nori whole themes tint the body. | Kanso says never to change the body, but these are saved user choices that predate this work, and they are derived and AA-checked. They are recorded as app-level derivations, outside the book. **Owner decision:** keep them, or keep only the paints. |
| E-05 | Kanso dark `--surface-sunken` is `#1D2428`, the raised tone. | The book gives no dark sunken value. A well darker than the card would vanish on the canvas, so the raised tone is used, as before. |

## Verified after the repair

- The rendered audit across 16 theme modes and 15 screens finds no text under 4.5:1 outside disabled controls.
  The two control flags left are input wrappers whose border sits one element up, and the Settings search box,
  whose border is on its label.
- The role audit passes in every theme, apart from E-01 and E-02.
- `pytest -q tests` (584 passed) and `pytest -q tests/browser_gate.py` (66 passed) pass, including the new role,
  switching and static colour tests.
- Before and after screenshots (fixture data) are in `evidence/`.

## Not verified here

- Windows and macOS native rendering: these checks ran in headless Chromium on Linux. The WebView2 and WebKit
  desktop windows draw the same CSS, but that is inferred, not seen.
- Forced colours (Windows High Contrast) and 200% zoom were not exercised in this pass.
