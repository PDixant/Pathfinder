# Architecture audit and phased refactor ledger

Reviewed main at e38d4d681f238c5ad252cc119ddfb04e37af4969 on Windows, 1 January 2027.
The API source checkpoint is 59a5091b2376ec85139ff52183ba77c1f4d3074c.
The independent [Jobs PR](https://github.com/PDixant/Pathfinder/pull/203) is measured
against the same base. Both were drafts when this was measured. All of #203 to #214 has since been
merged, without a release or a version change: see [Integration](#integration).

## Review of the original brief

The strongest parts are the emphasis on characterizing behavior, separating editions and
checking updates with old code. The snapshot combines several independent release surfaces
and treats a wide evidence list as one task. Repeating every check for every candidate makes
it hard to see which risk a test covers. The [revised prompt](review-prompt.md) starts
with a verified problem, scopes evidence by change and defines an exit condition.
The [map](code-map.md) and this ledger carry volatile counts separately.

## Measurements

| Same source scope on each checkout | Base | API branch |
|---|---:|---:|
| Python production physical lines | 25,907 | 25,848 |
| Python statement nodes | 18,023 | 17,963 |
| Python test tree lines including fixtures | 21,064 | 21,109 |
| UI TS / TSX / CSS lines | 4,372 / 20,674 / 3,146 | unchanged |
| Python module median / p95 lines | 182 / 1,097 | 175 / 1,106 |
| Python function median / p95 lines | 8 / 50 | 8 / 50 |
| Repeated Python token windows / all windows | 26 / 200,217 | 26 / 200,037 |
| Production wildcard imports including facades | 100 | 65 |
| Nontrivial static components / server component size | 6 / 8 | 6 / 5 |
| Direct importers of base.py | 49 | 46 |
| Route decorators / directly exposed route objects with a path | 121 / 119 | 121 / 119 |
| Windows pytest passed / skipped | 945 / 268 | 949 / 268 |

Count tracked root and package Python files, tests/**/*.py and ui/src separately. Exclude
generated assets, docs, install and build tooling from production totals. Count physical
lines with splitlines, statements with ast.stmt, function spans including nested definitions
and percentiles at sorted index floor(0.95 n). The larger p95 reflects named imports in
api_reading. Its register still spans 1,057 lines. The token scan counts repeated exact
80-token sliding windows within file boundaries across the production set, dropping comments,
line breaks, indentation and end markers. Overlapping windows count separately. This misses
short duplicated setup and says nothing about semantic equivalence.

In the last 100 commits touching package Python or UI source on the base, Matches appeared
15 times and api_reading, server and runner seven times each. Inspect with
`git log -100 --name-only --pretty=format: e38d4d6 -- "jobwatcher/*.py" ui/src`.
See the graph for complete component membership and the 36 paths outside selected roots.

## Slices and decisions

| ID | Outcome and evidence | Risk and rollback |
|---|---|---|
| A1 | Added baseline tests for missing configuration, locked SQLite, route order and appearance methods. Generated graph schema 1. | Static imports include conditional edges. Regenerate after moves. |
| B1 | Replaced 35 wildcard imports in seven api_ files. Named actual owners and removed unused context bindings. No files moved. | Undocumented consumers of incidental route globals could break. Public facade, legacy entry points and shared object identities remain. |
| B2 | UI, telemetry and system now receive their server dependencies through the existing per-app context. Runs already had no reverse import. One appearance fallback implementation serves both choices. | Existing server helper names remain. Route groups depend on factory wiring. Revert the API PR together if a consumer fails. No data rollback. |
| C1 | Jobs PR 53096a6690fa58e00be8c1f3e774f52f8cc0880f moves Matches.tsx filter defaults, predicates, score bands and hash/date parsing to jobs/match-filters.ts. Keeps exports and React state in place. | No CSS changes. Revert both Jobs commits and rebuild tracked assets. |
| D1 | Scratch prototype deferred Analytics using React.lazy and Suspense in Stats.tsx. Initial JS fell from 1,075,223 to 1,064,947 bytes but added 12,418 bytes on navigation. | Retained current build. No startup measurement justified extra offline, stale chunk and focus handling. |

Jobs builds used the same lock, Node 22.24.0 and Node zlib defaults. Initial JS raw / gzip /
Brotli was 1,075,223 / 329,486 / 269,849 bytes before and 1,075,223 / 329,484 / 269,666
after. CSS stayed 418,461 / 65,658 / 51,915. Font assets total 1,223,136 bytes on disk.
The app still has one JS bundle and its existing 900 kB warning. No runtime speedup claimed.

## Verification and limits

* Windows Python 3.12.10, synthetic homes and the repository network guard. Run
  `python -m pytest -q tests` on each checkout. Both final runs exited 0. Initial sandbox
  runs failed Git subprocesses and process waiting. The host injected incomplete Git settings
  into test children. Using GIT_CONFIG_COUNT=0 for local fixture tests, native Python and
  an isolated user site for dependencies fixed these without changing test code. A PYTHONPATH-only
  attempt failed because the isolation test replaces that variable. The last change scoped
  the import assertion to the seven named files. Rerun the focused tests after that edit.
* Compared ordered path, methods and declared status for directly exposed FastAPI routes
  in two fresh temporary homes. Equal. Included routers are separate, so retain server tests.
  Pyflakes checked outreach.py, app.py, tests and the seven route files. A wheel built with
  `python -m pip wheel --no-deps .` installed into a temporary target outside the checkout.
  Verified the legacy run_once identity, packaged JS and app factory there using installed
  dependencies and an existing empty home.
* Jobs checks passed with locked npm ci (scripts disabled), npm run typecheck, npm run build,
  `node --test tests/*.test.mjs` in ui (13) and
  `python -m pytest -q tests/test_published_updater.py tests/browser_gate.py` (91).
  Normalize source line endings to Git LF before comparing Vite HTML on Windows.
* Local evidence excludes native webviews, Python 3.10, other OS installers, frozen upgrades,
  actual historical install transitions, coverage percentage, cold start and scan timings.
  Check CI against the current head and target. A skipped job is no evidence for its platform.

## Deletion review

* A — Repeated unused route locals and duplicate fallback logic replaced in B1/B2.
* [ ] B — Review ui/src/screens/Dashboard.tsx (fee403c) and ui/src/components/BoardMap.tsx
  (23b93bc). Neither is reached from the selected shell roots. Verify old navigation,
  design references, alternate builds, history and cross-edition consumers before any
  retirement. No replacement or removal approved. Retain both and the other UI candidates.
* C — Keep amplitude_client.py (9bc5743) as a disabled compatibility shim, eval.py as a
  module command and retired.py (412a641) for maintenance.py:476. Keep optional dependencies,
  manifests, fonts, installers and all migrations. No file or dependency deletions proposed.

## Breadth-first follow-up

These results were measured on drafts, relative to the reference above. See the [runtime map](code-map.md#runtime-dependencies-across-203-to-214).
The tracked snapshot now represents main with #203 to #215 and #218 merged.
Never overwrite the reference with a synthetic integration revision.

### Ownership and ordering

Each number below is a separate review and rollback unit. Follow arrows from parent
to child. Revert dependents first. Rebuild the UI after reverting frontend work.
There are no schema, dependency, credential, release or installer changes to undo.

~~~mermaid
flowchart LR
  main --> A[203 Jobs] --> B[205 UI]
  main --> C[204 API]
  C --> D[209 readings]
  C --> E[210 files] --> F[213 counts]
  C --> G[graph and ledger]
  main --> H[206 AI]
  main --> I[207 storage]
  main --> J[208 scans]
  main --> K[211 profiler]
  main --> L[212 planning]
~~~

| Area and first change | Follow-up and remaining evidence |
|---|---|
| UI, #203 → #205 | Jobs and Pipeline share filters. Reuse settings/fields from SearchBuilder, extract keyboard handling, derive groups once and skip hidden board work. Focus and the five unmatched captures are explained under Integration. |
| CSS, #205 | Move Jobs-only layout from styles/jobs-layout.css to screens/jobs/layout.css in import order. Keep shared column rules, tokens and cross-screen selectors global. No duplicate CSS reduction claimed. Verify portals, zoom and native webview separately. |
| API and persistence, #204 → #210 → #213 | Move three edits to Files.edit_state. Live-path, overlapping edit and failed-save tests guard this boundary. Every in-process writer shares one lock, and a scan keeps marks made while it ran. Retain api_reading registration until route-specific errors and startup hooks can be compared. Keep cross-process ownership, migrations and queued edits unchanged. |
| Imports and config, #206 and #212 | Extract ai.py → ai_response.py and config.py → query_planner.py with compatibility imports. Keep package facades and import order. Verify frozen resources before any package split. No new subpackage. |
| Acquisition and runs, #208 | Share immutable membership per dispatch, then avoid unused matching work. Keep provider policies and SETTINGS/CANCEL. Broader changes require overlapping, cancelled and restarted runs with thread identity checks. |
| Storage and reading, #207 and #209 | Narrow reads and group daily counts, then stream IDF inputs and defer cold signal work. Check plans on representative distributions before index changes. Reconcile server.py with #210. |
| AI and tests, #206 and #211 | Defer JSON repair, reuse edit vocabulary, add focused offline fixtures and restore profiler event authentication. Preserve the existing gated test collection. Avoid splitting browser fixtures without collection parity. |
| Packaging and delivery | Keep fixed assets. Installed wheel loaded the new modules and served an app factory outside the checkout. Frozen install, native tray and full platform coverage require their own gates. |

Ranked path decisions by scope of avoided coupling are (1) SearchBuilder → existing
settings/fields, (2) config → query_planner, (3) ai → ai_response, (4) Matches →
jobs/useJobsKeyboard and (5) Jobs layout above. All five use existing source roots.
No acquisition package rename or resource relocation. Preserve _job_texts as an
additional owner-review candidate. No active caller found in the integrated reading
routes. External callers, older installers and platform-specific use remain possible.
Keep the deletion review above in force.

### Same-scope measurements

| Metric | Main | #204 | Combined through #213 |
|---|---:|---:|---:|
| Production Python modules | 71 | 71 | 73 |
| Physical / nonblank lines | 25907 / 22664 | 25848 / 22613 | 25968 / 22709 |
| Python statements | 18023 | 17963 | 18028 |
| Module p95 / max | 1097 / 1967 | 1106 / 1967 | 1087 / 1718 |
| Function p95 / max | 50 / 1062 | 50 / 1057 | 49 / 1048 |
| Repeated 80-token windows / total | 26 / 200217 | 26 / 200037 | 26 / 200048 |
| Wildcards / cyclic components / server component | 100 / 6 / 8 | 65 / 6 / 5 | 63 / 5 / 4 |
| Test tree Python lines | 21064 | 21109 | 21780 |
| TS / TSX / CSS | 4372 / 20674 / 3146 | same | 4591 / 20521 / 3147 |

The largest fan-in and fan-out remain utils.ts (55) and server.py (42).
Settings no longer cycles through SearchBuilder. Indirect desktop references remain.
The changes add guard code and test coverage. The long duplicate window count did
not fall. Actual savings include removing repeated grouping, reads and normalization.
Extraction alone is a move. Graph and documentation lines are outside these totals.

Tracked JS bytes (raw / gzip level 9 / Brotli quality 5) are 1075223 / 328877 /
300664 at #203 and 1075528 / 329100 / 300867 combined. CSS stays 418461 /
65178 / 59759. Fonts total 1223136 bytes. No demonstrated reason for changing
the fixed-name delivery contract or removing glyphs.

### Runtime evidence

Windows Python 3.12 and Node 22, local synthetic fixtures. Times are median ms
unless specified. Peaks are traced Python allocation bytes, not process RSS.
See individual PRs for focused commands and comparison scope. Ranges where recorded
are observed minima and maxima. Small samples do not support tail guarantees.

| PR and operation | Before → after | Evidence and limits |
|---|---:|---|
| #205 grouped headers, 10k jobs, 39 lookups | 842.54 → 9.95 | 9 alternating trials, same output. Three-word search 4.63 → 1.89. |
| #206 valid JSON, 20 KB | 2.116 → 0.026 | 25 trials, peak 194076 → 22523. 30 local edits 9.51 → 0.624. |
| #207 opens report, 300 opens, 10k jobs | 27.81 → 2.96 | 100 unique targets. Peak 9496570 → 39139. |
| #207 daily counts, 50k rows, 50 stamps | 118.69 → 4.15 | Existing postings_open_seen covering index. Check tests/storage_profile.py. |
| #207 unchanged rescan, 1k | 21.70 → 18.77 | 3015 → 1015 statements, 1012 → 12 selects. |
| #208 filter 10k, 2k matches | 329.01 → 226.64 | 8 alternating trials, ranges 327–338 → 225–228. |
| #208 dispatch 1k mock boards, 10k keys | 131.19 → 3.04 | Range 130–132 → 2.98–3.11, peak 1050104 → 525664. No network. |
| #209 warm Signals validation | 3.359 → 2.403 | 4 → 2 selects. IDF peak at 1k descriptions 4187007 → 39541. |
| #209 code stamp | 11.8 → 0.9 | Windows metadata reuse. Seven process samples across drafts show imports 1673 → 1585 and first factory 187.51 → 144.41. Load sensitive. |
| #212 planning 180 titles, 10 hosts | 68.39 → 26.07 | 9 trials. 150 randomized plans matched. No search traffic. |
| #213 summary, 1k jobs | 182.61 → 135.72 | 7 warm requests per build. At most two grouping passes instead of four. |

At fixed time and PYTHONHASHSEED=42, sorted Jobs, analytics and summary JSON
matched the #210 parent, #213, the two original drafts combined and the final
candidate at 1k jobs. Without a fixed seed, tied rank explanation words varied.
119 ordered direct route path, method and status entries matched main.

With the #211 profiler on both sides, the two original drafts combined versus
the final combination gave warm first-row medians of 660.8 → 543.2 at 1k and
4828.6 → 2129.4 at 10k (five reloads). Warm Jobs API medians were 199.2 → 171.6
and 1801 → 1501.5. The 10k cold request rose from 12801.6 to 13137.8.
Earlier overlapping tests on an intermediate build reversed the 10k warm result.
Repeat on an idle host before making a startup or end-to-end performance claim.
Both dataset sizes passed reconnect checks. No new long-lived cache was added.

The earlier combined browser gate passed 84 cases. A later focused run passed
27 with 57 deselected. Fifteen fixed-state Jobs comparisons agreed on visible
text and computed styles, ten on pixels. Integration explains the other five.
These runs predate the final counts change.

## Integration

Merged on 1 January 2027 in this order: #211, #212, #206, #207, #208, #204, #203, #209, #205, #210, #213, and #214
with this page. Each was tested together with everything that went in before it.

| Question | Answer |
|---|---|
| Focus lost on the sixth Tab | Tailor resume was replaced by another element when the AI status arrived, so focus fell to the page. Main did it too, and only a slow answer showed it. Score my fit and Find recruiter had the same problem. The AI buttons now wait for the status, and the details panel gives focus back when a redraw takes the focused control away. Two browser tests hold the answer back on purpose. |
| Five differing captures | Main against itself differs by up to 7 pixels, by at most 2 of 255. Of 15 Jobs captures, each one matched one of two captures of main exactly. Larger differences are tied explanation words, whose order changes with each start of main. |
| Writers of the run state | All of them shared one temporary file. Jobs seen together with dismissing a site left broken JSON 7 times in 1,200 tries on main, and a save at the end of a scan undid newer marks. Neither happened in 1,200 tries afterwards. |
| Selective recomputation | Jobs, summary, analytics, pipeline, Today, details and opened answers equal main's for 1,500 jobs: cold, warm, after another connection changed descriptions, titles and open jobs, and after edits. Fixed hash seed, own timestamps left out. |
| Packaged Windows update | One run failed because the app deleted its last update check while its window read it. Older than this work. A prepared update now goes on. |
| Reduced motion gate | One run counted a scroll step as animation. The answer about the resume came during the jump and made the page taller. Main does the same. The test now waits for that answer. |

Open at that point: the order of tied explanation words, solved by #215 below, and two processes that save the run state at the
same moment, where the last one wins. The timings above were not measured again.

## Round 3 follow-up to the integrated baseline

Both changes started from main at 758b65d58f90d17c8ecd43fa630f2f98feb41c28 and are merged, #218 first and then #215.
The component tests below include the focus and state fixes of the first integration. The authoring session measured
them on a local combination of both, Git tree fd55f117ab8711895e8d834707dfc3295d211811. What was checked again
on the merged source is under [Round 3 integration](#round-3-integration).

| Change | Scope and validation |
|---|---|
| [#215](https://github.com/PDixant/Pathfinder/pull/215) at 936cffbe186ec2c600f4d066b37e69ae3ac24bae | Originally based on e38d4d6. Its diff applies cleanly to the integrated ranking module. Skip unused text scans, delimit literal skill names, batch history queries, resolve ties only for displayed explanations. |
| [#218](https://github.com/PDixant/Pathfinder/pull/218) at b52363bf9f861fcdfd4537621aeab278502d8c31 | Based on the integrated revision. Postpone fractional-second cleanup until ISO parsing fails. Keep timezone, epoch and legacy semantics. Recheck installer and update gates because base.py changed. |

Either can be reverted independently. Neither changes the schema. A reader version
change can cause a one-time rebuild of persisted readings on the next visit.
The graph command in the [map](code-map.md) derives impact from the checkout under test.
A repeated data overlay matched byte for byte. The reference before these two had 63 wildcard
imports, now 59. Five nontrivial components remain. Python production lines
26021 → 26055 and test lines 21972 → 22094. The extra lines include explicit imports,
fallback handling and characterization tests. No new packages or frontend assets.

### Evidence from the sweeps

* In a 1k cold trace before the latest ranking changes, description reading accounted for
  635 of 816 ms, including 406 ms in ranking text analysis. Decompression took 6 ms.
  The same reader spent 4 ms on a warm request. The operations overlap, so do not add them.
* A deliberately delayed setup answer removed a focused button on both the original
  parent pair and the old UI draft. A separate instrumented pass observed one escape
  in twelve openings. The integrated browser tests control that transition explicitly.
  Fifteen repeated visual comparisons matched text, selected styles, bounds and
  accessibility snapshots. Pixel variation also occurred when the baseline was
  compared with itself. No tolerance or golden was changed.
* State tests reproduced stale same-metadata reads and a missed change from inferred
  to provider workplace data. Visit and search marks now survive a stale scan save.
  The lock protects threads. Different processes can still race on whole snapshots.
  Do not acquire a second scan lock inside the JSON section. Cross-process changes
  need tests with separate scheduler, CLI and desktop writers and crash recovery.
* The first integrated sweep passed 103 focused checks. Before the CI session finished
  integration, the wider candidate passed 1037 Python tests and all 85 browser tests.
  With the latest pair over integrated main, python -m pytest -q -rs --tb=short
  passed 1055 with 268 skips on Windows Python 3.12.10. The skips include Linux-only
  CI scripts, symlink privileges, unavailable timezone injection, cryptography,
  gitleaks and macOS tray coverage. Historical updater history was required.
* The refreshed UI passed 17 Node tests and type checking. A locked production build
  from exact Git bytes reproduced all 34 assets. A Windows checkout with CRLF input
  produced a different index.html line ending. The installed wheel loaded all three
  desktop entry points from outside the checkout, and 119 ordered direct path, method
  and status entries matched. This does not exercise a native window or installer.
* Fixed-clock Jobs responses at 1k matched across Python hash seeds 1, 42 and 123
  on the follow-up. Main produced two variants. The displayed text now breaks
  equal-strength ties by token while the numeric calculation keeps its previous order.

### Timestamp distribution

Six samples per variant on an in-memory SQLite fixture of 50000 rows. All results
equaled the old local-day counter. The plan scanned the existing postings_open_seen
covering index. Values are median milliseconds. The stream used ordered rows with
a one-entry timestamp cache. The original ungrouped query is shown for context.

| Distinct timestamps | Original | Integrated grouping | Grouping with #218 | Stream with #218 |
|---|---:|---:|---:|---:|
| 50 | 312.81 | 4.66 | 4.53 | 30.73 |
| 50000 | 303.20 | 333.05 | 274.50 | 250.77 |

Keep grouping. Streaming adds a per-row Python transfer on common scan batches.
No permanent cache or distribution-dependent query selector is needed.

### Round 3 integration

Merged on 1 January 2027: #218, #215, and this page with the snapshot made again from main.

| Question | Answer |
|---|---|
| Timestamps on both Python versions | 52,823 generated values give the same result and offset as before, on Python 3.10 and on 3.13. The two versions accept different formats, before and after. |
| Ranking | 12,000 generated descriptions, with other letter forms of I, S and K, give the same readings, scores and reasons on both versions. On 1,500 jobs with a fixed clock, main gave three results over five starts and the merged code gives one. Only tied words in an explanation differ from main. |
| Saved readings | A data folder whose readings main had written gives the same answers. They are read again once after the update. One skill named Python\|SQL that became two skills kept its old empty reading on main, even after a restart. Now it is read again. |
| Posting history | 3,000 records with empty and broken dates, over more than one batch of companies, are equal. |
| Narrower imports | Every global name that any function in the 68 modules can use exists, on both versions. |
| Installer and updates | The Windows installer, the packaged Windows update and real updates from v1.10.0 passed with #218, which changes base.py. |

The timings in this round are from the authoring session and were not measured again.

Still open: the order of tied explanation words, and two processes that save the run state at the same moment, where the last one
wins. The timings above were not measured again.

## Company discovery, a permanent workstream

Opened on 1 January 2027 on main at 758b65d. discovery, runner, openlists, companies, sources and tracked were the
same files on main, prod-beta (7f8a08e) and the candidate with #215, so each finding held on all three.

| Finding on main, each reproduced in separate processes | Change |
|---|---|
| A failed save of the list lost found companies for good. Their board was cached as known, so the search and the open list skipped them from then on. The run said that they were added | #225. They wait in the run state and go in with the next run. After a crash, a company isn't added again when you removed it |
| A run that was killed while it read the boards lost its companies and its count of paid searches | #225. Saved before the boards are read |
| A run that was killed between two searches lost what the paid ones had found | #225. Kept with the count, and added at the next start without asking again |
| A run wrote the list back as it was when it started, over what another program changed meanwhile | #225. Only the run's own changes are put in |
| A scan from a terminal and the open app undid each other's saves of the run state: 74 of 120 changes were left | #224. A lock file between processes, and nobody saves without owning it. A run that can't wait is kept in a file of its own, which the next owner puts in first, once |
| A run state that was cut off counted as empty and was saved over. One that wasn't text stopped every run | #224. Copied to job_watcher_state.damaged-*.json first. Nobody saves when that fails |
| Searches and Hunter credits were counted after the answer, in the run state. Two processes went over the month's limit together, a killed one had paid for nothing, and a damaged state started the month at 0 | #258. One transaction in .app_window/paid.db before each request. A count that is lost stops paid requests for that month |
| A run that was killed twice in a row lost what the first one had found | #258. Noted as waiting in the save that forgets it |
| Every search was taken out in the end, and then no run searched | #226. One second chance each run, 14 to 112 days apart |
| A limit too small for all searches always cut off the same ones | #226. Searches take turns |
| A refusal or a stopped run moved the open list past boards that were never read | #226. No place in the list any more |
| Boards that are gone were asked for on every run, once the list was read through | #226. Twice as long each time |
| New titles or places didn't reopen boards that didn't fit the old ones | #226 |
| Another board of a company wasn't credited to its search | #226 |

### Measurements

`python tests/discovery_profile.py` with `--code` for the other checkout. 60 daily runs, a fresh process each, 400
boards in the open list (10% gone, 4% fit), 30 companies that start to hire on fixed days and show in a search for
two days, the list locked on 4 days, one killed run. Counts are exact and the same on every repeat.

| | main 758b65d | With #225 and #226 |
|---|---:|---:|
| Companies that fit, in the list at the end | 39 of 49 | 49 of 49 |
| From the search / from the open list | 26 / 13 | 30 / 19 |
| Duplicates / companies that don't fit | 0 / 0 | 0 / 0 |
| Web searches sent | 177 | 177 |
| Open list requests | 2,663 | 721 |
| of these, boards asked before | 2,244 | 302 |
| Requests for each company | 72.8 | 18.3 |

This world is made up to contain the faults. Real growth depends on who is hiring, and can be zero.

### Decisions and limits

* No artificial growth: what makes a company fit is unchanged, and so are request limits and settings.
* Relations are worked out from what is saved. An index or a stored graph needs a measured reason first.
* Companies lost before the fix look the same as ones that you removed, so nothing brings them back by itself.
* A process killed while it looks up boards for your companies has counted that whole batch, and looks the companies
  up again. What the last search found is only kept once the next one starts, or the list is saved.
* A damaged run state starts again from nothing, so the month's search count does too. Its copy has the old one.
* The waiting times (14 days for a search, 6 hours for a board) are choices, not measurements. Watch "requests for
  each company" and "already yours" in Analytics for a few weeks before changing them.

### Next sweep

Order searches by what they found instead of by turn only. Read boards of companies with no match less often than
once a run. Both need the numbers that runs save from now on (summary.discovery).
