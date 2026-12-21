# Phase 2 UX completion report

Branch `claude/phase2-ux-finalization`, isolated worktree created from `origin/main` at `ce3dadf` (#113 and #114 merged). Cline's PR #111 and any local recovery work were not opened, read or changed. Open PR #115 (shared tag input) touches `ListField.*`, `tests/browser_gate.py` and `ui_dist`; this branch does not touch `ListField`, appends to the browser gate, and rebuilds `ui_dist` from source.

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
