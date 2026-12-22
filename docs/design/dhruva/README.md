# Dhruva

**A design language for steady, exact software. Fixed geometry, two lights. v1.0, by [Dixant Patel](https://github.com/PDixant).**

*Dhruva* (ध्रुव) is Sanskrit for fixed, steady and certain. It is also a name for the pole star. The language takes the word literally: its geometry, type, spacing and motion are identical by day and by night. Only the light changes.

| | Prabhāta (प्रभात), light | Niśā (निशा), dark |
|---|---|---|
| **Meaning** | Daybreak, the clear light just after sunrise | Night |
| **Ground** | Camphor-clear stone `#F3F5F2` | Deep mineral green `#0B110F` |
| **Ink** | Green-black `#13201A` | Moonstone `#E3ECE7` |
| **The one light** | Emerald `#0B6E4F` | Emerald, brighter `#5CCB9F` |
| **Attention** | Bronze focus ring `#8F4F2E` | Bronze `#C18E62` |
| **Corners** | 2, 6, 10, 16 px | the same |
| **Motion** | settles in 160 to 380 ms, never bounces | the same |
| **Type** | IBM Plex Sans and IBM Plex Mono | the same |

The book (v1.1, 16 pages) is [`../Dhruva-Design-Language.pdf`](../Dhruva-Design-Language.pdf). Everything else is in this folder:

| File | What it is |
|---|---|
| [`tokens/dhruva.tokens.json`](tokens/dhruva.tokens.json) | Every value, in the Design Tokens Community Group format. The source of truth. |
| [`tokens/dhruva.css`](tokens/dhruva.css) | The same values as `--dh-*` CSS custom properties, for any web app. |
| [`tokens/contrast.md`](tokens/contrast.md) | Every pair a component may rely on, measured. All pass WCAG 2.2 AA. |
| [`components.md`](components.md) | Anatomy, states and token use for each component. |
| [`ADOPT.md`](ADOPT.md) | How to bring Dhruva into any product, on any stack. |
| [`AGENT_PROMPT.md`](AGENT_PROMPT.md) | A prompt that lets a coding agent apply Dhruva correctly. |
| [`specimen/index.html`](specimen/index.html) | A field-notes app drawn in Dhruva: open it in a browser, no build. |
| [`tools/build.py`](tools/build.py) | Regenerates the JSON, CSS and contrast matrix from one source, and fails on any contrast miss. |

## Six principles

1. **One fixed point.** Each view has exactly one emerald thing: the action to take, or where you are. If two things compete for the light, one of them is wrong.
2. **Only the light changes.** A component is designed once. Light and dark share every size, radius, duration and weight, so nothing reflows or re-learns when the theme flips.
3. **Clear as cut stone.** Neutrals are clear, neither warm paper nor dead grey: stone with a trace of green. Edges are exact. No gradients, no blur, no glow on surfaces.
4. **Metal marks attention.** Bronze is the keyboard focus ring and nothing else, so the one thing a keyboard user must find is never mistaken for a choice or a status.
5. **Exact outside, easy inside.** Structure is precise (alignment, tabular numerals, 4 px rhythm); reading surfaces are calm and roomy (16 px body, 24 px lines, wide margins).
6. **Detail on request.** The first view says what matters in plain words; the rest is one deliberate step away, and rewards a closer look.

## The mark

The one mark is a small square turned on its point (◆), used where a product needs a brand or bullet glyph. Nothing else decorates the interface.

## How Dhruva differs from Kanso and Sandhyā

| | Kanso | Sandhyā | Dhruva |
|---|---|---|---|
| Primary action | Ink fill | The light (ember, amber) | The light (emerald) |
| Selection | Highlight with an ink line | Highlight | Highlight with an emerald line |
| Focus ring | The paint | The light | Bronze, separate from the light |
| Light vs dark | Same shapes, different paint | Two moods: different corners and motion | Same shapes, same motion, different light |
| Neutrals | Warm paper | Cool mist / warm night | Clear stone / mineral green |
| Type | Instrument Serif, Jost, Geist Mono | Mona Sans, Monaspace Neon | IBM Plex Sans, IBM Plex Mono |
| Success colour | Green | Olive | Olive, so it is never confused with the emerald accent |

## License

Dhruva's tokens, docs and specimen are MIT, like Pathfinder. IBM Plex is under the SIL Open Font License 1.1. You're welcome to build with Dhruva; please credit Dixant when you do.
