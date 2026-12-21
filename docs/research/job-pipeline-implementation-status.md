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

| Audit ID | Original boundary | Status at integration |
|---|---|---|
| D01 | discovery.py:175–192 merge_found_boards; runner.py:190–209 same_board; found.py:56–58 | Pending integrated verification |
| D02 | discovery.py:317–333 run_search | Pending integrated verification |
| D03 | openlists.py:69–74, :93–145 explore | Pending integrated verification |
| D04 | runner.py:397–411 settle; :743–766 enabled rows | Pending integrated verification |
| D05 | discovery.py:664–776; runner.py:237–266 | Pending integrated verification |
| I01 | website.py:511–515 fetch_website | Pending integrated verification |
| I02 | website.py:294–369, :473–505 | Pending integrated verification |
| I03 | website.py:516–573 | Pending integrated verification |
| I04 | base.py:474–522 scan_recent; boards.py:354–427, :166–225 | Pending integrated verification |
| I05 | countries.py:77–91; boards.py:298–315, :390–426 | Pending integrated verification |
| I06 | systems.py:192–213, :292–344, :360–399, :463–498, :529–568, :656–708 | Pending integrated verification |
| I07 | systems.py:403–459, :502–525, :572–652; boards.py:65–89, :229–256; store.py:99–103 | Pending integrated verification |
| I08 | base.py:396–445; website.py:19–90; systems.py:138–175; runner.py:342–391 | Pending integrated verification |
| I09 | runner.py:80–139 | Pending integrated verification |
| N01 | runner.py:142–146; boards.py:65–110; website.py:232–263; signals.py:50–87, :103–116 | Pending integrated verification |
| N02 | systems.py:323–335 ADP, :484–493 UKG | Pending integrated verification |
| N03 | filters.py:239–247; runner.py:793, :821–823; store.py:88 | Pending integrated verification |
| S01 | systems.py:418, :491, :522, :649, :700; store.py:58–98 | Pending integrated verification |
| S02 | website.py:590; store.py:99–103; runner.py:824–829 | Pending integrated verification |
| S03 | store.py:75–90, :169–183; runner.py:92–108 | Pending integrated verification |
| M01 | filters.py:79–174 | Pending integrated verification |
| M02 | base.py:242–259; filters.py:153–177, :196–215; skills.py:19–94 | Pending integrated verification |
| M03 | signals.py:18–32, :95–116; filters.py:218–228 | Pending integrated verification |
| M04 | filters.py:386–469; api_reading.py:356–382 | Pending integrated verification |
| M05 | runner.py:171–184, :695–706; filters.py:245–247 | Pending integrated verification |
| M06 | filters.py:366–375, :483–497; runner.py:810–823 | Pending integrated verification |
| U01 | ranking.py:297–335 same_job_groups; :219–237 | Pending integrated verification |
| U02 | api_reading.py:63–71, :298–354; Matches.tsx:219–287; Postings.tsx:12–29 | Pending integrated verification |
| U03 | found.py:132–167 _verdict; api_reading.py:698–721 | Pending integrated verification |
| U04 | store.py:108–116; filters.py:366–376; api_reading.py:298–354; ranking.py:312–324 | Pending integrated verification |
| O01 | runner.py:371–391, :895–903; api_reading.py:746–770; eval.py:57–188 | Pending integrated verification |


## Sixth slice — location alternatives, review safety and close-match consistency
- Integrated foundation head 8c9ca8b passed the executed GitHub checks (Windows and Ubuntu Python matrices, dependencies, secrets, changes). Frontend/browser/source install were skipped on that run.
- Resolve ambiguous CA within each location alternative, not from a different city in the list. Unenriched outside-region records can be pending in the broader review inventory; explicit excluded locations remain vetoes, and the ordinary precise matching queue is unchanged by the pending rule.
- Close matches now respects the existing work-authorization/on-site vetoes and experience preference mode. Disabled companies are removed before ranking and the result cap. Add an additive SQLite index matching the review inventory's sort order to reduce sorting at large inventory sizes.
- Added regression fixtures. Await CI at this commit. Full structured location/remote eligibility, unified evaluator, persistent pagination, and review UI are not complete. PR #113's UX work is separate and not modified.
