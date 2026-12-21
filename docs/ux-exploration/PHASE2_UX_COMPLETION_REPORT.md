# Phase 2 UX completion report

Branch `claude/phase2-ux-finalization` (PR #116, draft), isolated worktree in the cloud workspace created from `origin/main` at `ce3dadf` (#113 and #114 merged), later merged with `main` at `8f0a64d` (#115). Cline's PR #111 and any local recovery work on your computer were not opened, read or changed; this workspace has no access to your computer's working trees. This branch does not touch `ListField` (#115), appends to the browser gate, and rebuilds `ui_dist` from source.

## 1. Source-of-truth contract (written before the change)

Traced in code at the baseline:

| | List (`Matches applied`) | Board (`Pipeline.tsx`) |
|---|---|---|
| Data | `/api/jobs` via `useJobs()` | same query |
| Population | Application records: `isApplication(status, applied, application_recorded)`, the same rule as the server's `is_application` and `applications_count` (P-09) | Every job past New: lanes are the server's `STATUSES` minus New and Old, so Interested and Skipped are on the board as well as applications |
| Search | `filters.text`, saved in `jw.appliedFilters`; words matched in title, company, locations, stack | local state, lost on view switch and reload; words matched in title, company, region, level, status |
| Closed / repeats / found | `closed` (default shown), `repeats` (default shown), `found` (default any time) in the same saved filters | none |
| Count | "Showing N of M" with M counting open-only when closed are hidden | "N matching" only while searching; lane counts |
| Order | Selected order (Newest, Best match, Fit, Next date), remembered as `jw.applicationsOrder` | Stage columns; in a column: follow-up due first (most overdue first), then latest applied or found, then key |

Decisions:

1. **One shared filter model** for the four fields that mean the same thing in both views: search text, closed postings, repeat postings, found window. It lives in `jw.appliedFilters` (the List's existing key), so saved List preferences carry over; the Board reads and writes only those four fields and leaves the rest alone.
2. **One matching function** (`screens/applications/filters.ts`) is used by both views for those fields, before the List renders or cards are assigned to lanes. The search matches the union of both old haystacks (title, company, locations, region, level, stack, stage).
3. **Populations stay different on purpose.** The List is applications; the Board is a stage board that also holds Interested and Skipped. The Board says so in its count line instead of pretending to be the List.
4. **Counts:** "Showing N of M" in both views, where M is the view's whole population before any filter and N is what the filters leave. The unit is named: "applications" on the List, "jobs on the board" on the Board, with the applications among them given separately. Every application record counts, repeats included (P-09). Lane headers show "N of M" only while a filter hides cards.
5. **Order is stated:** the List names its selected order under the count; the Board states its column and within-column order.
6. List-only filters (region, level, fit, and the rest) do not apply on the Board; when any is set, the Board says which ones.

## 2. What changed

### 2.1 Applications List and Board

| Requirement | Done |
|---|---|
| Search persists across List/Board and reload | Yes. Shared `jw.appliedFilters`; the Board re-reads it whenever the view changes (the Applications screen stays mounted while the List writes it). |
| Closed, repeats, found-window parity | Yes. One rule (`passesShared`) in both views; the Board has Found plus More filters with the List's two switches, in the List's words. "More filters (1)" shows a choice made on the other view. |
| One count definition | "Showing N of M". List: M = every application record (P-09, repeats included). Board: M = every job past New, with the applications among the shown cards named. Lane headers read "N of M" only while a filter hides cards. Nothing estimated. |
| Order explained | List: a line under the count names the selected order (Newest found first; Highest match score first; Highest AI fit score first; Follow-ups due first, then coming up, then no date). Board: "Columns are stages. In each, follow-ups due first (most overdue first), then the latest applied or found date." Tie-break unchanged (key). |
| Board batching | Still 8 per lane with Show N more / Show fewer; every filter change restarts the lanes at 8. |
| Intentional difference | The Board also holds Interested and Skipped (its lanes are the server's stages). The Board lede says so; the count line separates applications. List-only filters (Region, Level, …) are named on the Board when set. |
| Side fixes | The List tab count now uses the application rule (it counted four statuses, missing an applied-then-skipped job). The Interested view had a second, unused search box from the Board toolbar; gone. |

### 2.2 Empty, loading and error states

| Where | Trigger (fixture) | Before | Now |
|---|---|---|---|
| Stats, run charts | `/api/analytics` with `runs: []` | The three run charts vanished | A Runs card: "No runs yet", what will appear, Run now (offered, not pressed) |
| Stats, whole page | `/api/analytics` fails twice (the app retries once) | Error above a skeleton that never ended | Error with Try again; no skeleton; Try again loads the page |
| Settings › Connections | `/api/keys` held, then failing | Every row "Unknown" | Held: "Checking this computer". Failed: "Couldn't read" plus an alert with the error and Try again (re-reads `/api/keys` and `/api/ai`, both local). Success: the real states. "Unknown" no longer exists. Usage this month says when it can't be read. |
| Close matches | `/api/close-matches` held | Bare "Loading close matches" text | The table skeleton with a status line, as every other list |
| Companies, saved postings, Activity, Outreach, Settings | the list read fails twice | Error above an endless skeleton | Error with Try again; no skeleton |
| Jobs, Applications | the jobs or pipeline read fails | Error, no recovery | Error with Try again |
| Board, nothing fits | search or filters hide every card | "No applications fit this search" (search only) | "Nothing on the board fits these filters" with Clear filters; the never-used board says Interested or Applied cards land here |

Try again only repeats this app's own local reads. Nothing new contacts a provider or a job board, and Run now is never pressed for you.

## 3. Tests and checks (final head)

- `npm ci`, `npm run typecheck`: pass. `npm run build` twice: byte-identical; `ui_dist` committed from that build. The baseline build of `main` also matched its committed bundle.
- `pytest tests` (without the browser gate): 564 passed, 1 skipped.
- `pytest tests/browser_gate.py`: 54 passed, run twice on the final head. The first full run (before the last commit) had 3 failures: the board-search test expected the old empty-state wording (updated), the 1000x640 board test caught the Board toolbar's extra row pushing the board below the fold (fixed by folding the switches into More filters), and the Next date and first-run tests, which passed alone and in both later full runs.
- `pyflakes outreach.py app.py tests`, `git diff --check`: clean. Diff checked for keys and secrets: none.
- New tests (7) all fail on `main` at `ce3dadf` and pass here: `test_applications_list_and_board_share_filters_counts_and_order`, `test_board_names_list_filters_it_does_not_apply`, `test_stats_say_no_runs_yet_and_recover_from_a_failed_read`, `test_connections_tell_reading_from_failure_and_never_guess`, `test_close_matches_load_with_the_table_skeleton`, `test_failed_lists_offer_try_again_instead_of_an_endless_skeleton`, plus the updated board-search test.
- Layout: Board, List, Connections and Stats at 900, 1000, 1340 and 1920 px, light and dark: no page overflow and no clipped toolbars, meta lines, rows or cards (32 states, script check plus screenshots).
- axe-core 4.14.1: 0 violations in the 20 standard states and in Connections failed, Stats with no runs and the filtered-empty Board, light and dark. Not a conformance claim.
- Not run: screen readers, Windows WebView2, touch.

## 4. Risks and review order

1. `screens/applications/filters.ts` and the List filter in `Matches.tsx`: the search now also matches region and level on every Jobs view (and stage on Applications), so a search can return a few more rows than before. Everything else in the four shared rules is the same code moved.
2. Saved filters: the Board now writes `jw.appliedFilters`. It merges, so the List's other fields survive.
3. Connections states and the alert.
4. Stats and the sweep (small, mechanical: skeleton only while no error, Try again on local reads).

Overlap: PR #115 (shared tag input) merged into `main` while this PR was open. `main` was merged into this branch (no rebase or force-push); the only conflicts were the generated `ui_dist` files, rebuilt from the merged source. On the merged tree: browser gate 56 passed (this branch's 54 plus #115's two), `pytest tests` 564 passed and 1 skipped, typecheck, pyflakes and diff check clean.

## 5. Deferred

Blocked by Cline recovery (unchanged, see `CLINE_INTEGRATION_HANDOFF.md`): Review/Pending inventory, match and exclusion reasons, hidden-by-rules counts, Companies health grouping. Not in scope here: the accessibility backlog, Dashboard (not one of the four workflows), wording review of existing empty states.
