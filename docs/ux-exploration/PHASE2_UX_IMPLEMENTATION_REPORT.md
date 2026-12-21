# Phase 2 UX implementation report

Date: 21 December 2026. Author: Claude. Status: **for owner review. Not merged, no release.**

| | |
|---|---|
| Base | `main` at `48fbf6b` (after #109 Phase 2 P0 and #110), merged with `main` `9e93ebd` (#112) by an ordinary merge |
| Branch | `claude/phase2-ux` |
| Evidence | `phase2-ux-evidence.zip`, attached to the PR conversation and not committed: before and after screenshots, measures, Figma reference frames and probe scripts |
| Deferred accessibility work | [`ACCESSIBILITY_FOLLOWUP_BACKLOG.md`](ACCESSIBILITY_FOLLOWUP_BACKLOG.md) |

This phase makes the main user journeys easier to understand and faster to use. It is **not** an accessibility compliance pass and does not claim WCAG conformance. Existing accessible behaviour was kept and re-checked (section 6).

---

## 1. What changed, in one line each

1. **Search setup is goal-first.** It opens on what you are looking for (titles, posted within), then where you can work, then your resume and skills, then More matching options, which starts closed. Each section says whether it is **Needed** or **Optional** and what it decides.
2. **Settings is one grouped list (Option B).** A single category list with Connections first replaces the tab row and the per-tab section rail. Only the open category lists its sections.
3. **Places are summarised.** Each place shows its words on one line ("6 words: British Columbia, BC, Vancouver …"), and **Edit words** opens the chips.
4. **The section marker follows the scroll.** Picking a section also moves keyboard focus to its heading.
5. **The Jobs panel puts the decision first.**
   - While a job is New, the footer offers only Open the posting and the decision.
   - About the job leads with pay, where you work, location, experience and when it was posted.
   - Bookkeeping moves under More details.
   - With no AI set up, the fit section is one line with a Set up link.
6. **Empty views say what belongs there.** Interested, Skipped and Applications now explain how a job gets there and link back to To review, instead of offering Run now.
7. **Applications › Search and application stats.** The tab is renamed (it shows "Stats" where the tab row is narrow, so nothing is cut off). Match buckets use one neutral ramp, and caution amber is kept for warnings.
8. **Keyboard shortcuts.** A new Help item, also opened with `?`, lists the keys that exist today.
9. **Clearer first run.** The steps are now "Roles and places" and "Resume, optional", and the second step asks "What roles are you looking for, and where?".
10. **Smaller fixes:**
    - Retired headings ("Your matches", "Your matches here") are renamed.
    - Pointers say Search setup where a setting moved there.
    - "the top 1 companies" now reads "the top company".
    - The Found column's posted age wraps instead of being cut off.
    - Under reduced motion, loading marks hold still instead of stopping part-way.
    - Explanatory text keeps an 80ch measure on wide windows.

## 2. Implementation matrix

| Approved change (source) | Screens and components | Figma | Tests |
|---|---|---|---|
| Search setup: important choices first, advanced disclosed (prompt §1; audit P1-1/§4; 08 Task 8) | `Settings.tsx` (order, titles, need tags, More matching options), `settings/chrome.tsx` (`railItems`), `settings.css` | R7b "Search setup preview" (71:2192) | `test_search_setup_puts_needed_choices_first` |
| Places editor progressive disclosure (prompt §1 "avoid overwhelming chip lists") | `settings/fields.tsx` `Regions` | R7b (places as a compact list) | same test |
| Scroll-spy and focus on jump (audit P1-2, P0 report §5.7) | `settings/chrome.tsx` `useScrollSpy`, `jumpToSection` | n/a | same test; Codex's sticky-rail test unchanged and passing |
| Settings Option B, Connections first (audit §4, N-11) | `settings/catalog.ts` (`TABS` order and hints), `settings/chrome.tsx` `SettingsNav`, `Settings.tsx`, `settings.css` | E10 "Connections first" (60:1816) | `test_settings_is_one_grouped_list`; existing Settings tests moved from tabs to links |
| Jobs panel hierarchy (prompt §2; A3 "Preparation moves to the application") | `jobs/JobDetails.tsx` (About the job, More details, fit line), `jobs/Matches.tsx` `JobFoot`, `tables.css` | R4d/R5c (66:1681, 69:2016) | `test_jobs_panel_puts_the_decision_first`; P0 and #107 geometry tests unchanged and passing |
| Meaningful empty states (prompt §4) | `jobs/Matches.tsx` | F "States" (51:947) | `test_empty_views_say_what_belongs_there` |
| Stats naming and placement (P0 report §9 item 8; H-02) | `nav.ts`, `PlaceTabs.tsx`, `bits.tsx` `Tabs` (`short`), `controls.css` | n/a | `_open(page, "Stats")` helper; chart-alignment test |
| Neutral Match ramp (H-03) | `analytics.css` | n/a | visual evidence |
| Shortcut reference (H-11, P1-7 part) | `components/Shortcuts.tsx`, `Feedback.tsx` (Help menu) | n/a | `test_keyboard_shortcuts_from_help_and_question_mark` |
| Welcome copy (H-07, prompt §4) | `Welcome.tsx` | E11 "Step 1 of 3" (60:1912) | first-launch test (new heading) |
| Line length (H-05) | `surfaces.css` | n/a | measured |
| Loading under reduced motion (M-05) | `responsive.css` | n/a | P0 reduced-motion check still passes |

## 3. Decisions, conflicts and reversible choices

| Topic | Sources | Choice | How to reverse |
|---|---|---|---|
| Settings default category | Before: Finding companies (first tab). E10 and N-11: "Connections first" | **Connections opens first.** `#/settings?tab=search` and every other `?tab=` still work. | Reorder `TABS` in `catalog.ts` |
| Usage this month and Advanced categories in E10 | E10 draws them as categories | **Not built.** Quotas already sit on Connections; the settings file tools stay in the header. Building these would move content between categories, which is a product decision beyond layout. | Add categories in `TABS` |
| Connection rows with status pills (E10) | E10 | **Not built.** The Connections content is unchanged; only the navigation changed. | Follow-up |
| Section deep links (`&section=`) | Audit §4.5 proposal | **Not built.** `section` remains an alias of `tab`, as before. | Follow-up |
| "Leave out titles with" (Figma) or "Skip titles with" (app) | R7b, `LABELS` | **Kept "Skip titles with"** so Search setup, Welcome and the plain-words summary use one term. | `LABELS.skip_titles` |
| Stats tab name | P0 report §9 item 8 and this prompt: "Search and application stats" | **Full name in the tab, breadcrumb and title;** the tab shows "Stats" at 1180 px and below so the six tabs never clip. | `short` on the tab item |
| Panel footer for undecided jobs | A3: rows offer Interested, Applied and Skip; preparation moves to the application | **Footer is the decision only while a job is New or Old.** Outreach and Convert appear from Interested onwards. Both stay in the panel body at all times. | `deciding` in `JobFoot` |
| "Convert" or "Tailor resume" | Figma says "tailored resume"; the app says Convert in the queue, toasts and Settings | **Kept "Convert"** (the footer reads "Convert resume") rather than renaming a feature across the app. | Product terminology decision |
| Applications next-date sort and Board "Show N more" (D-5) | 08 Task 6; H-06 | **Not built in this pass.** List-first with a remembered view (A4) already ships. | P1 |
| Companies grouping (D-4) | H-06 | **Not built.** | P1 |
| Full-window first run with role-group cards (E11) | E11 | **Copy only.** The step names and question follow E11; the existing dialog stays, so first-run capability is unchanged. | P1 |

No backend state, status name, route, API, schema, migration, setting key or persisted value changed. Interested, Applied and Skip behave as before.

## 4. Affected workflows (walked end to end on fixture data, light and dark)

| Workflow | Result |
|---|---|
| First-time setup | Welcome reads "Roles and places" and then "Resume, optional", and the first-launch test passes. Skip setup still lands on Jobs. |
| Discovery and triage | J, K, I, A, S, U and O work as before. The panel footer is the decision, and Undo toasts and the centring fixes from P0 are intact. |
| Reviewing job details | Pay, where you work, location, experience and posted come first. Everything else is one click away under More details. |
| Marking Interested, Applied or Skip | The transitions and counts are unchanged, and the empty Interested and Skipped views now explain themselves. |
| Applications | List first, with the remembered view (A4) unchanged. Follow-ups, Outreach and Search and application stats are tabs. |
| Follow-ups and outreach | Unchanged. The outreach select appears in the panel from Interested onwards. |
| Managing sources | Companies is unchanged, apart from the heading "Matches from this company". |
| Editing Search setup | Titles are on the first screen. The preview, Save and re-filter, and Discard are unchanged. |
| Understanding completion and the next check | The R5a end state and the "since your last check" strip are unchanged. |

## 5. Evidence (measured, fixture data, headless Chromium)

**Search setup:**

| | 1340×880 before | after | 1000×640 before | after |
|---|---|---|---|---|
| Top of "What you are looking for" (job titles), px from page top | 1,105 | **296** | 1,245 | **402** |
| Top of Places, px | 1,822 | **1,041** | 1,990 | **1,175** |
| First section on screen | Your resume | **What you are looking for** | Your resume | **What you are looking for** |
| Visible controls | 254 | **187** | 254 | **187** |
| Tab stops in the page | 154 | **136** | 154 | **136** |
| Page height, px | 4,523 | **4,267** | 5,132 | **4,876** |

At 1920×1080 the height drops from 3,583 to 3,411 px, and at 900×700 from 5,308 to 5,041 px.

**Settings:**
- Navigation layers in the page drop from **2 to 1** at every size measured (tab row plus rail becomes one list).
- The first category opened is now **Connections** (before: Finding companies).
- At 1000 and 900 px, visible controls on Connections drop from 84 to 79 and on Runs from 43 to 39, because the section list is left out there.

**Jobs panel:**
- At 1000×640 the panel body is 32 px shorter (272 to 240).
- At every size, the footer for an undecided job loses two controls (outreach select, Convert).
- The fit block for an unconfigured AI goes from a heading, a disabled button and three lines to one line.

**Applications:** the six tabs fit with no clipping at 900, 1000, 1340 and 1920 px. Before this change, "Search and application stats" would have clipped at 900 px, which is why the short form exists.

**axe-core 4.14.1**, serious or critical, WCAG 2.0 to 2.2 A and AA tags, on Search setup, Settings (Connections and Runs), Applications, Stats and the Jobs panel, light and dark: **0 on main and 0 on this branch.** This is a regression gate, not a conformance claim.

**Figma cross-check.** Frames read from the latest page, "Refinement and decisions, Dec 20", plus E10 and E11. No newer explorations exist in the file. The frames are in the evidence zip under `figma/`.

## 6. Accessibility non-regression

The following were kept and re-tested by the existing browser gate, all passing:
- P0 dialog focus containment.
- Reduced-motion scrolling.
- Rail-aware toasts and the save bar.
- Readable closed and decided rows, with no opacity.
- Retired-name tests.
- Capped durations.
- Codex's sticky rail, Help alignment, chart alignment and Jobs geometry checks.

New UI is built to the same bar:
- The shortcuts list uses the shared `Modal` (focus containment, Escape, focus return).
- Settings categories are links with `aria-current="page"` inside one labelled `nav`.
- Section links are buttons with `aria-current`, and a pick moves focus to the section heading.
- Edit words is a button with `aria-expanded` and `aria-controls`.
- Need tags are text, not colour.
- `?` is ignored while typing or when another dialog is open.

**Incidental accessibility gain:** the narrow-window Settings rail can no longer leave focus on a button that scrolled away. Below 1180 px the section list is left out, and section picks in Search setup move focus to the heading. This was backlog item 3; it is recorded there as addressed by the layout change, without manual screen-reader validation.

## 7. Tests and validation

| Check | Result |
|---|---|
| `cd ui && npm ci && npm run typecheck && npm run build` | Pass |
| `ui_dist` | Rebuilt from the merged source; a second build is byte-identical. `app.js` `c9fed9b3…68db`, `app.css` `0c1ccf6c…96fc`, `index.html` unchanged |
| `python -m pytest -q tests` | **564 passed, 1 skipped** |
| `python -m pytest -q tests/browser_gate.py` | **38 passed**: 5 new checks, all five failing on `main` 48fbf6b; #112's new Update history check; and existing checks moved from Settings tabs to the category list |
| `pyflakes outreach.py app.py tests` | Clean |
| Diff scope | UI source, styles, the gate, `ui_dist` and these docs. No updater, release, version, installer, security, API or data changes. #112's `Update.tsx` work arrived by merge and was not edited. |

**Test edits, explained:**
- Settings tests now find categories as links, not tabs.
- `_open(page, "Stats")` accepts the full or short tab name.
- The first-launch test uses the new Welcome heading.
- The width test asserts six visible, clickable Settings categories instead of six tabs.

No check was removed or weakened.

## 8. Residual issues and follow-ups (UX)

1. Connections content is not yet the E10 row-per-connection layout with status pills.
2. Applications next-date sort, Board "Show N more" (D-5), and Companies grouping (D-4).
3. The full-window first run with role-group cards (E11). Only the copy changed here.
4. The skills catalogue in Your resume and skills is still long when opened. It is last and optional now, but could collapse by default when you already have skills.
5. "Convert" as a feature name is a terminology question for the owner ("Tailor resume" matches Figma).
6. The five-person first-click test of the Companies label (08 §4) is still not run.
7. Human usability sessions on the new Settings list and Search setup order are planned, not run.

Accessibility items are in [`ACCESSIBILITY_FOLLOWUP_BACKLOG.md`](ACCESSIBILITY_FOLLOWUP_BACKLOG.md).
