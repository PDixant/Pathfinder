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
