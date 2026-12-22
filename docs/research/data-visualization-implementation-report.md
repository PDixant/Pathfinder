# Visualization implementation report — draft

Implemented on isolated branch from 998c8c7c4adca859aeb893fe89d1b86715fc9ae9:
- Shared native responsive time-series renderer, scale/tick/validation helpers, selectable exact values and toggleable data tables.
- Migrated Analytics daily/run/usage column charts, extracted ranked bars, removed inflated minimum bar width, replaced misleading conversion funnel with independent counters and clarified date-range scope.
- Migrated dated Applications weekly view, guarded empty series; migrated discovery chart and preserved no-search vs zero-result details.
- Company status denominator clarified; keyboard-accessible company picker added alongside visual map.
- Added browser regression for 90 daily points, keyboard selection, table and resize. Existing backend/API, release and dependencies unchanged.

Blocked: local git clone failed "Could not resolve host: github.com"; runtime lacks installed dependencies. No npm install, Recharts spike, typecheck/build, Python tests, browser test execution, screenshots, contrast matrix, performance measurement or packaged smoke test performed in this session. CI must validate this draft. The report deliberately does not claim visual or WCAG validation. PR #125 touches browser tests and package/theme files; reconcile after it merges; no force pushes.

Next acceptance gates: review CI, run full theme/light/dark/density and range matrix, inspect screenshots at 320–1920px incl. zoom, validate all keyboard/touch paths and no external runtime requests, measure route and resize performance, then test stable Recharts and lockfile on a disposable branch. Keep draft until passed. No database migrations; revert commits to roll back.

Follow-up: added explicit weekly-sum toggle for long daily ranges with unchanged exact daily data, local calendar date formatting, current-day labels, open-event units, and additional chart UI refinements. Existing `.github/workflows/tests.yml` frontend gate compares rebuilt output to checked-in `jobwatcher/ui_dist`; browser tests execute the shipped output. Because the generated bundle could not be rebuilt, those gates are expected to fail until the bundle is regenerated from the lockfile. Do not relax the gates or merge this draft before that step.
