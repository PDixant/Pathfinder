# ADR: staged visualization engine decision

Status: provisional native implementation, 2026-12-22.

Base: 998c8c7c4adca859aeb893fe89d1b86715fc9ae9. Recharts is the preferred future candidate (React/SVG/composable); ECharts is the alternative. This session could read/write GitHub through its connector but git clone failed with DNS resolution, so npm install, lockfile generation, registry verification, running-app spike, browser baseline, bundle measurements and packaged testing were unavailable. PR #125 also touches the package manifest/lockfile and theme files. Do not hand-author a lockfile or install an unverified plotting engine.

Decision: implement safe independent improvements with a thin, dependency-free native React/CSS chart surface and shared data helpers. Retain native ranked bars and domain-specific company status strip. The TimeSeriesChart interface is the seam for a later tested Recharts renderer. No external calls or new dependencies. Engine selection is not final; reopen the spike after the overlapping work settles, run npm ci/build and compare actual chart rendering, accessibility and gzip delta before adopting a library.

Rollback: revert this branch's commits; no backend/database change.
