# Handoff to the pipeline work (Cline, PR #111 and after)

What the UI on `claude/phase2-ux-followup` now expects, and where pipeline work and UI work touch. Nothing here asks for a pipeline change; it says where the UI will plug in once your contracts exist.

## Shared files: rebase rather than overwrite

| File | Why it is shared | Rule |
|---|---|---|
| `jobwatcher/ui_dist/**` | Generated bundle | Never resolve a conflict by keeping either side. Rebuild from `ui/src` (`cd ui && npm ci && npm run build`) after the merge and commit the result. |
| `tests/browser_gate.py` | Both branches add tests | Append; keep the helper functions at the top (`_nav`, `_tab`, `_apps_tab`, `_open`, `_response`). |
| `ui/src/screens/jobs/Matches.tsx`, `JobDetails.tsx` | Jobs list and details panel | Keep the `controls`/`id="job-details"` pair and `shortcutBlocked` guard. |
| `ui/src/screens/Settings.tsx`, `settings/*.tsx`, `settings/catalog.ts` | Settings categories and fields | New categories go in `TABS`; new sections need a rail item in `railItems()` so deep links validate. |
| `jobwatcher/ai.py` | User-facing AI error wording only ("Tailor resume") | Keep internal names and `/api/jobs/tailor`. |

## Components and behaviour to reuse

- **Dialogs:** `components/Modal.tsx` (Base UI). Do not hand-build `.scrim`/`.modal` markup. `role="alertdialog"` plus `dismissible={false}` for a question that must be answered.
- **Side panels:** `QuickView` in `components/bits.tsx`. At sheet widths (under about 1180 px on Jobs) it becomes a modal dialog: focus trapped, page inert, Escape returns focus to the row. Pass `id` if a row should name it.
- **Focus helpers:** `components/focus.ts` (`inertOutside`, `trapTab`, `shortcutBlocked`). Any new single-key shortcut must start with `if (shortcutBlocked(e) || typingTarget(e.target)) return;`.
- **Breakpoints:** Jobs geometry comes from `useJobsGeometry` (`screens/jobs/layout.ts`); do not add CSS-only column hiding (group rows count columns in code).
- **Skip link:** targets `#main-content .page`, then the selected or first `table.data tbody tr[tabindex]`, else the `h1`. A new list screen gets it for free if it uses `Table`.
- **Target sizes:** `test_pointer_targets_meet_the_24px_minimum_or_its_spacing_exception` runs on seven screens. New small icons need 24 px or the spacing exception.

## Settings deep links

`#/settings?tab=<category>&section=<id>` opens the category and scrolls to the section (opening a `<details>` if needed). `settingsTarget()` in `settings/chrome.tsx` accepts `id`, `sec-<x>` or `f-<x>`, and old `tab=keys` / `tab=claude` addresses redirect to Connections. Link to `sec-keys`, `sec-claude`, `sec-status`, `sec-usage`, `sec-settings-file`; a source-repair or scan-ledger panel should get its own `sec-` id and rail item.

## Where pipeline features will land (waiting on your contracts)

- **Review / Pending inventory:** a Jobs view tab beside "Close matches" (`JobsTabs` in `screens/Jobs.tsx`), using the same `Tabs` counts. Needs a count and list endpoint; the UI will not derive it from `/api/jobs`.
- **Match and exclusion reasons, hidden counts:** the details panel (`JobDetails.tsx`) "Why it matched" block and a one-line "N hidden by your rules" under the toolbar. Needs reasons per posting and a hidden count from the pipeline; nothing is invented client-side.
- **Companies health grouping:** Companies table groups (`groupOf` on `Table`) once a health state per company exists. Unknown must stay "Unknown".
- **Connection status:** Settings › Connections shows only what is known locally ("Key saved, not checked here"). If a pipeline check result becomes available through an existing endpoint, it can fill the "Status" column; the UI never calls a provider to find out.

## Scale

The posting store is around 291k rows. UI queries stay bounded: this branch adds no new endpoint or query; the next-date sort reads only `/api/pipeline`, which Follow-ups already used. Please keep any new list endpoint paged and give a total count, so tabs can show it without fetching the list.

## Update after the Phase 2 UX completion round (`claude/phase2-ux-finalization`)

**Blocked by Cline recovery, not started:** Review/Pending inventory, match and exclusion reasons, hidden-by-rules counts, Companies health grouping. Nothing on this branch reads or fakes those contracts.

New UI facts the pipeline work should know:

- **Applications filters are shared.** `ui/src/screens/applications/filters.ts` holds the one rule for search, closed postings, repeat postings (`same_as`) and the found window, used by the List and the Board. If the pipeline changes what `open`, `same_as` or `found` mean on `/api/jobs`, both views change together; please say so in the PR.
- **Counts:** the List's "Showing N of M applications" uses `isApplication` (same as `is_application` / `applications_count`, P-09). The Board's M is every job past New. A future "hidden by your rules" count should be its own number, never folded into either M.
- **Hidden-count placement:** when the contract exists, it belongs in the same count line (`.jobs-meta` on the List, `.board-meta` on the Board) as a separate clause, for example "… · 12 hidden by your rules".
- **Error states:** `ErrorNote` now takes `onRetry`; new pipeline-backed panels should use it for local reads, and skip it for anything that would contact a job board.

Not Cline's, noted for completeness: Settings › Connections can only say "Key saved, not checked here", because no stored result of the Keys and accounts Test exists. If one is ever stored locally, the row can show it with its date.
