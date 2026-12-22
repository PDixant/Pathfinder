# Job pipeline implementation — approved program

Approval: all three phases, per user decision on audit PR #110. Keep preference-based acquisition; pending investigation for missing metadata; title/skills/experience mostly soft with explicit vetoes; snooze rather than disable companies; keep older eligible jobs accessible; retain open descriptions within budget; opt-in bounded public endpoint discovery; preserve unrelated features and data.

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

## Final integration on `cline/cb7ff` (2026-12-21)

Includes main through #116. "Verified" means offline tests with synthetic data on Windows. No live job
site, real settings, real postings or paid service was used, and CI has not run on this branch.

| Audit ID | Status | What it does now | Evidence |
|---|---|---|---|
| D01 | Implemented and verified | Extra boards of one employer are kept as additional sources (`sources.py`, `discovery.merge_found_boards`) | test_units: test_merge |
| D02 | Implemented and verified | Unknown search results wait in `site_candidates`; nothing is requested until you add one (Companies, Find more) | test_pipeline_integration: possible sites; browser_gate: possible careers sites |
| D03 | Implemented and verified | `openlists.place_from_details` reads up to 3 details before dropping a board; failed or unclear reads retry after 6 h | test_pipeline_integration: unclear place |
| D04 | Implemented and verified | 24 h snooze after three complete reads, never a disable | test_units: shared board and snooze |
| D05 | Partly implemented | Failed reads back off from 10 minutes and "Check now" bypasses it. **Remaining:** the 60-day open-list name lookup and the daily NOT FOUND wait are unchanged | none for the remaining part |
| I01 | Implemented and verified | Opaque links are read and unrelated titles stay reviewable (`website.py`) | test_units: opaque website job |
| I02 | Partly implemented | Same-origin rules, rel=next paging, sitemap, opt-in same-site JSON feeds. **Remaining:** no JavaScript rendering | test_units; test_pipeline_integration: public feeds |
| I03 | Implemented and verified | Page cache refreshes after 24 h, failures after 6 h | test_units: failed detail is retried (the 24 h refresh has no test of its own) |
| I04 | Implemented and verified | Durable offset cursor; a resumed read never closes postings (`base.scan_recent`) | test_posting_freshness, test_units |
| I05 | Implemented but unverified | Country-scoped Workday reads are reported as "scoped" and never close postings. A bare "Remote" still names no country, so remote jobs outside the chosen countries can be missed | test_units: Workday countries (no test of the remote case) |
| I06 | Implemented but unverified | Continuation cursors and total checks for capped systems | fixtures for ADP and Dayforce; other systems not checked against live responses |
| I07 | Implemented but unverified | Completeness needs consistent totals and unique valid records | test_adp_completeness, test_posting_freshness; single-page provider contracts not checked live |
| I08 | Implemented and verified | Typed outcomes (`acquisition.py`), shown per source | test_units: partial board; test_pipeline_integration: API sources |
| I09 | Implemented and verified | Unclear places and dates get a detail read; a plainly unrelated title does not | test_posting_freshness; test_pipeline_integration: likely titles |
| N01 | Implemented and verified | Provider pay and workplace are kept and outrank text guesses. Mapped for Ashby, Lever, Workable, Gem, Breezy and schema.org | test_pipeline_integration: a guess never replaces. Per-adapter field names follow the code and are not checked live |
| N02 | Implemented but unverified | ADP and UKG keep every location | code review; test_phase5 reads UKG fixtures |
| N03 | Implemented and verified | A new board keeps its first-look exemption until its waiting matches are read, for at most 5 reads | test_pipeline_integration: board stays new |
| S01 | Implemented and verified | A key used by two employers is split; a posting that changes board keeps its history | test_pipeline_integration: moves and clashes |
| S02 | Partly implemented | Corrected titles, places, links and dates reach tracked jobs. **Remaining:** generic careers sites never prove a full read, so their missing jobs become unverified, not closed | test_posting_freshness |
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
- `postings.db` gains two columns and one index the first time it is opened. The change only adds to it; going back to an older version was not tested.
- Tests in `test_end_to_end.py` need the alphabetical file order: they fail if `test_recruiters.py` runs first.
  This predates the work here.
