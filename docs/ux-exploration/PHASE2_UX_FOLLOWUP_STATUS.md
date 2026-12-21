# Phase 2 UX follow-up: status checkpoint

Agent handoff file, updated after each batch. Branch `claude/phase2-ux-followup`, originally stacked on #113 (`d6f817e`); #113 is merged and #114 now targets `main` (`fea83ed`). Pipeline PR #111 touches only backend files, so it has no UI overlap with this branch.

| Item | State | Notes |
|---|---|---|
| A5 Tailor resume terminology | done | UI labels, toasts, hints, server error text; internal names and API paths unchanged |
| A2 Settings deep links | done | `settingsTarget()` in `settings/chrome.tsx`; tests `test_settings_deep_links_open_their_section` |
| A1 Connection rows | done | `settings/connections.tsx`; states are Not set up / Key saved, not checked / Found on this computer |
| A6 Usage this month, Advanced | done | Usage is a Connections section; Advanced holds the settings file tools (removed from the Settings header) |
| A3 Applications next-date, Board show more | done | `screens/jobs/nextDate.ts` from /api/pipeline lists; Board BATCH = 8, urgent first; Applications order remembered separately (`applicationsOrder`) |
| A4 Skills disclosure | done | `SkillField` in `settings/fields.tsx`: summary line + "Browse suggested skills" (closed when you have skills, open when none) |
| A7 Full-window first run | done | `Welcome.tsx`: Roles (role-group cards over current titles, levels switch), Places, Resume optional; promise aside; focus moves to each step heading; Continue gated on a title and a place |
| A8 Misc gaps | partial | Per-row next-date label done. Remaining, next in priority (UX before more accessibility): list/Board filter parity and three empty/error states; itemised in the report §8 |
| B1 Narrow sheet modal | done | `components/focus.ts` (`inertOutside`, `trapTab`) + `QuickView` sheet mode; test `test_narrow_jobs_sheet_is_a_modal_dialog` |
| B2 Shortcut guard | done | `shortcutBlocked()` in `focus.ts`, used by Jobs keys, Settings `/`, Found on Google `/`, `?` |
| B3 Skip link | done | `App.tsx` "Skip to content": focus to the list row or the h1, address unchanged |
| B4 Target sizes | done (no failures found) | Audit on 7 screens at 1340 and 900 px; regression test `test_pointer_targets_meet_the_24px_minimum_or_its_spacing_exception` |
| B5 Announcements, ARIA, charts | done | Row `aria-controls="job-details"`; sidebar count tips on focus; "Show the numbers" on column charts; chart fill edges 3.9:1 to 5.05:1 |
| B6 Updater dialogs | done, separate commit | Shared `Modal`; logic and payloads untouched; mocked browser test |
| C Cline handoff | done | `CLINE_INTEGRATION_HANDOFF.md` |

Final head: typecheck, two byte-identical builds (ui_dist committed), Python suite 564 passed 1 skipped, browser gate 48 passed, pyflakes and diff check clean, axe 0 violations in 20 states. Full results in `PHASE2_UX_FOLLOWUP_REPORT.md` §2.
