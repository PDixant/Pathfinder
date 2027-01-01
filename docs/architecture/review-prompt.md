# Pathfinder architecture review and implementation prompt

Use this for one review round. Begin with the requested outcome and the target branch.
Treat earlier reports as leads. The current checkout, tests and owner instructions determine scope.
Read docs/AGENTS.md, CONTRIBUTING.md, the branch strategy, CI routing, relevant decisions,
jobwatcher/contracts.py and the [code map](code-map.md). Follow the repository's approval
and shared-file rules. Record a conflict before choosing a different scope.

## Bound the work

1. Fetch and record both target and working SHAs, dirty paths, active PRs and overlap.
   Work on a new branch in a clean checkout with temporary data. Keep editions separate.
   Use only synthetic records, fake secrets and loopback fixtures. Avoid live providers,
   accounts, mail, telemetry, paid services and external analysis.
2. Pick a measurable problem. Name the consumers, public exports, mutable owners, failure
   paths and rollback. Identify an invariant that would expose an incorrect change.
   Add a characterization test and run it on the base. Record pre-existing failures.
3. Implement a small reversible change and run its checks before the next independent slice.
   Preserve bootstrap order, CLI compatibility, data paths, cancellation, consent and update
   safety. Keep each concern in its own commit. Prefer existing tooling. No new root files.
4. Classify removals separately. Equivalent replacement under tests is ordinary refactoring.
   Keep suspected orphans until the owner reviews history, consumers, optional installs,
   dynamic uses and rollback. Keep unknowns, fallbacks, migrations and security controls.
5. Update the ledger after each slice. On target movement, review the changed contracts,
   regenerate affected evidence and retest. Continue independent work when a slice blocks.

## Select evidence by changed surface

| Surface | Required evidence |
|---|---|
| All | Same-host before/after, exact commands and exit status, test and skip counts, diff review, Pyflakes, published updater after commit. Record coverage gaps. |
| API or data | Compare ordered routes and response semantics, authentication, headers, SSE, error paths, concurrency, rollback and ownership. Use temporary files and databases. |
| UI | Locked install, typecheck, Node tests, rebuild, browser gate, focus and keyboard checks. Compare deterministic screenshots and computed styles across widths and themes for CSS changes. |
| Bundle | Record initial and deferred raw/compressed bytes, navigation and startup where measurable. Exercise stale assets, CSP, offline use and packaged webviews before changing chunk policy. |
| Packaging | Inspect wheel and frozen contents, entry points and outside-checkout startup. Verify historical Git and ZIP upgrades and native installers on the supported OS matrix. |
| Architecture | Regenerate the graph for boundary changes. Review cycles, import ownership and unreachable candidates. Explain increases and limitations. |

Finish with draft PR links, base/head SHAs, measured outcomes, risk, rollback, pending approvals
and the next bounded step. Distinguish local evidence from CI and untested environments.
Keep the version unchanged. Leave merges, releases, deployment, trust changes, deletion of
branches and spending to explicitly authorized workflows.
