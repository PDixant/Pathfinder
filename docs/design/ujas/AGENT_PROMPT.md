# Agent prompt: apply Ujās

Give a coding or design agent this folder (or at least `tokens/ujas.css`, `spec/05-components.md` and `ADOPT.md`), then paste:

```text
Apply the Ujās design language (v1.0, by Dixant Patel) to this product. Ujās is frozen: do not invent or alter values.
Sources: tokens/ujas.css (CSS custom properties), tokens/*.tokens.json (DTCG), spec/ (rules), reference/ujas-components.css
(an implementation of every component), ADOPT.md (adoption steps).

Rules, in priority order:
1. Colours only through roles: --uj-* semantic or --ujc-* component tokens. No hex, rgb or named colours in components,
   and never the --ujp-* primitives. Map the product's existing variables to Ujās roles in ONE adapter file (ADOPT.md §4).
2. One light: --uj-accent-fill (leaf green) marks the single primary action per view, the current place, selection lines,
   ticked controls and the meter. Never decoration, never "success", never two competing calls to action.
3. True-grey neutrals: surfaces are canvas < surface < raised (sunken for wells). Hierarchy comes from tone and type, not colour.
4. Focus is the AF frame: box-shadow 0 0 0 2px var(--uj-focus-halo), 0 0 0 4px var(--uj-focus-ring), plus a transparent
   2px outline for forced colours. Never remove focus styles.
5. Themes: light = Savār, dark = Rāt, via data-theme on <html> (or the system). Only colour, body weight and small-text
   tracking change between themes. Write no dark-only rules for size, spacing, radius or motion.
6. Status = word + icon + colour (positive/negative/caution/info). A workflow state is not an error.
7. Signatures: zero pointer (small accent triangle) for the current nav item instead of a filled pill; meter-style progress
   with a count; readout type for section labels; exif (narrow mono) for IDs and technical values; reveal-on-approach for
   secondary row actions (hover AND :focus-within, always visible on touch).
8. Type: Anek Gujarati (interface) and Martian Mono (code), bundled locally; font-synthesis: none; tabular numerals in data;
   lang="gu" text gets line-height 1.6+.
9. Geometry and motion: spacing in stops (2,3,4,6,8,12,16,24,32,48,64,96,128), radii xs3 s5 m8 l13; durations 67/125/250/500ms
   with the settle easing; no bounce, no scale on press; everything 0ms under prefers-reduced-motion.
10. Contrast floors are guaranteed only for documented pairs (tokens/contrast.md). If you put a token on a ground that isn't
    listed, measure it; text needs 4.5:1, edges and indicators 3:1.

Method: (a) inventory the product's colour, type, spacing, radius and motion variables and every component state;
(b) write the adapter; (c) switch components to roles; (d) check both themes for rendered contrast, visible focus,
non-colour cues and one accent per view; (e) report what you mapped, any role you had to alias, and anything that would
need a second accent (that is a design question for a human, not a reason to add a colour).
```

Afterwards, run `ADOPT.md` §6 yourself. Automated checks are evidence, not proof.
