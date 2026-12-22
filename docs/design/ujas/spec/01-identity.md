# 1. Identity

## Name

**Ujās** (ઉજાસ / उजास), light, brightness, radiance. Pronounced *oo-JAAS* (/ʊˈdʒɑːs/), with the stress on the second syllable. The long *ā* is written with a macron in display use. Where a macron is unavailable, write *Ujas*. The two themes are **Savār** (સવાર, morning; *suh-VAAR*) and **Rāt** (રાત, night; *raat*).

## Emotional goal

*Calm certainty under any light.* A well-exposed photograph shows everything that matters, clips nothing, and rewards a closer look. Ujās should feel like that: quiet at first glance, exact on inspection, and never in doubt about what to do next.

## Philosophy

An interface is a scene to be metered, not a canvas to be filled. The tonal hierarchy (a scale of true greys) carries most of the structure. Colour is kept for meaning, and there is exactly one light, a living green, for the thing to do or the place you are. Each theme is metered for its surround: the night theme is a second exposure of the same scene, not a negative.

## Principles, in priority order

When two principles disagree, the earlier one wins.

1. **Expose for what matters.** Each view has one subject. Decide it, give it the light, and let tone do the rest. If two elements compete for the accent, one of them is wrong.
2. **Nothing clipped.** Every text, edge and indicator is measured against the ground it actually sits on, including tints and washes. No pure black or pure white text, no grey that only looks readable. Make no visual claim the eye cannot verify.
3. **Re-expose, don't invert.** Light and dark are two readings of one scene. Dark surfaces step further apart, type sets a little lighter, and depth comes from rim light, because perception changes with the surround.
4. **Revealed on approach.** At a distance the screen is calm. Up close (on hover, keyboard focus or selection) secondary detail appears. Nothing essential is hidden, and touch screens always show it.
5. **Mark the zero.** Always show where the person is and where they began: the current place, the start of a sequence, the zero point on a scale.
6. **Weight without force.** Motion has mass. It starts promptly, settles, and never bounces or overshoots. The interface remembers what you set.

## Intended and unintended qualities

| Intended | Not intended |
|---|---|
| quiet, exact, trustworthy | sterile, cold, clinical |
| tonal, photographic, measured | decorative, glossy, neon |
| one clear light | many accents competing |
| roomy for reading, compact for data | uniformly dense or uniformly airy |
| precise numbers, plain words | jargon, hype, exclamation marks |
| culturally rooted in its name and script | symbolic decoration, astrology, religious motifs |

## Signatures

The things that make an Ujās interface recognisable, each functional first:

1. **The zone scale.** Neutrals are true greys named by lightness (zone-12, zone-50 ...). Surfaces are chosen by stepping along the scale, never by eye.
2. **The one light.** A single leaf green, used only for the primary action, the current position, selection lines and ticked controls.
3. **The zero pointer.** The current place in navigation is marked by a small green triangle, like a meter's needle at zero, not by a filled pill.
4. **The meter.** Progress and capacity are shown as a segmented scale with a pointer underneath, like an exposure meter.
5. **The AF frame.** Keyboard focus is a neutral ring with a halo, legible on every ground and never mistaken for selection or status.
6. **Readouts.** Section labels are set condensed, wide-tracked and in capitals. Technical values are set in a narrow monospace, like the data line under a photograph.
7. **Shutter timing.** Durations are shutter speeds: 1/15 s, 1/8 s, 1/4 s, 1/2 s.
8. **Dispersion.** Chart colours are a spectrum at one lightness, in wavelength order, like white light through a prism.

## Voice

- Plain words, short sentences, sentence case. Say what happened and what to do: "Couldn't reach the server. Your changes are kept; try again."
- Exact numbers: "3 of 12", "87%", "Archived 3 accessions". Never round a number to sound better.
- Honest states: say "Not confirmed" when something is not confirmed.
- Name the action on the button: "Delete 12 frames", not "OK".
- Trust the reader. One sentence is better than three. No exclamation marks, no filler.
- Write Gujarati and other scripts in their own script. Set them in Anek and give them the taller line height (see typography).

## Iconography

- 24 px grid, 20 px live area, 1.5 px stroke, round caps and joins, 2 px corner radius on shapes.
- Geometric and instrument-like: circles, straight strokes, few curves. No fills except tiny dots.
- Icons always sit next to a word, or carry an `aria-label` if they stand alone.
- Status icons pair with status colours: a circled tick for positive, a triangle for caution, a circled i for information and a circled cross for negative. Colour is never the only cue.
- Use no zodiac, celestial or religious symbols as decoration.

## Imagery

- Photography leads: real light, true tones, and no decorative filters. Show the subject in its setting; people are welcome but never required.
- Captions may carry a technical line in `exif` type (`1/250 s · f/8 · ISO 100`).
- Images sit at `radius.xs`. Full-bleed images are allowed in reading layouts.
- An illustration is tonal and built from the zone scale, never a stock gradient.

## The mark

The brand mark is the zero pointer: a right-pointing triangle in `accent.fill`, 9 by 12 px at UI size. It may sit before the wordmark. Never animate it for decoration, and use it no more than once in the chrome of a screen.
