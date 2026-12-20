# Round 2 redesign: retained deviations and product decisions

Figma file `pAKEhK31knYYaItu8u07Ag`, page "Round 2" (`9:1316`), is the visual reference. This file records where the app deliberately differs from it, and the product decisions taken during the first implementation pass (UI remediation phases A to E, December 2026). Every item is reversible. Items marked **Flag** change what the user sees or how a number is defined, so they deserve a look before release.

## Retained deviations

| ID | Deviation | Why |
|---|---|---|
| D-01 | Places stay the Regions editor; R2 07 and R2 19 draw a flat chip list | The Regions editor keeps place groups and exact-code rules |
| D-02 | Posted within is stored and edited in hours; Figma draws days | The setting has always been hours |
| D-03 | Settings tabs are 40 px tall and wrap; R2 07 draws one row at 36 to 38 px | Eight tabs do not fit one row at 1000 px; the underline now follows the active tab on either row |
| D-04 | Per-screen paints (Settings yellow and black, Applications and Outreach green); Figma uses the blue paint | Appearance feature; open choice for Dox |
| D-05 | Fields omitted from R2 08 (search service, searches per day, look back, job sites, open lists, careers lookups) are kept | They are live settings |
| D-06 | The Found on Google badge counts saved searches; Figma shows "6 new" | The API has no count of new results |
| D-07 | The Companies panel is 380 px as drawn; other side panels are 360 px | Approved by Dox |
| D-08 | Job panel actions stay in a sticky footer; R2 04 puts them under the title | They stay in view while the panel scrolls. **Flag** |
| D-09 | The Companies panel closes with a text "Close" button like the other panels | One panel pattern |
| D-10 | Side panels sit beside the list; below 960 px they stack under it | The desktop window minimum is 1000 × 640 |
| D-11 | Columns step aside while a panel is open (All saved postings keeps First seen, Title, First miss; Companies keeps Company, Last run, Board, Matches) | Keeps the list readable beside the panel |
| D-12 | Jobs rows keep the "New" label before Applied, Skip and Move; R2 02 shows only Applied and Skip | Status visibility is covered by the browser tests and the existing triage design |
| D-13 | Jobs rows keep a separate warning line (work permit, years asked) when a job has one; such rows are 73 px instead of 61 | Warnings should not be cut off by the ellipsis on the company line |
| D-14 | The Welcome dialog keeps its three steps (Welcome, Your search, Resume) and the full Places editor; R2 19 shows a two-step progress bar and place chips | Same flow as before, new container |

## Product decisions

| ID | Decision | Detail |
|---|---|---|
| P-01 | **Today's "new match"** | Open, still New, and not a repeat of a job already listed (the folding Your matches uses). The same list feeds the intro ("decide on N new matches"), the step count and "N more in Jobs". The step says where the list comes from: "since 7:02 AM" (latest run), "in the last day", or "Latest N" (nothing new). "All N in Jobs" stays the Your matches count, the same number as the sidebar. **Flag**: applications and repeats no longer count as new on Today. |
| P-02 | **Stats tiles** | Open matches (with the Good or Strong count and share), Applied (share of matches), Heard back (replies and response rate, from the Applications data), Follow-ups due. "Opened, last N days" left the tiles; opens are still in the funnel and in Your usage. Figma's "this week" tiles were not built: the tracker has no dated weekly counts for them, and none are estimated. **Flag** |
| P-03 | **Welcome** | A 760 px dialog over Today on a scrim, as R2 19 draws it; it was a full page. Same steps, fields and actions. |
| P-04 | Save button label | "Save and re-filter" when the change re-filters saved postings (resume, jobs, places, ranking); otherwise "Save changes". |
| P-05 | Side panel sizes | Standard 360 px (All saved postings, Board, Close matches), drawer 380 px (Companies), wide up to 648 px only for the job panel on Jobs. Board lanes may narrow to 112 px beside a panel so all five fit at 1280 and 1340. |
| P-06 | Jobs row content | Match shows the word only (reason in the tooltip and the panel). Move is an icon button with its full accessible name. Found shows the time only when rows are grouped by day. At 1100 px and below, Find recruiter keeps its icon and accessible name and drops the visible word. |
| P-07 | Control heights | Two tokens: `--control-h` 36 px and `--control-h-sm` 30 px, used by legacy `.button`, coss `Button`, inputs, chips and status pills. Tabs stay 40 px. |
| P-08 | Settings header | One row at 1280: title, then search, file pill, Open folder, Copy TOML. The tab row's hairline ends the header (the second rule is gone). |

