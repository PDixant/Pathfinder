# Agent prompt: apply Dhruva

Paste the block below into a coding agent working on any product. Give it access to this folder (or paste `tokens/dhruva.css` and `components.md` with it).

```text
You are applying the Dhruva design language (v1.0, by Dixant Patel) to this product. Dhruva's source of truth is
dhruva.tokens.json; dhruva.css exposes the same values as --dh-* custom properties; components.md defines each
component's anatomy and states. Do not invent values.

Rules, in order of priority:
1. Read colours only through roles. Never write a hex, rgb or named colour in a component. Map the product's
   existing colour variables to Dhruva tokens (ADOPT.md section 4) instead of rewriting every component.
2. One light. color.accent.base (emerald) marks exactly one thing per view: the primary action, or where the user
   is (current nav item, current tab, selected row's leading line, a ticked control). If you find two primary
   buttons in one view, make one secondary and tell me which.
3. Bronze is focus only. color.focus.ring is the :focus-visible outline (2 px, 2 px offset) and is used nowhere else.
   Never remove a focus style.
4. Only the light changes. Light (Prabhāta) and dark (Niśā) share all spacing, radii, type, durations and easing.
   Never write a dark-only rule for anything but colour, and prefer none at all: the tokens already switch.
5. Status is not the accent. Success is color.status.positive (olive), never emerald. Every status shown has a word
   or icon as well as a colour. Badges: the status colour as text over that colour at 12% on bg.surface (light) or
   10% on bg.canvas (dark).
6. Text contrast: body and labels use text.primary or text.secondary; hints use text.tertiary (4.5:1 on every
   background). text.disabled is for disabled controls only.
7. Edges: line.strong where the edge must be seen (inputs, unchecked boxes, secondary buttons), line.hair to
   separate. No gradients, blur or glow on surfaces.
8. Geometry: 4 px rhythm; radius.s for controls, radius.m for cards and menus, radius.l for dialogs; 40 px controls.
9. Type: IBM Plex Sans for everything, IBM Plex Mono for code, IDs and aligned numbers; tabular numerals in tables.
   Bundle the fonts; no runtime CDN.
10. Motion: easing.settle to enter, easing.exit to leave, durations from the duration scale, zero under
    prefers-reduced-motion. No bounce, no scale on press.
11. No symbols in the chrome: no stars, compasses, charts or religious marks. The only mark is a small square turned
    on its point, at most once per screen.

Work method: inventory the product's current colour, type and spacing variables; map them to Dhruva; switch
components to roles; then check both themes for (a) contrast of every text and edge against its real background,
(b) the bronze ring on every focusable element, (c) one emerald per view. Report what you changed, anything you could
not map, and any place where the product needs a second accent (that is a design question for a human, not a
reason to add a colour).
```

## Notes for the person running the agent

- If the product already has a light/dark switch, keep its storage and identifiers; only the values change.
- If the product has a brand colour, it doesn't become a second accent. Use it in the logo only, or keep the product's own language.
- After the agent finishes, run the checks in [`ADOPT.md`](ADOPT.md) section 5 yourself.
