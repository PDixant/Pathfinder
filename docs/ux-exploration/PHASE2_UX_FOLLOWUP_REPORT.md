# Phase 2 UX follow-up: implementation report

Branch `claude/phase2-ux-followup`, stacked on `claude/phase2-ux` (#113, head `d6f817e`). Draft PR, not merged, no release, no version bump. Date: 21 December 2026.

This round favoured working implementation over polish, as asked. Everything below runs and has a test unless the row says otherwise. Nothing here claims WCAG conformance or that Phase 2 is complete.

## 1. What was built

| Batch | Item | Commit | Test |
|---|---|---|---|
| A5 | "Tailor resume" wherever a person reads it (buttons, progress, toasts, hints, AI error text). Internal names, `/api/jobs/tailor` and the `.tex` marker unchanged. | 8331dbd | footer assertion in the Jobs gate |
| A1 | Connections status rows: Web search, People lookup, AI, LaTeX, Gmail drafts. Only what is known locally: Not set up / Key saved, not checked here / Found on this computer / Unknown. No provider calls, no new endpoints. | 4eafd0c | `test_connections_rows_say_what_is_known` |
| A2 | Settings deep links `#/settings?tab=…&section=…`, legacy aliases, opens `<details>` targets | 4eafd0c | `test_settings_deep_links_open_their_section`, redirect test updated |
| A6 | Usage this month (meters) under Connections; new Advanced category holds the settings file tools | 4eafd0c | category count 7 |
| A3 | Applications "Next date" order (due, coming up, no date) from `/api/pipeline`; Board lanes in batches of 8 with Show N more / Show fewer | 502be0e | `test_applications_next_date_order_and_board_batches` |
| A4 | Skills: summary line, catalogue behind "Browse suggested skills" when you already have skills | 0ce6a18 | skills test updated |
| A7 | Full-window first run: Roles (role-group cards that edit the visible titles, levels switch), Places, Resume optional; focus moves to each step heading; Continue gated | 7b8cc33 | `test_first_run_role_groups_edit_titles_visibly` + first-launch tests |
| A8 | Each application row states its next date (partial batch; see §5) | 40ecb23 | assertion in the A3 test |
| B1 | Narrow Jobs sheet is a modal dialog; docked panel stays a region | f03a749 | `test_narrow_jobs_sheet_is_a_modal_dialog` |
| B2 | One guard for single-key shortcuts (`shortcutBlocked`) | 4d61c06 | `test_single_key_shortcuts_never_fire_while_typing_or_in_a_layer` |
| B3 | Skip to content: first Tab stop, focus to the list row or heading, address unchanged | 67134da | `test_skip_link_reaches_the_list_in_one_tab` |
| B4 | Target-size audit (2.5.8): no failures; regression test on 7 screens, 2 widths | c8d5ef5 | `test_pointer_targets_meet_…` |
| B5 | Row `aria-controls`, count explanations on focus, "Show the numbers" for column charts, chart fill edges | 7b0e72c | `test_counts_charts_and_the_details_panel_explain_themselves_without_hover` |
| B6 | Updater dialogs on the shared Modal, presentation only, isolated commit | 1e43b26 | `test_updater_dialogs_share_the_modal_pattern_and_never_install_here` (all update calls mocked) |
| C | Pipeline handoff | 823c16a | `CLINE_INTEGRATION_HANDOFF.md` |

## 2. Validation (run on the final head)

- `npm ci`, `npm run typecheck`, `npm run build` twice: bundles byte-identical; rebuilt `ui_dist` committed (a1d2aef).
- `pytest tests` (excluding the browser gate): 564 passed, 1 skipped. One run without `PLAYWRIGHT_BROWSERS_PATH` failed `test_keyboard_focus_stays_in_the_open_note` because the browser was not found; with it set, it passes.
- `pytest tests/browser_gate.py`: 48 passed.
- `pyflakes outreach.py app.py tests`: clean. `git diff --check`: clean.
- New tests against the #113 head: 9 of the 11 new or changed tests fail there, as expected. Two pass on #113: the shortcut test (the old per-screen guards already covered those cases, so it guards the consolidation) and the target-size test (a regression guard by design).
- axe-core 4.14.1, tags wcag2a/aa, 21a/aa, 22aa: 0 violations in 20 states (Jobs, Jobs with details, Connections, Search setup, Advanced, Applications list and Board, Stats, Companies, each in light and dark via `prefers-color-scheme`; narrow sheet at 900 px; Welcome). Zero axe findings is not WCAG conformance.
- Chart non-text contrast measured in both schemes and all six paints (§4).
- Not run: screen readers, Windows WebView2 scaling, touch devices, a human study.

Known test-order quirk (also on #113): `pytest -k "ai or tailor or convert"` alone fails two `test_server.py` tests; the full suite passes.

## 3. Decisions taken without asking (all reversible)

- "Tailor resume" is the visible verb; "convert" stays in code and the API.
- Connection rows show "Key saved, not checked here" rather than any health claim, because a saved key is not proof the service works.
- Usage lives under Connections; the settings file tools moved from the Settings header to a new Advanced category.
- Board batch size is 8; urgent cards sort first in a lane.
- The first-run window has three steps; "Skip setup" became "Set up later" with the same behaviour.
- The skip link targets the list row rather than `main`, so triage keys work immediately.
- Sidebar count explanations use a small tip fixed beside the item (the sidebar scrolls, so an absolutely placed tip would be clipped); the `title` attribute was removed to avoid a double tooltip.
- Chart fills keep their ramp colours and gain a 1 px edge instead of being darkened, so the Match ramp still reads strongest-darkest.
- Install-progress dialogs cannot be closed with Escape or an outside click.

## 4. Measurements

Chart fill contrast against the card (`.an-card`):

| | Before (lowest fill) | Edge after |
|---|---|---|
| Light, all paints | 1.25:1 (weak) | 4.99:1 to 5.05:1 |
| Dark, all paints | 1.13:1 (weak, Sumi) | 3.90:1 (Sumi) to 4.53:1 |

The blue count fill (about 7:1) and the strong fill (5.1:1 or more) needed nothing.

Target size: 0 failing targets on Jobs, Search setup, Connections, Runs, Applications list and Board, and Companies at 1340 and 900 px. Not covered: open menus, popovers, the Welcome window, touch.

## 5. Not done, and why

- **A8 remainder:** see §8. Time went to Batch B; the per-row next date was the highest-value gap.
- **Pipeline-dependent UI** (Review/Pending inventory, match and exclusion reasons, hidden counts, Companies health grouping): waiting on Cline's contracts, as the brief requires. Placement is in the handoff.
- **`UpdateBeforeRun` browser test:** it needs the real Run now path to raise the question; the dialog shares the tested Modal and its Escape rule is unchanged in code.
- **Backlog item 3** (narrow Settings focus) and **11** (loading states in words): unchanged; see the backlog.

## 6. Study protocol (executable; no results exist)

Purpose: check that the follow-up changes help real people, including keyboard-only and reduced-motion users. Not run.

- **Participants:** 5 to 8 people looking for software jobs; at least 1 keyboard-only, 1 screen-reader user (NVDA or VoiceOver), 2 who use reduced motion. Compensated; consent recorded; no personal resumes (use the fixture resume).
- **Setup:** fixture home (`tests/browser_fixture.py`, fresh for task 1), 1340 px window and one session at 900 px. Think-aloud; screen and audio recorded with consent.
- **Tasks:**
  1. First run: set up roles and places, then save without running (success: titles and places saved; time; errors).
  2. Review three new jobs and mark one Interested, using only the keyboard if that is how you work (success: one decision; Tabs to the first job).
  3. Find which application needs a follow-up first (success: names the top Next date row).
  4. Check whether web search is set up and how many searches are left this month (success: reads the Connections row and meter correctly; note any belief that "Key saved" means "working").
  5. On Stats, say how many new matches the latest run found without hovering (success: uses Show the numbers or the sr table).
  6. At 900 px, open a job's details and return to the list (success: focus returns to the row; no trap or escape).
- **Measures:** task success, time, errors, Tab count for task 2, SEQ (1 to 7) after each task, SUS at the end, verbatim confusions.
- **Analysis:** report per task; any task under 80% success or any keyboard trap is a P0 for the next round. Report numbers as observed; do not extrapolate from fewer than 5 sessions.

## 8. Remaining UX work (A8), prioritised ahead of further accessibility work

Ordered by user impact. None of it needs a pipeline contract; Cline-dependent work stays in `CLINE_INTEGRATION_HANDOFF.md`.

### 8.1 Applications list and Board filter parity

Found in code (`screens/jobs/Matches.tsx` for the list, `screens/Pipeline.tsx` for the Board):

| Gap | List today | Board today | Proposed |
|---|---|---|---|
| Search text | Remembered (`appliedFilters`) | Local state, lost on reload or view switch | One shared, remembered search for both views |
| Filters (closed postings, repeats, found window) | Filter chips | None; every card shows | Same chips on the Board, or a line saying "Board shows all applications" so the difference is stated, not discovered |
| Order | Found / Match / Next date (remembered) | Lanes always urgent first | Board keeps urgent first; label it in the lane header so both views say how they sort |
| Count | "Showing N" | "N matching" | One wording for both |

Test to add: set a search and a filter on the list, switch to Board and back, reload; both views agree.

### 8.2 Remaining empty and error states

| Where | Gap | Proposed |
|---|---|---|
| Applications › Stats (`Analytics.tsx`) | No whole-page empty state: with no runs the run charts disappear silently and cards show zeros | One "No runs yet" empty state with Run now, like Activity |
| Settings › Connections (`settings/connections.tsx`) | No error state if `/api/keys` or `/api/ai` fails; rows can only fall back to "Unknown" with no reason | An ErrorNote above the rows; rows stay "Unknown" (never an invented status) |
| Close matches (`CloseMatches.tsx`) | Loading is a bare "Loading close matches" line, unlike the table skeletons elsewhere | Use `TableSkeleton` with the same label |
| Board search with no results | Covered | n/a |
| Companies, Activity, Found on Google, Outreach, Jobs | Empty and error states present | Wording review only, in the next round |

Fixture tests to add: route-mock a 500 on `/api/keys`, and a fresh home with no runs on Stats.

## 7. For the next review round

Review in this order: B1 and B6 (focus behaviour), A7 (first run), A1 (status wording), then the rest. The status checkpoint is `PHASE2_UX_FOLLOWUP_STATUS.md`; the pipeline handoff is `CLINE_INTEGRATION_HANDOFF.md`; the reconciled accessibility list is `ACCESSIBILITY_FOLLOWUP_BACKLOG.md`.
