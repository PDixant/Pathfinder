# 7. Density and portability

Ujās is made for any product. Its identity lives in four things that survive every density and platform: the **zone greys**, the **one light**, the **zero pointer** and the **meter**. Everything else adapts.

| Context | Density | Type base | What changes | What stays |
|---|---|---|---|---|
| Desktop workspace | default | body 16 | rail, 40 px controls, 44 px rows | everything |
| Compact data screen | dense | body-small 14 for rows | 32 px controls, 36 px rows, 16 px card padding, captions for metadata | zones, accent, pointer, meter, focus |
| Mobile touch | relaxed | body 16 | 44 to 48 px targets, sticky footer actions, bottom bar | zones, accent, pointer becomes the bottom bar's top line, meter |
| Content-focused page | relaxed | body-long 18 | 680 px measure, full-bleed images, generous lead-in | zones, accent for links only |
| Embedded widget | default or dense | body-small | no rail; the host's frame | tokens via the CSS file; the host's theme attribute decides the mode |

## Platform notes

- **Web:** `tokens/ujas.css` plus, optionally, `reference/ujas-components.css`.
- **iOS / Android / desktop:** generate from `tokens/*.tokens.json` (Style Dictionary or similar). Map Savār and Rāt to the platform's appearance. Use the system focus and accessibility APIs, but keep the AF-frame look where the platform allows it. Shadows become platform elevation, and rim light becomes a 1 px top highlight.
- **Design tools:** import the JSON as variables with two modes (Savār, Rāt). Primitives go in their own hidden collection.
- **Print and PDF:** use Savār and disable hover states. Charts keep their markers.

## What a product may change

Layout, content density, illustration and copy are the product's to change. The accent hue, the zone scale, the AF frame and the one-light rule are not. A product that needs a second accent needs a different language, not a fork of this one.
