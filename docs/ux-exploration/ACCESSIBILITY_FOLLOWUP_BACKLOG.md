# Accessibility follow-up backlog

Date: 21 December 2026. Status: **deferred on purpose. None of this is done unless a row says otherwise.**

Phase 2 shipped a small P0 accessibility batch (#109) and then a UX-first pass (`PHASE2_UX_IMPLEMENTATION_REPORT.md`). A dedicated accessibility project is planned separately. This list is that project's starting point. Nothing here claims WCAG conformance.

Severity is the expected user impact if left as is: **High** blocks or traps a keyboard or screen-reader user in a core task; **Medium** slows or confuses them; **Low** is polish.

| # | Item | Where | Severity | Status | Prerequisites |
|---|---|---|---|---|---|
| 1 | Updater dialog focus containment and screen-reader validation: `SaveChangesAsk`, `UpdateBeforeRun` and `WhatsNew` use the old hand-built pattern (no Tab loop, no inert background, no focus return). `UpdatingNote` overlays may need an inert background. | `ui/src/components/Update.tsx` | High | Open. Handoff in the P0 report §8 | Updater owner's agreement; reuse `components/Modal.tsx`; keep the "only while idle" Escape rule |
| 2 | Sub-960 px Jobs sheet modality: the sheet overlays the list but has no dialog role. 12 of 25 Tab presses left it at 900 px (P0 report §5.1). | `components/bits.tsx` `QuickView`, `screens/jobs/Matches.tsx` | High | Open | Decide whether the sheet is a modal dialog (08 §5.5 says yes); keep the docked panel non-modal |
| 3 | Narrow Settings rail left focus on an off-screen button after a jump (P0 report §5.7) | `Settings.tsx`, `settings/chrome.tsx` | Medium | **Addressed by the UX layout change, not yet validated manually.** Below 1180 px the Settings section list is left out, and Search setup section picks move focus to the heading. Needs a keyboard and screen-reader check. | Manual check at 1000 and 900 px |
| 4 | Target size (WCAG 2.5.8 AA): many chips, switches and checkboxes are under 24 px in one dimension (audit A-03: 147 of 347 targets in Search setup) | `controls.css`, `settings/fields.tsx`, `ListField.tsx` | Medium | Open | Per-target 24 px audit script; design review of denser lists |
| 5 | Shortcut handler audit: each screen guards its own keys (`[role=dialog]`, `[role=alertdialog]`, text fields). Move the guard into one shared helper, and check every handler against open menus, popovers and dialogs. | `screens/jobs/Matches.tsx`, `Settings.tsx`, `components/Shortcuts.tsx` | Medium | Open. The new `?` handler already ignores typing, menus and open dialogs. | A shared `isTypingOrModal()` helper and tests |
| 6 | ARIA review: count definitions on hover only (08 §3.4), live-region wording for toasts, and the Jobs row's `aria-controls` to the panel | App-wide | Medium | Open | Screen-reader study (item 9) |
| 7 | Skip link to the list (audit A-07: 29 Tab presses from load to the first job) | `App.tsx` | Medium | Open. The shortcut list and `/` help, but are not a skip link. | None |
| 8 | Windows WebView2 at 100, 125 and 150% scaling: dialogs, toasts, Settings list, Search setup, Jobs panel | Windows build | Medium | Not run | A Windows machine with WebView2 and a real GPU |
| 9 | Manual NVDA, Narrator and VoiceOver passes on the main journeys (P0 report §11 checklist, plus the new Settings list, Search setup need tags, Edit words and the shortcuts dialog) | App-wide | High until run | Not run | Screen-reader time |
| 10 | Human usability and accessibility study: 5 to 8 participants, at least 2 who prefer reduced motion and 1 keyboard-only user | App-wide | n/a | Not run | Recruitment and the study script in the P0 report §11 |
| 11 | Loading states announced in words for long waits (audit P1-5): spinners and skeletons now hold still under reduced motion, but not every wait has a status line | `tables.css`, `surfaces.css`, the screens that load | Low | Partly done (visual only) | Inventory of waits |
| 12 | Chart colours: Match buckets are a single ramp now; check non-text contrast (1.4.11) of bar fills against the card in every paint | `analytics.css` | Low | Open | Contrast script per paint |
