# Architecture audit and phased refactor ledger

Reviewed main at e38d4d681f238c5ad252cc119ddfb04e37af4969 on Windows, 1 January 2027.
The API source checkpoint is 59a5091b2376ec85139ff52183ba77c1f4d3074c.
The independent [Jobs PR](https://github.com/PDixant/Pathfinder/pull/203) is measured
against the same base. Both are draft work. Neither includes a release or a version change.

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

## Next phases

1. **UI ownership.** Move SiteGrid and SITE_IDS together into the existing settings folder.
   Verify SearchBuilder, saved edits and navigation guards, then compare the cycle list.
   Separate CSS only after mapping dynamic selectors and checking theme, width and focus states.
2. **API ownership.** Characterize live path patches in api_reading, api_outreach and
   api_settings. Extract one neutral reader at a time. Compare route contracts, errors,
   authentication and SSE before removing an exception from the boundary test.
3. **Run and data isolation.** Follow contracts.py. Test two scans, cancellation, partial
   failures and queued edits before moving one mutable dependency into RunControl.
   Keep metadata, readings and run-state ownership changes in separate tested PRs.
4. **AI and packaging.** Start with pure response parsing under malformed and offline
   fixtures. Preserve consent, caps and subprocess limits. Require wheel, frozen and
   historical upgrade evidence before changing module layout or delivery policy.
5. **Review removals and performance.** Resolve the B inventory with the owner. Use the
   existing synthetic Jobs profile and repeat cold starts before any bundle policy change.
   No new workflow, dependency, schema, trust setting or runtime service is needed here.
