<div align="center">

# Design

**Pathfinder is built in Kanso. Sandhyā, Dhruva and Utthāna are themes you can switch to under Settings, Appearance. Kanso, Sandhyā and Dhruva are by [Dixant Patel](https://github.com/PDixant); Utthāna is by [Mridul Sharma](https://www.linkedin.com/in/mridulsharma9/).**

<table>
  <tr>
    <td align="center" width="50%"><a href="Kanso-Design-Language.pdf"><img src="cover.png" alt="The cover of Kanso, a design language for calm, crafted software, by Dixant Patel" width="340"></a></td>
    <td align="center" width="50%"><a href="Sandhya-Design-Language.pdf"><img src="sandhya-cover.png" alt="The cover of Sandhyā, a design language drawn from 288 photographs, by Dixant Patel" width="340"></a></td>
    <td align="center" width="33%"><a href="Dhruva-Design-Language.pdf"><img src="dhruva-cover.png" alt="The cover of Dhruva, a design language for steady, exact software, by Dixant Patel" width="340"></a></td>
  </tr>
  <tr>
    <td align="center"><b><a href="Kanso-Design-Language.pdf">Kanso (PDF, 27 pages)</a></b></td>
    <td align="center"><b><a href="Sandhya-Design-Language.pdf">Sandhyā (PDF, 20 pages)</a></b></td>
    <td align="center"><b><a href="Dhruva-Design-Language.pdf">Dhruva (PDF, 16 pages)</a></b></td>
  </tr>
</table>

[Kanso](#kanso) · [Sandhyā](#sandhyā) · [Dhruva](#dhruva) · [Utthāna](#utthāna) · [The logo](#the-logo) · [Where the PDFs are silent](#where-the-pdfs-are-silent) · [In the code](#in-the-code)

</div>

## Kanso

Warm paper, black ink and one colour of light. Kanso sets out the feelings, ten principles and fixed values (colour, type, space, shape, motion and components) that every screen is built from, so the whole app looks like one family. Dixant made Kanso for Pathfinder and shares it here under the same MIT license as the code: you're welcome to build with it, and to credit him when you do.

### How Pathfinder uses it

| Part | In Pathfinder |
|---|---|
| **Type** | Instrument Serif for page titles and the one number that matters on a screen. Jost for everything else. Geist Mono for search queries and the log. |
| **Colour** | Warm paper and ink, with one paint per screen: **Structural** (blue) for Today, Jobs, Companies and Activity, **Nori** (green) for Pipeline and Outreach, and **Sumi** (ink only) for Settings. |
| **Light** | The paint appears only as light: the short line beside the active screen, tab and selected row, the focus ring, and the corner brackets on a chosen person in Outreach. |
| **Space** | A long lead-in above each page, white cards on the paper with no borders, and one ink line under each page title. |
| **Detail on request** | Simple first: your companies show as one bar until you ask to see every company, and Settings sums itself up in plain words. |
| **Light and dark** | Pathfinder follows your computer's setting, or the one you pick under Settings, Appearance. Dark mode has its own values from the PDF, not an automatic flip. |
| **Themes** | Kanso changes its paint by screen: Structural, Nori and Sumi. Sandhyā, Dhruva, Ujās and the community theme Utthāna each dress the whole app. |

## Sandhyā

*Sandhyā* (संध्या) is twilight, the joining of day and night. Dixant drew it from 288 of his own photographs: fog, mountains, night skies and small living things. It has four principles (one light in a large quiet; ease before effect; space is the material; the signature is earned) and two themes that are not one look flipped, but two moods.

| | Ekānta (एकान्त), light | Sūkṣma (सूक्ष्म), dark |
|---|---|---|
| **Mood** | Solitude and scale | Calm and precision |
| **Ground and ink** | Mist `#EDEFF1`, slate `#272C35` | Night `#0E0C0A`, starlight `#DCDBDA` |
| **The one light** | Ember `#A84400` | Amber `#F0952A` |
| **Corners** | Soft: 4, 10, 14 and 24 px | Almost square: 1, 2, 2 and 4 px |
| **Motion** | Slow, a long glide | Short and exact |

<table>
  <tr>
    <td width="50%"><img src="../screenshots/sandhya-light.png" alt="Jobs in Ekānta: cool grey, slate text, condensed heading and one ember button"></td>
    <td width="50%"><img src="../screenshots/sandhya-dark.png" alt="Today in Sūkṣma: warm near-black, starlight text and one amber button"></td>
  </tr>
</table>

**To use it:** Settings, Appearance, Theme, Sandhyā. It follows your light or dark choice. The type is Mona Sans, condensed for headings, with Monaspace Neon for code and the log. Sandhyā shares Kanso's value names, so the same components wear either one.

## Dhruva

*Dhruva* (ध्रुव) is Sanskrit for fixed and steady, and a name for the pole star. It is Dixant's third language and the first made for any product, not just this one: its tokens, component spec, adoption guide, agent prompt and a non-Pathfinder specimen live in [`dhruva/`](dhruva/). Its one rule: geometry, type and motion are identical by day and night, and only the light changes.

| | Prabhāta (प्रभात), light | Niśā (निशा), dark |
|---|---|---|
| **Mood** | Daybreak, clear and bright | Night that keeps its colour |
| **Ground and ink** | Stone `#F3F5F2`, green-black `#13201A` | Mineral green `#0B110F`, moonstone `#E3ECE7` |
| **The one light** | Emerald `#0B6E4F` | Emerald `#5CCB9F` |
| **Focus** | Bronze `#8F4F2E` | Bronze `#C18E62` |
| **Corners and motion** | 2, 6, 10, 16 px; settles in 160 to 380 ms | the same |

<table>
  <tr>
    <td width="50%"><img src="../screenshots/dhruva-light.png" alt="Jobs in Prabhāta: clear stone, green-black text and one emerald button"></td>
    <td width="50%"><img src="../screenshots/dhruva-dark.png" alt="Applications in Niśā: deep mineral green, moonstone text and one emerald button"></td>
  </tr>
</table>

**To use it:** Settings, Appearance, Theme, Dhruva. The type is IBM Plex Sans with IBM Plex Mono. In Pathfinder, Dhruva's values come from [`dhruva/tokens/dhruva.tokens.json`](dhruva/tokens/dhruva.tokens.json) and a test fails if [`ui/src/styles/dhruva.css`](../../ui/src/styles/dhruva.css) drifts from it.

## Ujās

*Ujās* (ઉજાસ) means light, brightness, radiance: a design language of measured light, made for any product. It uses true greys on a photographic zone scale and one leaf green. The light theme is **Savār** (morning) and the dark theme is **Rāt** (night); Rāt is metered again rather than inverted. The complete, frozen kit is in [`ujas/`](ujas/): the [book](ujas/Ujas-Design-Language.pdf), specification, DTCG tokens, reference CSS, specimens, adoption guide and agent prompt. Pathfinder adopts it through one adapter ([notes](../design-system/ujas-adapter.md)).

<table>
  <tr>
    <td width="50%"><img src="../screenshots/ujas-light.png" alt="Jobs in Savār: true greys and one leaf-green button"></td>
    <td width="50%"><img src="../screenshots/ujas-dark.png" alt="Applications in Rāt: dark greys, rim-lit cards and a light leaf-green button"></td>
  </tr>
</table>

**To use it:** Settings, Appearance, Theme, Ujās.

## Utthāna

*Utthāna* (उत्थान) means rising up, being lifted. [Mridul Sharma](https://www.linkedin.com/in/mridulsharma9/) created it for EmotionallyElevated, an anonymous board where people pin what they're carrying and get kindness back. It's a theme here with his permission.

| | Prasāda (प्रसाद), light | Āvega (आवेग), dark |
|---|---|---|
| **Mood** | Clarity and calm of mind | A surge, a current of feeling |
| **Ground and ink** | Paper `#F7F5F2`, graphite `#2B2B2F` | Midnight `#0B1220`, moonlight `#E6EAF2` |
| **The one light** | Lift `#6C5CE7` | Lilac `#A29BFE` |

<table>
  <tr>
    <td width="50%"><img src="../screenshots/utthana-light.png" alt="Jobs in Prasāda: warm paper, graphite text and one purple button"></td>
    <td width="50%"><img src="../screenshots/utthana-dark.png" alt="Today in Āvega: midnight blue, pale text and one lilac button"></td>
  </tr>
</table>

Pathfinder borrows its colours, corners, motion and typeface, Plus Jakarta Sans. Its principles, words and safety patterns are made for EmotionallyElevated, so they aren't repeated here.

> [!NOTE]
> Utthāna belongs to Mridul Sharma and isn't covered by this repo's MIT license. Ask him before using it in something of your own.

## The logo

<img src="../../jobwatcher/assets/logo.svg" alt="Pathfinder's logo: two ink corner brackets framing a blue dot on warm paper" width="96">

Two of Kanso's L-brackets, the mark it uses for a chosen thing, frame one jewel of Structural light: the job you were looking for, found. It's drawn in paper, ink and one paint like every screen, so it needs no colours of its own.

- **Everywhere:** the window and taskbar icon (`jobwatcher/assets/icon.ico` and `icon.png`), the side bar, the browser tab and this repo.
- **In the app** it takes the theme's own paper and ink, so it sits quietly in dark mode, and its jewel glows while a run goes.
- **Small sizes** (16, 24 and 32 px) are drawn on whole pixels rather than scaled down, so the brackets stay crisp in the taskbar.
- **To change it,** edit [`packaging/make_icons.py`](../../packaging/make_icons.py) and run `python packaging/make_icons.py`; it writes every size and the SVG. Keep the in-app copy in `bits.tsx` (`Logo`) in step.

## Where the PDFs are silent

Kanso asks that any choice it doesn't cover is listed. These are Pathfinder's:

- **Paints by area.** Pipeline and Outreach (the long game of applying) wear Nori. Settings, a document-like screen, is Sumi.
- **Light in the dark.** In dark mode the active line and focus ring use each paint's light text colour, because Structural's deep blue barely shows on near-black.
- **The lead-in** is 128 px measured from the top of the window, with the slim top bar inside it, so tables keep their room.
- **Text boxes** are 44 px high (the medium control height) rather than 56, because Settings has dozens of fields.
- **Status badges** mix their tint on white, so small badge text passes WCAG AA on the paper as well as on cards.
- **The logo** is Pathfinder's own mark, made from Kanso's L-bracket and jewel rather than taken from the PDF.
- **Company results** use status colours in an order checked for colour-blind readers: Read, Paused, Nothing readable, Check by hand, No board found. A board that failed is drawn as a ring, never by colour alone.

And for Sandhyā:

- **Company results** keep Kanso's checked status colours, so the bar stays readable for colour-blind people.
- **Page spacing** stays Kanso's. Sandhyā's 192 px gaps are made for a photography site, and tables need the room.
- **Sūkṣma's buttons** are square, as its components page draws them. Filter pills stay round.
- **Captions on tinted grounds** use the secondary text colour, because the tertiary one falls just under 4.5:1 there.
- **Error text in Sūkṣma** is always the lighter red the PDF gives for text.

And for Utthāna:

- **Kalam, its handwriting,** isn't used. It's kept for words people pin on a board, and Pathfinder has none.
- **Codes and the log** stay in Geist Mono. Utthāna has no monospaced type, and columns need to line up.
- **Small text on tinted grounds** is a darker graphite (`#5E5C62`), so it reaches 4.5:1.
- **Company results** keep Kanso's checked status colours here too.

And for Dhruva:

- **Company results** keep Kanso's checked status colours, as in every theme.
- **Blocked actions** (no AI key yet) keep the shared caution styling, so they read the same in every theme.
- **Page spacing and control heights** stay Pathfinder's; Dhruva's own 40 px controls apply to new products.

## In the code

Every value is a CSS custom property at the top of [`ui/src/styles.css`](../../ui/src/styles.css), named after the PDF's tokens (`--canvas`, `--surface`, `--paint`, `--light` and so on). Dark values sit under `:where([data-theme="dark"])`, so they apply when the theme (set from Settings, Appearance, or your computer) is dark, without changing which rule wins. Sandhyā and Utthāna are each one block under "whole themes", on `:root[data-paint-choice="sandhya"]` and `"utthana"`. The shared pieces (icons, the Mesh texture, the jewel dots, tabs with the sliding line) are in [`ui/src/components/bits.tsx`](../../ui/src/components/bits.tsx).

<sub>Kanso design language © 2026 Dixant Patel, under the [MIT license](../../LICENSE). Kanso draws on Wealthsimple, Sanzo Wada's *A Dictionary of Color Combinations* and three cars, as credited on its last page. Those names are trademarks of their owners, referenced only as inspiration; neither Kanso nor Pathfinder is affiliated with or endorsed by any of them. Sandhyā design language © 2026 Dixant Patel, under the same license; none of the photographs it draws on are included here. Utthāna design language © Mridul Sharma, used with permission and not covered by the MIT license. Dhruva design language © 2026 Dixant Patel, under the same license. Instrument Serif, Jost, Geist Mono, Mona Sans, Monaspace Neon, Plus Jakarta Sans, IBM Plex, Anek Gujarati and Martian Mono are under the SIL Open Font License. Ujās design language © 2026 Dixant Patel, MIT.</sub>
