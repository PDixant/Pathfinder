# Accessibility follow-up backlog

Date: 21 December 2026. Status: **reconciled after the follow-up round (`claude/phase2-ux-followup`). A row is done only where it says so; automated checks are not manual validation.**

Phase 2 shipped a small P0 accessibility batch (#109) and then a UX-first pass (`PHASE2_UX_IMPLEMENTATION_REPORT.md`). A dedicated accessibility project is planned separately. This list is that project's starting point. Nothing here claims WCAG conformance.

Severity is the expected user impact if left as is: **High** blocks or traps a keyboard or screen-reader user in a core task; **Medium** slows or confuses them; **Low** is polish.

| # | Item | Where | Severity | Status after the follow-up round | Still needed |
|---|---|---|---|---|---|
| 1 | Updater dialog focus containment | `components/Update.tsx` | High | **Implemented (B6, separate commit 1e43b26).** All four surfaces use `Modal`; the save-changes question is an alertdialog that ignores outside clicks; install notes hold the window; Escape cancels Update before this run only while idle. Logic and payloads unchanged. Mocked browser test. | Screen-reader pass (item 9); `UpdateBeforeRun` has no browser test (it needs a real Run now path) |
| 2 | Sub-960 px Jobs sheet modality | `bits.tsx` `QuickView` | High | **Implemented (B1).** At sheet widths the panel is `role="dialog"` + `aria-modal`, the rest is inert, Tab stays inside (25 and 25 presses, no escape), Escape returns focus to the row, and resizing to docked removes all of it. | Screen-reader pass |
| 3 | Narrow Settings rail focus | `Settings.tsx`, `settings/chrome.tsx` | Medium | Unchanged: addressed by the layout change in #113, not validated manually. Deep links (A2) now move to the section without a rail. | Manual keyboard and screen-reader check at 1000 and 900 px |
| 4 | Target size (2.5.8) | App-wide | Medium | **Audited, no failures found (B4).** 7 screens at 1340 and 900 px: every target under 24 px is inline text or meets the spacing exception. A regression test runs the same audit. Earlier "147 of 347" counted size only, not the exception. | Touch-device check; the audit does not cover open menus or the Welcome window |
| 5 | Shared shortcut guard | `components/focus.ts` | Medium | **Implemented (B2).** `shortcutBlocked()` used by Jobs keys, Settings `/`, Found on Google `/` and `?`. The new test also passes on the #113 head, so it guards the consolidation rather than proving a fixed bug. | Check future handlers use it |
| 6 | ARIA review | App-wide | Medium | **Partly implemented (B5).** Row `aria-controls="job-details"` while the panel is open; sidebar counts and rail names explained on keyboard focus (not hover only). Toast wording not reviewed. | Live-region wording review in the screen-reader study |
| 7 | Skip link | `App.tsx` | Medium | **Implemented (B3).** First Tab stop; focus goes to the selected or first row (one Tab + Enter instead of 29 Tabs) or the page heading; the address does not change. | Screen-reader pass |
| 8 | Windows WebView2 scaling | Windows build | Medium | Not run | A Windows machine |
| 9 | NVDA, Narrator, VoiceOver passes | App-wide | High until run | Not run | Screen-reader time |
| 10 | Human study | App-wide | n/a | Not run. An executable protocol is in `PHASE2_UX_FOLLOWUP_REPORT.md` §6; no results exist. | Recruitment |
| 11 | Loading states in words | Screens that load | Low | Unchanged (partly done). Updater install steps are now a polite status. | Inventory of waits |
| 12 | Chart non-text contrast (1.4.11) | `analytics.css` | Low | **Implemented (B5).** Measured: the four lighter fills fell as low as 1.13:1 against the card (all but one under 3:1 in light); they now carry an edge of 3.9:1 (dark, Sumi) to 5.05:1. Column charts gained a visible "Show the numbers" table. | Visual review of the edge in Figma |
