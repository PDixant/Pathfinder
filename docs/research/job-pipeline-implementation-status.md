# Job pipeline implementation — approved program

Approval: all three phases, per user decision on audit PR #110. Keep preference-based acquisition; pending investigation for missing metadata; title/skills/experience mostly soft with explicit vetoes; snooze rather than disable companies; keep older eligible jobs accessible; retain open descriptions within budget; opt-in bounded public endpoint discovery; preserve unrelated features and data.

**Current state (2026-12-21, PR #118 head):** 30 of the 31 audit items are implemented and verified offline. I02 is
partly implemented, and its remaining work is tracked in issue #120. No item is verified against live job sites.
CI on the PR head passed on Ubuntu and Windows (Python 3.10 and 3.12), including the frontend build and the browser
gate. The only red check is the dependency audit (CVE-2026-137940 in Pillow), which this PR does not cause and which
#119 addresses. The slice sections below are kept as history; where they say "CI pending", "not yet" or "first
slice", the final matrix and "Closure round" sections supersede them.

## First implementation slice (draft)
- Phase 1: Dayforce requires a consistent reported total and unique valid records before claiming completeness; partial failures are flagged. ADP/UKG keep all locations. Discovered employers are snoozed for 24h after three complete unscoped geographically irrelevant scans; unknown/partial reads don't count, manual checks and changed region policies bypass the snooze. Existing manually disabled rows are left unchanged.
- Phase 2: do not merge opaque postings based solely on title or boilerplate; require matching URL and preserve meaningful query parameters. Cross-provider clusters must pass pairwise checks. Stack gate and resume matching share skill spelling patterns; add uppercase TS alias and configured aliases.
- Phase 3: additive snoozed_until company field, snooze reason and run counts. No UI source or generated asset changes yet.
- Tests added/updated to cover these changes. CI must pass before ready for review; full runtime/live validation not yet performed.

## Remaining approved implementation
- Phase 1: preference-prioritized discovery with unknown metadata queue, typed fetch outcomes across adapters, cursor/backfill and verified completeness, multiple source provenance and identity migration, static cache refresh and opt-in bounded public endpoint discovery, actual source repairs based on redacted local health.
- Phase 2: structured location/remote/authorization/compensation/dates, explicit hard veto vs soft evidence policy, pending/review/older candidate queues and unified evaluator, retention budget and metadata refresh, remaining scoped identity/availability and tracked projection fixes, labeled recall/precision benchmark.
- Phase 3: full reconciled scan ledger, failure/partial/pending state UI, hidden counts and clear filters, paginated review, access to older eligible roles, tests and rebuilt assets, integration and cross-platform verification.

The first slice does not claim the entire three-phase program is implemented. No release, merge, dependency changes, local personal-data access or live crawl. Existing audit PR stays separate.

## Second slice — recover opaque career links
- Keep named-title preferences, read opaque candidate links with generic labels, use sitemap dates for priority, refresh cache after 24h and retry failures after 6h. Cancelled reads restore previous cache entries; existing safety and per-site caps preserved. Added fixture regression. First commit CI passed; this slice requires CI.

## Third slice — retain open posting descriptions
- Scan runner retains untracked open descriptions within a default 64 MiB compressed budget. Tracked descriptions are exempt, closed rows keep configured age retention, and keep_days=0 preserves unlimited retention. Low-level callers retain legacy age policy unless opting in. Added regression test; CI pending. Budget is not yet configurable; automatic re-enrichment of every evicted older posting remains outstanding.

## Fourth slice — review inventory API
- Added /api/review-inventory: bounded pages (up to 200 rows) of all saved open postings with tracked, eligible, review, pending and excluded outcomes, reasons from the shared evaluator, page counts and continuation. Old postings and multiple soft misses are visible in this API, with explicit vetoes retained. Legacy To review and Close matches remain unchanged pending UI integration. Live offset pagination is not a fixed scan snapshot. Added fixture tests; CI pending.

Still outstanding: source registry, general durable provider pagination, typed fetch outcomes, structured geography/authorization, full candidate queue UI, configurable storage budget, opt-in endpoint discovery and actual source repair, runtime recall baseline, full stage ledger. No release or claim of complete rollout.

## Fifth slice — coverage diagnostics and closure protection
- A result marked partial can no longer close missing postings even if its complete flag is inconsistent. Added explicit per-company coverage and last complete unscoped read fields, counts of adapter-produced records received, and run coverage totals (complete, verified empty, scoped, partial). Existing result labels are preserved for frontend compatibility; these counts are not a full raw-page or end-to-end ledger. Added regression fixture; CI pending.

## Integrated baseline (PR #111)

Merged main 9e93ebd into foundations 9be7c39 as 82461dc. #112 release history is included.
The first isolated Windows run passed 550 tests. Its failures concerned Git subprocesses,
symlink privileges, child process cleanup and the Playwright sandbox path. Native rerun pending.
Read-only aggregate checks found a large inventory (over 250k open) and many websites with
no readable listings. These are local diagnostic signals, not precision labels or proof of outages.
No private company rows, credentials or individual job records are reproduced here.

Superseded by the final matrix below.

## Final integration on `cline/cb7ff` (2026-12-21), closure on `feature/job-pipeline-completion` (PR #118)

Includes main through #117. "Verified" means offline tests with synthetic data: first on Windows (on `cline/cb7ff`),
then in the closure round on Linux and in CI on Ubuntu and Windows. No live job site, real settings, real postings or
paid service was used.

| Audit ID | Status | What it does now | Evidence |
|---|---|---|---|
| D01 | Implemented and verified | Extra boards of one employer are kept as additional sources (`sources.py`, `discovery.merge_found_boards`) | test_units: test_merge |
| D02 | Implemented and verified | Unknown search results wait in `site_candidates`; nothing is requested until you add one (Companies, Find more) | test_pipeline_integration: possible sites; browser_gate: possible careers sites |
| D03 | Implemented and verified | `openlists.place_from_details` reads up to 3 details before dropping a board; failed or unclear reads retry after 6 h | test_pipeline_integration: unclear place |
| D04 | Implemented and verified | 24 h snooze after three complete reads, never a disable | test_units: shared board and snooze |
| D05 | Implemented and verified offline | Failed reads back off from 10 minutes; a page or board that failed to answer (timeout, 5xx, 429) now follows that backoff instead of the daily or 14-day NOT FOUND wait, while 404/410/403 still wait a day. Open-list lookups record the 60-day wait only when settled: an unanswered candidate retries in 6 h, a rate limit or stop records nothing, a newer list re-opens settled names (`runner.TRANSIENT_OUTCOMES`, `discovery.boards_from_open_list`). Search result depth per lookup is unchanged on purpose (paid search budget) | test_units: test_d05_a_site_that_did_not_answer_is_retried_within_hours_not_daily, test_d05_open_list_lookup_retries_unanswered_boards_and_rechecks_a_new_list, test_companies_that_give_nothing_are_tried_once_a_day |
| I01 | Implemented and verified | Opaque links are read and unrelated titles stay reviewable (`website.py`) | test_units: opaque website job |
| I02 | Partly implemented, verified offline | Same-origin rules, rel=next paging, sitemap, opt-in same-site JSON feeds, and now job links from the page's own inline JSON data (Next.js and similar; never executed, 2 MB and 500 links a page, same job-link checks) (`website.data_links`). With your OK for the company, the list its scripts load is found from the script text and read without running them (`endpoints.discover`, #120). **Remaining:** lists on another host, behind POST or GraphQL, or with no link for each job; there is no browser rendering, and those keep the "loads jobs with JavaScript" note | test_units: test_i02_a_script_built_careers_page_is_read_from_its_own_inline_data, test_i02_inline_data_is_bounded_and_never_from_external_scripts, opaque website job; test_pipeline_integration: public feeds; test_endpoints (49 tests) |
| I03 | Implemented and verified | Page cache refreshes after 24 h, failures after 6 h | test_units: failed detail is retried (the 24 h refresh has no test of its own) |
| I04 | Implemented and verified | Durable offset cursor; a resumed read never closes postings (`base.scan_recent`) | test_posting_freshness, test_units |
| I05 | Implemented and verified offline | Workday is narrowed to your countries only when every job your settings keep is there: a bare "Remote"/"=Remote" place, a remote preference with no country, or an unknown place reads the site in full; onsite_cities and remote_regions widen the countries (`countries.scoping_countries`). Narrowed reads stay "scoped" and never close | test_units: test_i05_country_narrowing_only_when_every_kept_job_is_inside_it, test_i05_a_remote_job_filed_under_another_country_is_still_read, the Workday country tests. Live Workday facet behaviour not checked |
| I06 | Implemented and verified offline (live provider contracts unverified) | Continuation cursors and total checks for capped systems; a capped read keeps a cursor, the next read resumes, a resumed read never closes. Amazon (keyword search) and SuccessFactors (search pages) are never reported complete by design | test_adapter_contracts: test_a_capped_read_keeps_a_continuation_and_the_next_read_resumes_without_closing [adp, ukg, phenom, oracle, eightfold, dayforce]; test_adp_completeness |
| I07 | Implemented and verified offline (live provider contracts unverified) | Completeness needs the provider's own consistent total and unique valid records; a changed total, failed page, repeated record or record without an id is never complete; full-list endpoints check totals and next-page markers | test_adapter_contracts: test_reads_that_cannot_prove_the_whole_list_are_not_complete (24 cases), test_full_read_matching_the_reported_total_is_complete_and_keeps_every_city, test_single_response_boards_prove_their_list_before_closing, test_only_a_complete_read_closes_missing_postings |
| I08 | Implemented and verified | Typed outcomes (`acquisition.py`), shown per source | test_units: partial board; test_pipeline_integration: API sources |
| I09 | Implemented and verified | Unclear places and dates get a detail read; a plainly unrelated title does not | test_posting_freshness; test_pipeline_integration: likely titles |
| N01 | Implemented and verified | Provider pay and workplace are kept and outrank text guesses. Mapped for Ashby, Lever, Workable, Gem, Breezy and schema.org | test_pipeline_integration: a guess never replaces. Per-adapter field names follow the code and are not checked live |
| N02 | Implemented and verified offline | ADP, UKG, Phenom, Oracle, Eightfold and Dayforce keep every location | test_adapter_contracts: test_full_read_matching_the_reported_total_is_complete_and_keeps_every_city (three cities, six adapters) |
| N03 | Implemented and verified | A new board keeps its first-look exemption until its waiting matches are read, for at most 5 reads | test_pipeline_integration: board stays new |
| S01 | Implemented and verified | A key used by two employers is split; a posting that changes board keeps its history | test_pipeline_integration: moves and clashes |
| S02 | Implemented and verified offline (real sites' closure pages unverified) | A careers-site posting that leaves its list stays open and "unverified". A bounded recheck (5 a company, unseen 2 days, not re-asked within 3, at most 200 candidates a run, only after a read that was not complete) asks its own page: 404/410 or expired JobPosting closes it, a current JobPosting reopens it, anything else leaves it unverified. /api/jobs says "unknown" and the Jobs row and details say "Not confirmed" (`website.posting_page_state`, `store.unverified_postings`, `store.resolve_unverified`, `runner.recheck_missing`) | test_availability_s02 (12 tests); browser_gate: test_a_posting_that_left_its_list_says_not_confirmed; test_posting_freshness |
| S03 | Implemented and verified | Open descriptions kept within `open_text_budget_mib` (64; 0 = no cap) | test_retention, test_pipeline_integration: settings template |
| M01 | Implemented and verified | Structured places, `onsite_cities`, `remote_regions` | test_policy_inventory, test_matching |
| M02 | Implemented and verified | One alias-aware skill matcher | test_matching: stack gate aliases |
| M03 | Implemented and verified | Negated clearance wording and per-mode workplace | test_policy_inventory, test_hot_path_bounds |
| M04 | Implemented and verified | Close matches is the full saved inventory, in groups, with reasons, paging and undo | test_pipeline_integration; browser_gate: groups keep undo |
| M05 | Implemented and verified | Older eligible jobs are labelled Older and stay reachable | test_policy_inventory |
| M06 | Implemented and verified | Saved outcomes go stale when a relevant setting or the posting changes; acted-on jobs are kept | test_pipeline_integration: saved outcomes |
| U01 | Implemented and verified | Repeats need matching identity or link; applied and saved copies lead, skipped never does | test_posting_freshness: distinct requisitions |
| U02 | Implemented and verified | Shared filters with counts of what each one hides | browser_gate: active filters, shared filters |
| U03 | Implemented and verified | Unread or partial coverage is reported as unknown, not as taken down | test_units: found on Google says why |
| U04 | Implemented and verified | Review outcomes are stored and indexed (figures below) | synthetic measurement |
| O01 | Implemented and verified | Scan ledger: planned, read, stored, evicted, evaluated | test_pipeline_integration: ledger API, stopped scan |

### Measurements (synthetic, one Windows computer)
- Policy benchmark: 288 of 288 relevant samples reachable and 20 of the top 20 relevant, out of 480. The samples were
  written to exercise the rules, so this is not an estimate of real recall or precision.
- Review inventory with 291,000 open postings already sorted: about 0.2 s a page.
- Sorting speed is about 2,500 postings a second. After a settings change or this update, a large inventory is sorted
  in the background (up to 60 s in a scan, 1.5 s per request). Until then the screen says how many are left.

### Behaviour to know about
- `postings.db` gains two tables (`inventory_revision`, `posting_alias`), six postings columns (`facts`, `evicted_at`,
  `availability` default `unverified`, `relevance`, `decision`, `decision_key`; plus `detail_checked` on files older
  than that) and one index (`postings_review`) the first time a PostingStore opens it. Existing rows read as
  "unverified" until a scan sees them again. See "Database upgrade safety" below.
- Tests in `test_end_to_end.py` need the alphabetical file order: they fail if `test_recruiters.py` runs first.
  This predates the work here.

## Closure round (2026-12-21, cloud workspace, Linux)

Matrix now: 30 of 31 implemented and verified offline; I02 partly implemented; no item claimed verified live. I06, I07
and S02 rely on provider and careers-site behaviour that only a live, opt-in check could confirm.

### Database upgrade safety (synthetic databases only)
- `tests/test_migration_safety.py` (6 tests): main-schema and pre-`detail_checked` files with every table the app keeps
  in postings.db; every old row and value survives; a second open changes nothing; an interrupted upgrade (some
  columns added) finishes on the next open; a scan after the upgrade keeps tracked notes and dates, descriptions and
  the other employer's rows and invents no alias; 20,000 rows upgrade in one bounded pass; the app's read routes
  answer on an old file before any scan has upgraded it. `PRAGMA integrity_check` and `foreign_key_check` pass.
- 291,000-row synthetic file (73.8 MiB, WAL): first open 0.19 s (index built, file 87.7 MiB), second open under
  0.01 s, integrity ok. One Linux container; not a Windows measurement.
- Going back: main's PostingStore (8718055) opened the upgraded file, listed its 261,900 open postings and saved a
  new posting; the new version then read 261,901. Only these paths were checked, so downgrading is not promised:
  restore the backup instead.
- Each ALTER is its own atomic statement; there is no multi-step transaction to roll back. A failed upgrade leaves
  the old columns and rows untouched.

### Backup and restore (do this before the first run of the new version)
postings.db lives in the Pathfinder folder (`JOBWATCHER_HOME`, or the app folder) next to `postings.db-wal` and
`postings.db-shm`; it runs in WAL mode, so recent writes can still be in the -wal file.
1. Quit Pathfinder fully: the window, the tray icon, and any scheduled run. Nothing may be writing.
2. Back up with SQLite's backup API, which copies a consistent snapshot including the WAL:
   `python -c "import sqlite3; s=sqlite3.connect('postings.db'); d=sqlite3.connect('postings-backup.db'); s.backup(d); d.close(); s.close()"`
   (or copy `postings.db`, `postings.db-wal` and `postings.db-shm` together while nothing is running).
3. Check it: `python -c "import sqlite3; print(sqlite3.connect('postings-backup.db').execute('PRAGMA integrity_check').fetchone()[0])"` prints `ok`.
4. To restore: quit Pathfinder fully again, delete `postings.db-wal` and `postings.db-shm`, and copy the backup over
   `postings.db`.
None of this was run on a real postings.db.

### Test reliability
- `test_keyboard_focus_stays_in_the_open_note`: its server announced the port after bind() and before listen(); a
  browser connecting first got ERR_CONNECTION_REFUSED (reproduced with a delayed listen). Fixed: listen first.
- `test_pointer_targets_meet_the_24px_minimum_or_its_spacing_exception`: fixed sleeps replaced by a settled-screen
  wait. The earlier failure was not reproduced here (6 normal and 5 contended runs each); the cause is unproven.

### Gates on the final head
- Local (Linux, Python 3.13 and 3.10): typecheck; two byte-identical production builds (20 files) matching the
  committed ui_dist; pytest 668 passed, 1 skipped (needs PowerShell); browser gate 60 passed; pyflakes (CI scope) and
  `git diff --check` clean. The outgoing history was scanned for keys, tokens, private paths, personal data and
  recovery artifacts: none found. There are no dependency changes.
- CI on eced196: passed `changes`, `test` on ubuntu-latest and windows-latest × Python 3.10 and 3.12, `frontend`,
  `browser` and `secrets`. `source-install` was skipped, because this PR does not change the workflow or packaging.
  The macOS test jobs only run when workflow files change, so they did not run here.
- The only failure is `dependencies`. `pip-audit` reports CVE-2026-137940 (GHSA-rr9w-vmjp-9cg9) in Pillow 13.0.0,
  the newest release on PyPI; the fixed 13.1.0 named by the advisory is not published. Pillow comes only from the
  tray library (pystray), and Pathfinder never reaches the affected `ImageMath` code. The fix is separate: PR #119
  replaces pystray with a native tray (Windows NotifyIcon, macOS menu bar) and removes Pillow, with no audit exception.

### Migration changes, in one place
The first time a PostingStore opens `postings.db`, it adds:
- 2 tables: `inventory_revision` and `posting_alias`;
- 6 postings columns: `facts`, `evicted_at`, `availability` (default `unverified`), `relevance`, `decision`,
  `decision_key`, plus `detail_checked` on files older than that;
- 1 index: `postings_review`.
No existing table, column or row is removed or rewritten.

### Live and real-data validation (prepared, not run)
- `install/validation/live_validation.py` is a read-only check of I05 (Workday narrowed vs full), I06/I07 (pages, reported totals,
  unique records, complete flag) and S02 (a listed posting's page and an address that cannot exist) against a small
  seeded sample from the shipped companies.csv. It:
  - uses a throwaway Pathfinder folder, so it never touches your settings, company list or database;
  - stops at `--max-requests` (default 60) and spaces requests to one site by `--interval` seconds (default 2);
  - uses no paid APIs;
  - writes counts and outcomes only to Downloads.
  It was smoke-tested in a workspace that blocks outside sites, which showed the budget stop and the per-site
  errors, so no live results exist yet.
- `install/validation/Test-PathfinderUpgrade.ps1` (Windows) works on a copy of your real `postings.db`. It:
  - refuses to run while Pathfinder runs;
  - checks the originals' SHA-256 before and after;
  - backs the copy up with SQLite's backup API and runs `integrity_check`;
  - upgrades only a separate test copy, with an empty Pathfinder folder;
  - compares row counts, schema, `integrity_check` and `foreign_key_check`, and checks that a second open changes
    nothing;
  - writes a redacted report to Downloads.
  It passed on a synthetic file with PowerShell 7.4 on Linux. It has not run on Windows PowerShell 5.1 or on a real
  database.
