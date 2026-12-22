# Visualization audit — source-grounded first implementation

Base: 998c8c7c4adca859aeb893fe89d1b86715fc9ae9. Open PRs at inspection: #111, #124, #125; #125 overlaps package manifest, theme and browser tests. No edits to those branches. Repository source inspected: Analytics.tsx, Pipeline.tsx, FindingCompanies.tsx, BoardMap.tsx, ScanHealth.tsx, analytics.py, analytics.css, token contract, package.json and existing browser tests.

- Analytics: 20 conditional chart instances: daily matches with good subset, score/place/level/source/company ranking, tracker activity, opened events, first-seen postings, board outcomes, four ordinal run metrics, six usage charts. Mixed-population funnel is not cohort conversion. Daily chart baseline previously 96px and endpoint-only labels. Good count is subset of total; top company ranks on good, not all.
- Applications: dated weekly applications, excludes undated imports, partial current week.
- Companies discovery: no search differs from completed search with zero added. Existing hidden table lacked run context.
- Company map: all companies denominator, native status strip with actionable legend; individual company squares need accessible alternative. Keep live progress native.
- Scan ledger: unknown counts and overlapping stages are not a funnel; leave as descriptive text. KPI tiles, progress indicators and decorative SVGs are not plotting candidates.
- Existing theme contract: roles and page-local paint are inherited; avoid changing global theme files.

Static review only: no baseline screenshot, measured contrast, exhaustive route inventory or human usability testing. See implementation report and ADR for pending validation.