## Test changes

- `tests/browser_gate.py`: the Settings save step accepts "Save changes" or "Save and re-filter" (P-04). No other test changed.

## Count glossary (R2-02, Round 2)

Every number below was traced to its source on the demo data (90 tracked postings). "Folded" means a job posted several times counts once (`same_job_groups`), the rule `counts.py` states for every screen.

| Name on screen | Where | Kind | Definition (source) | Demo |
|---|---|---|---|---|
| **Your matches** (sidebar Jobs, Jobs tab) | Sidebar, Jobs | Snapshot, 5-day window | Open, folded, Found in the last 5 days unless notes, outreach or a tailored resume keep it; applications included (`counts.your_matches_count`) | 32 |
| **New matches** | Today | Time-windowed | Open, still New, folded, found since the last check (or the last day, or the latest few when nothing is new) (`Dashboard.tsx`, P-01) | 11 |
| **Still New** | Applications board link | Snapshot, any date | Open, status New, folded (`Pipeline.tsx`) | 14 (was 40 before folding) |
| **Open matches** | Stats tile | Snapshot, any date | Open, status New or Old, not an application, folded (`analytics.build`; same as `counts.match_counts["open"]`) | 25 |
| **Shortlisted** | Applications board | Snapshot | Open jobs whose AI fit verdict is Apply (`pipeline_stats.fit.APPLY`); 0 without an AI key | 0 |
| **Applied** | Applications board | Lifetime | Every posting with an application status (Applied, Interviewing, Offer, Rejected) or an application date (`tracked.is_application`), not folded | 18 |
| **Applied** | Stats tile and funnel | Lifetime | Postings with status Applied, Interviewing, Offer or Rejected, **folded** (`analytics.build`) | 16 |
| **Heard back** | Applications board, Stats | Lifetime | Applications now Interviewing, Offer or Rejected (`pipeline_stats`) | 6 |

Why they disagreed:
- 32 vs 25 vs 14 vs 11 are different questions: the 5-day window plus applications, unacted at any date, New only, and since the last check. Each is now named for what it counts.
- The board's "40 still New" counted repeat postings; that was a defect against the folding rule and is fixed (14).
- "Shortlisted 0" is the AI Apply verdict, not the Shortlisted status. The name is kept (an earlier tested decision); its note now reads "open, AI fit says Apply".

**Open decision for Dox (P-09, not changed):** Applied is 18 on the board and 16 on Stats because Stats folds repeat postings and the board does not. An application is an action on a posting, so the recommendation is to count every posting applied to (18) in both places, which means changing `analytics.build`. Left as is until Dox agrees.

## Round 2 implementation updates

| Item | Change |
|---|---|
| D-03 | Retired by R2-05. Between 721 and 1180 px the Settings tabs stay on one row and scroll sideways; the active tab is scrolled into view. Phone widths keep the wrapped rows so every tab stays in view. |
| D-04 | Narrowed by R2-17. The screen paint now tints only the page content, so Run now and the top bar stay blue on every screen. A paint the person picks in Appearance still applies to the whole window. |
| D-12 | Kept after the R2-11 review. Figma's `Tag/New` is a dark 20 px pill; on almost every row it would add more weight than the current quiet label, and the label is what four browser tests read for the row status. Dropping it would save about 34 px of the Decide column, which R2-06 already recovered by folding Found and Region into Filters below 1100 px. |
| P-09 | Still open: Applied 18 (Board) against 16 (Stats). Recommendation: count every posting applied to, so 18 in both places, which needs a change in `analytics.build`. |
