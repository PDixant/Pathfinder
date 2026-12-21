# Phase 2 UX follow-up: status checkpoint

Agent handoff file, updated after each batch. Branch `claude/phase2-ux-followup`, stacked on `claude/phase2-ux` (#113 head `d6f817e`). Base `main` at `9e93ebd`. Pipeline PR #111 touches only backend files, so it has no UI overlap with this branch.

| Item | State | Notes |
|---|---|---|
| A5 Tailor resume terminology | done | UI labels, toasts, hints, server error text; internal names and API paths unchanged |
| A2 Settings deep links | done | `settingsTarget()` in `settings/chrome.tsx`; tests `test_settings_deep_links_open_their_section` |
| A1 Connection rows | done | `settings/connections.tsx`; states are Not set up / Key saved, not checked / Found on this computer |
| A6 Usage this month, Advanced | done | Usage is a Connections section; Advanced holds the settings file tools (removed from the Settings header) |
| A3 Applications next-date, Board show more | done | `screens/jobs/nextDate.ts` from /api/pipeline lists; Board BATCH = 8, urgent first; Applications order remembered separately (`applicationsOrder`) |
| A4 Skills disclosure | done | `SkillField` in `settings/fields.tsx`: summary line + "Browse suggested skills" (closed when you have skills, open when none) |
| A7 Full-window first run | done | `Welcome.tsx`: Roles (role-group cards over current titles, levels switch), Places, Resume optional; promise aside; focus moves to each step heading; Continue gated on a title and a place |
| A8 Misc gaps | pending (after Batch B) | |
| B1 Narrow sheet modal | done | `components/focus.ts` (`inertOutside`, `trapTab`) + `QuickView` sheet mode; test `test_narrow_jobs_sheet_is_a_modal_dialog` |
| B2 to B6 | pending | |

Commands run on this checkpoint: `npx tsc --noEmit`, `npm run build`, targeted gate tests (pass), full Python suite (564 passed, 1 skipped). Note: `pytest -k "ai or tailor or convert"` alone fails two `test_server.py` tests on the #113 head too (test-order dependence); the full suite passes.
