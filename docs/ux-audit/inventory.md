# Pathfinder application inventory

**Source of truth for later UX audit work.** This document covers Phase 1 only.

| Field | Value |
|---|---|
| Repository | `PDixant/findJobApplications` |
| Commit | `18b708683a289a57ac47a9141b230fec304df0a8` (`18b7086`, merge of PR #70) |
| App version in `pyproject.toml` | 1.9.23 |
| UI entry | `ui/src/main.tsx` → `ui/src/App.tsx` |
| Router | Hash router in `ui/src/router.ts` |
| Server | `jobwatcher/server.py`, opened by `python app.py` / `pathfinder` |

## Evidence limits

**Code-verified:** Routes, labels, components, overlays, and query parameters below come from source at `18b7086`.

**Observed:** None. The running app was not opened.

**Why the live UI was inaccessible:**

- `python app.py` needs the desktop extras (`fastapi`, `uvicorn`, and related packages). Those modules are not installed in this environment (`ModuleNotFoundError: No module named 'fastapi'`).
- The audit rules forbid installing packages.
- Without the local server, the React app has no session token. `App.tsx` then shows only the token gate (`Open Pathfinder from its window`), not the working screens.
- Chrome is present on the machine, but there is no authenticated app URL to load.

Every working view is therefore **partially inspected** (source and committed docs) rather than **observed**. Later auditors should open the running app before writing page audits. Do not treat screenshots in `docs/screenshots/` as current: they predate this commit’s Close matches tab and matching copy.

**Inferred:** None of the view names below are inferred. Conditional overlays that depend on first-run, updates, or keys are listed from code; whether they appear in a given session depends on data this audit did not load.

---

## Application shell

Code-verified in `ui/src/App.tsx`.

The shell is a left sidenav plus a main column. The top bar holds **Run now**, **Help** (`?`), and **New version ready** when GitHub has a newer build. Hash routes select the screen. Unknown hashes fall back to Today (`router.ts` lines 8–11).

Without a token, the shell is replaced by:

| View | Type | Route | Entry Point | Primary Component | Supporting Components | Main Purpose | Audit Status |
|---|---|---|---|---|---|---|---|
| Token gate | other | any URL without `#token=` or stored `jw.token` | Opening the built UI outside the app window | `App` (`ui/src/App.tsx` lines 121–127) | `ui/src/api.ts` `readToken` | Tells the user the page only works inside the window `python app.py` opens | partially inspected |

Shell notices (not destinations):

- Settings problem banner, with **Open Settings** (`App.tsx` lines 174–181).
- Telemetry invite: **Review & turn on** / **No thanks** (`App.tsx` lines 183–202).
- Restart notice when files changed on disk (`RestartNotice`, `App.tsx` lines 275–296).
- Offline note: **Reconnecting to the app** (`App.tsx` line 160).
- Toasts (`App.tsx` lines 220–234).

---

## Navigation hierarchy

Code-verified labels from `App.tsx` lines 130–146 and `FeedbackNav`.

```text
Pathfinder
├── Brand (logo, name, “by Dixant Patel” → GitHub)
├── Find
│   ├── Today                          #/dashboard
│   ├── Jobs                           #/jobs  (also lights for applied, close, postings, google)
│   │   ├── Your matches               #/jobs
│   │   ├── Close matches              #/close
│   │   ├── Applied                    #/applied
│   │   ├── All saved postings         #/postings
│   │   └── Found on Google            #/google
│   └── Companies                      #/companies
├── Apply
│   ├── Pipeline                       #/pipeline
│   │   ├── Board                      (in-page tab, not a route)
│   │   └── Follow-ups                 (in-page tab, not a route)
│   └── Outreach                       #/outreach
├── Manage
│   ├── Analytics                      #/analytics
│   ├── Activity                       #/activity
│   └── Settings                       #/settings
│       ├── Which jobs                 #/settings?tab=jobs
│       ├── Finding companies          #/settings?tab=search
│       ├── Runs and alerts            #/settings?tab=runs
│       ├── Claude and email           #/settings?tab=claude
│       ├── Keys                       #/settings?tab=keys
│       ├── Appearance                 #/settings?tab=appearance
│       ├── Privacy & Usage            #/settings?tab=privacy
│       └── Updates                    #/settings?tab=updates
├── Help
│   ├── Report a problem               (modal)
│   ├── Suggest a feature              (modal)
│   └── Support Pathfinder             (external GitHub Sponsors)
└── Top bar (every working screen)
    ├── Run now / Other ways to run / run progress
    ├── Help (?)
    └── New version ready
```

Sidenav counts (code-verified):

- **Jobs:** `summary.jobs.matches`, falling back to `summary.jobs.open`.
- **Companies:** company list length.
- **Pipeline:** follow-up count, hidden when zero.
- **Outreach:** companies in `to_write`, `follow_up`, or `drafts`.

`docs/GUIDE.md` still says Settings has seven tabs and omits **Privacy & Usage**. The running product at this commit has eight tabs (`Settings.tsx` lines 48–58).

---

## Discovered routes

All routes are hash paths. Query strings are optional.

| Route | Screen id | What it opens |
|---|---|---|
| `#/dashboard` | `dashboard` | Today. Default when the hash is missing or unknown. |
| `#/jobs` | `jobs` | Jobs → Your matches |
| `#/jobs?job=<key>` | `jobs` | Your matches with that job’s inspector open |
| `#/jobs?found=run` | `jobs` | Your matches filtered to the latest run |
| `#/jobs?found=day` | `jobs` | Your matches filtered to the last 24 hours |
| `#/jobs?found=recent` | `jobs` | Your matches filtered to the last 5 days |
| `#/close` | `close` | Jobs → Close matches |
| `#/applied` | `applied` | Jobs → Applied |
| `#/applied?job=<key>` | `applied` | Applied with that job’s inspector open |
| `#/postings` | `postings` | Jobs → All saved postings |
| `#/google` | `google` | Jobs → Found on Google |
| `#/companies` | `companies` | Companies |
| `#/companies?result=<RESULT>` | `companies` | Companies filtered by last-run result |
| `#/companies?c=<name>` | `companies` | Companies with that company’s drawer open |
| `#/pipeline` | `pipeline` | Pipeline (Board tab by default; Follow-ups is local state) |
| `#/outreach` | `outreach` | Outreach |
| `#/outreach?c=<company>` | `outreach` | Outreach with that company selected |
| `#/outreach?skipped=1` | `outreach` | Outreach including skipped roles |
| `#/analytics` | `analytics` | Analytics |
| `#/activity` | `activity` | Activity |
| `#/settings` | `settings` | Settings → Which jobs (default tab) |
| `#/settings?tab=<id>` | `settings` | Settings tab. Valid ids: `jobs`, `search`, `runs`, `claude`, `keys`, `appearance`, `privacy`, `updates` |
| `#/settings?section=<id>` | `settings` | Same as `tab` if the value is a valid tab id (`Settings.tsx` line 150) |

Launch URL also accepts `#token=…` (and optional `events=`). `api.ts` stores the token, then replaces the hash with `#/dashboard`.

There is no dedicated route for Welcome, job details, company details, Message, or Help. Those are overlays or in-page state.

---

## Pages and tabs

Audit Status is **partially inspected** for every row: source was read; the live screen was not opened.

### Primary pages

| View | Type | Route | Entry Point | Primary Component | Supporting Components | Main Purpose | Audit Status |
|---|---|---|---|---|---|---|---|
| Today | Page | `#/dashboard` | Sidenav **Today**; default route; run chip in the top bar | `Dashboard` (`ui/src/screens/Dashboard.tsx`) | `CompanyStatus` (`BoardMap.tsx`), `NextUp`, `MatchGroup`, `MatchList`, `FitBadge` | Show open-match count, last-run vs earlier-today matches, next actions, monthly usage, and company-run status | partially inspected |
| Jobs | Page | `#/jobs` (parent) | Sidenav **Jobs** | `JobsScreen` (`ui/src/screens/Jobs.tsx` lines 21–40) | `Tabs` | Host the five Jobs tabs under one header | partially inspected |
| Companies | Page | `#/companies` | Sidenav **Companies**; Today company bar/legend; Analytics footer | `Companies` (`ui/src/screens/Companies.tsx`) | `FindingCompanies`, `AddCompanies`, `Drawer`, `CompanyForm`, `Table` | Watch the company list, last-run results, discovery, and per-company edits | partially inspected |
| Pipeline | Page | `#/pipeline` | Sidenav **Pipeline**; Today **Next up** follow-up row | `Pipeline` (`ui/src/screens/Pipeline.tsx`) | `Tabs`, `Stats`, `MoveTo`, `FollowUps` | Track applications by status and follow-ups | partially inspected |
| Outreach | Page | `#/outreach` | Sidenav **Outreach**; Jobs pick-bar **Draft emails**; Pipeline **Draft follow-up** | `Outreach` (`ui/src/screens/Outreach.tsx`) | `Workspace`, `PeoplePicker`, `DraftForm`, `Accounts` | Find contacts, write drafts, hand off to mail, mark sent/replied | partially inspected |
| Analytics | Page | `#/analytics` | Sidenav **Analytics** | `Analytics` (`ui/src/screens/Analytics.tsx`) | `UsageWeek`, `HBars`, `Columns`, `RunCharts` | Snapshot of matches, actions, runs, and this week’s local usage | partially inspected |
| Activity | Page | `#/activity` | Sidenav **Activity** | `Activity` (`ui/src/screens/Activity.tsx`) | `RunRow`, `LogPanel` | List past runs and the live log | partially inspected |
| Settings | Page | `#/settings` | Sidenav **Settings**; many in-app links | `Settings` (`ui/src/screens/Settings.tsx`) | `Tabs`, `PlainWords`, `SettingsTools`, tab panels | Edit search filters, discovery, schedule, AI, keys, look, privacy, updates | partially inspected |

### Jobs tabs

`JobsScreen` tabs (`Jobs.tsx` lines 28–34). Each tab is its own hash route.

| View | Type | Route | Entry Point | Primary Component | Supporting Components | Main Purpose | Audit Status |
|---|---|---|---|---|---|---|---|
| Your matches | Tab | `#/jobs` | Jobs tab **Your matches**; Today **All matches** and match rows | `Matches` with `applied={false}` (`Jobs.tsx`) | `Table`, `QuickView`, `JobDetails`, `PickBar`, `ActiveFilterStrip`, `ScoreUnscored`, `ApplicationStatus`, `RecruiterCell` | Triage filtered matches: search, filter, sort, open details, set status, convert resume, find recruiters | partially inspected |
| Close matches | Tab | `#/close` | Jobs tab **Close matches** | `CloseMatches` (`Jobs.tsx` lines 48–87) | `Empty`, `External` | Review up to 30 recent jobs that missed Your matches by one check and would score Good or Strong; **Add to Your matches** or **Not for me** | partially inspected |
| Applied | Tab | `#/applied` | Jobs tab **Applied**; Pipeline “more in Jobs” for applied lanes | `Matches` with `applied={true}` | Same as Your matches | List jobs marked Applied, Interviewing, Offer, or Rejected | partially inspected |
| All saved postings | Tab | `#/postings` | Jobs tab **All saved postings** | `Postings` (`Jobs.tsx` lines 1075–1150) | `Table`, `Pager`, `ActiveFilterStrip` | Search every saved posting, matched or not | partially inspected |
| Found on Google | Tab | `#/google` | Jobs tab **Found on Google**; Settings search hint **Check them on Google** | `FoundOnGoogle` (`ui/src/screens/FoundOnGoogle.tsx`) | `GoogleChecks`, `Table` | See every job the last web searches returned and why it is or is not a match; open saved Google checks in the browser | partially inspected |

Your matches default filters (code-verified): Found = **Last 5 days**; closed postings hidden; duplicate postings folded. Applied defaults: closed shown, repeats shown.

Match column at this commit shows a tier (**Strong** / **Good** / **Fair** / **Weak**) and the top reason (`Fit.tsx` `MatchCell`). Full point reasons stay in the job inspector (`MatchReasons`).

### Pipeline tabs

These tabs do **not** change the hash. `Pipeline` keeps `view` in React state (`Pipeline.tsx` lines 44, 94–97).

| View | Type | Route | Entry Point | Primary Component | Supporting Components | Main Purpose | Audit Status |
|---|---|---|---|---|---|---|---|
| Board | Tab | `#/pipeline` (no tab query) | Pipeline tab **Board** | `Pipeline` board branch | `Stats`, lane columns, `MoveTo` | Drag or Move cards among Applied, Interviewing, Offer, Rejected, Skipped. New matches stay off the board. | partially inspected |
| Follow-ups | Tab | `#/pipeline` (no tab query) | Pipeline tab **Follow-ups**; Board **Show all** | `FollowUps` `mode="all"` | Search on the shared toolbar | List applications and emails due a follow-up; **Draft follow-up** goes to Outreach; **Check done** for applications | partially inspected |

### Settings tabs

Tab id is stored in `?tab=`. Default is `jobs`.

| View | Type | Route | Entry Point | Primary Component | Supporting Components | Main Purpose | Audit Status |
|---|---|---|---|---|---|---|---|
| Which jobs | Tab | `#/settings?tab=jobs` | Settings tab; Welcome is separate | `Settings` + sections `resume`, `jobs`, `places`, `ranking` | `ResumeUpload`, field editors | Resume PDF/.tex, titles, skills, age, years, remote/region rules, ranking | partially inspected |
| Finding companies | Tab | `#/settings?tab=search` | Settings tab; Companies **Change searches**; Found on Google **Search settings** | `Settings` + sections `search`, `explore`, `career_sites` | `SearchBuilder`, `SearchList`, `QueryHelp` | Web search, open company lists, careers-page lookups | partially inspected |
| Runs and alerts | Tab | `#/settings?tab=runs` | Settings tab | `Settings` + sections `schedule`, `tracker`, `alerts` | `Background`, `PhoneAlerts` | Schedule, tray/startup, desktop and phone alerts | partially inspected |
| Claude and email | Tab | `#/settings?tab=claude` | Settings tab | `Settings` + sections `ai`, `outreach` | `ClaudeHelp`, `Connections` | AI consent, scoring, resume files, recruiter email settings, LinkedIn connections | partially inspected |
| Keys | Tab | `#/settings?tab=keys` | Settings tab; many “Add a key” links | `Keys` (`Settings.tsx`) | `KeyRow` | Save search, Hunter, AI, Gmail, and ntfy credentials; set active AI / Ollama | partially inspected |
| Appearance | Tab | `#/settings?tab=appearance` | Settings tab | `Appearance` | Theme, density, paint radios | Light/dark, Comfortable/Compact, Kanso / Sandhyā / Utthāna paints | partially inspected |
| Privacy & Usage | Tab | `#/settings?tab=privacy` | Settings tab; telemetry invite; Analytics usage links | `PrivacyUsage` | Preview / export / clear | Local usage log and weekly-summary opt-in | partially inspected |
| Updates | Tab | `#/settings?tab=updates` | Settings tab; update pill **What's new** | `UpdatesPanel` (`ui/src/components/Update.tsx`) | `News`, `WhatChanged` | Version, changelog, check/apply update | partially inspected |

Settings also always shows the **In plain words** aside (`PlainWords`) and, while dirty, a save bar. Settings search can jump tabs.

Section titles from `jobwatcher/settings.py` `SECTION_TITLES`: Your resume, Which jobs, Where, Finding new companies, Open company lists, Best matches first, Careers websites, Runs and alerts, Recruiter emails, Automatic runs, AI help, Phone alerts.

### Nested / in-page views (not separate routes)

These are not sidenav destinations. They are listed so later audits do not miss them.

| View | Type | Route | Entry Point | Primary Component | Supporting Components | Main Purpose | Audit Status |
|---|---|---|---|---|---|---|---|
| Today company status | other | `#/dashboard` | Always on Today (above the grid while a run is going, below otherwise) | `CompanyStatus` (`ui/src/components/BoardMap.tsx`) | Stack bar, legend, optional company map | Summarize last-run company results or live run progress; **Show every company** | partially inspected |
| Add companies | other | `#/companies` | **Add companies** on Companies | `AddCompanies` (`ui/src/screens/CompanyEditing.tsx`) | Import preview | Add one company from a link, or import a spreadsheet after preview | partially inspected |
| Finding new companies | other | `#/companies` | Card on Companies | `FindingCompanies` (`ui/src/screens/FindingCompanies.tsx`) | Search scores, open-list progress, missing boards | See discovery yield, per-search scores, and companies with no readable board | partially inspected |
| Outreach company workspace | nested page | `#/outreach?c=` | Company list on Outreach | `Workspace` (`Outreach.tsx`) | `PeoplePicker`, `DraftForm` | Work one company’s contacts and drafts | partially inspected |
| Activity run detail | other | `#/activity` | Expand a run row | `RunRow` | — | Show that run’s new matches, errors, and request counts | partially inspected |
| Activity log | other | `#/activity` | **The log** disclosure | `LogPanel` | — | Read recent log lines | partially inspected |
| Search builder | other | `#/settings?tab=search` | **Search builder** disclosure | `SearchBuilder` (`ui/src/screens/SearchBuilder.tsx`) | Site grid, chips | Build Google queries from boards, titles, and places | partially inspected |
| Check on Google | other | `#/google` | Top of Found on Google | `GoogleChecks` | — | Open saved or built searches in the system browser | partially inspected |

---

## Overlays, drawers, and menus

| View | Type | Route | Entry Point | Primary Component | Supporting Components | Main Purpose | Audit Status |
|---|---|---|---|---|---|---|---|
| Set up Pathfinder | Modal | overlay on any screen when `setup.needed` | First run | `Welcome` (`ui/src/components/Welcome.tsx`) | Steps: Welcome, Jobs, Places, Skills, Keys, Schedule | Collect titles, places, skills, optional keys, and run times, then start the first run. **Skip setup** is available. | partially inspected |
| Welcome: Welcome | other | same overlay | Step 0 | `Welcome` | — | Explain the product | partially inspected |
| Welcome: Jobs | other | same overlay | Step 1 | `Welcome` | `Chips` | Job titles and skip titles | partially inspected |
| Welcome: Places | other | same overlay | Step 2 | `Welcome` | `Regions` | Regions; copy states Remote, Anywhere, and Work from home also count | partially inspected |
| Welcome: Skills | other | same overlay | Step 3 | `Welcome` | `Chips` | Description skills (`must_mention`) | partially inspected |
| Welcome: Keys | other | same overlay | Step 4 | `Welcome` | `KeyRow` | Optional Serper, Hunter, Anthropic, Gemini, OpenAI | partially inspected |
| Welcome: Schedule | other | same overlay | Step 5 | `Welcome` | Optional sign-in startup | Run times; **Save and run the first check** | partially inspected |
| Job details | other | `#/jobs?job=` or `#/applied?job=` | Row click, Enter/Space, Today/Companies/Google links | `QuickView` + `JobDetails` (`Jobs.tsx`, `bits.tsx`) | `FitPanel`, `WhyMatched`, `MatchReasons`, `GapList`, `ResumePanel`, `RecruiterPanel`, `PeoplePanel` | Inspect fit, match reasons, facts, notes, tailored resume, recruiter, people you know, description. Fixed inspector, not a covering sheet. | partially inspected |
| Company details | Drawer | `#/companies?c=` | Company row; missing-board company name; Today map square | `Drawer` + `CompanyDetails` (`Companies.tsx`, `bits.tsx`) | `CompanyForm`, `CompanySignal` | Last-run result, facts, matches at that company, edit/watch, **Check this company now** | partially inspected |
| Message company | Modal | overlay on Jobs | Recruiter **Find** / envelope / **Message** | `MessageDialog` (`ui/src/components/Recruiter.tsx`) | `DraftForm`, Hunter lookup, add person | Find or pick a person, write a draft, open mail, mark sent | partially inspected |
| Before anything goes to Claude | Modal | overlay | First manual Claude/AI action | `ConsentDialog` (`ui/src/components/ClaudeConsent.tsx`) | — | One-time consent listing what is sent | partially inspected |
| Leave without saving? | Modal | overlay on Settings navigation | Leaving Settings with unsaved changes | `LeaveDialog` (`Settings.tsx`) | `setLeaveGuard` in `router.ts` | Keep editing, or drop the draft | partially inspected |
| Report a problem | Modal | overlay | Help → **Report a problem** | `FeedbackDialog` (`ui/src/components/Feedback.tsx`) | — | Compose a GitHub issue; user submits on GitHub | partially inspected |
| Suggest a feature | Modal | overlay | Help → **Suggest a feature** | `FeedbackDialog` | — | Compose a GitHub idea issue | partially inspected |
| Help menu | other | top bar | **?** button | `HelpButton` | — | Same three Help actions as the sidenav | partially inspected |
| Other ways to run | other | top bar | Arrow beside **Run now** | `RunControls` menu | — | **Re-filter saved postings**, **Search the web, then run**, **Run and list what's new** | partially inspected |
| New version | other | top bar | **New version ready** | `UpdateNotice` popover | `WhatChanged` | Update now, What’s new, Not now | partially inspected |
| Update before this run | Modal | overlay | **Run now** / search / since-last-check when GitHub has a newer version | `UpdateBeforeRun` | — | **Update, then run**, **Run this version**, or **Cancel** | partially inspected |
| What's new after update | Modal | overlay | After an update, if `setup` is not needed | `WhatsNew` | `News` | Show release notes; **Got it** | partially inspected |
| Update anyway? | Modal | overlay | Update when local program files were edited | `SaveChangesAsk` | — | Save copies and update, or Not now | partially inspected |
| Updating Pathfinder | Modal | overlay | After **Update now** | `UpdatingNote` | — | Progress, then restart or reopen | partially inspected |
| Application status menu | other | Jobs rows / inspector | Status control | `ApplicationStatus` | — | Set New, Applied, Interviewing, Offer, Rejected, Skipped, Old | partially inspected |
| Pipeline Move to | other | Pipeline cards | **Move to** | `MoveTo` | — | Change a card’s status without dragging | partially inspected |
| Region filter | other | Your matches / Applied | **Region** pill | `RegionFilter` | — | Multi-select regions | partially inspected |
| More filters | other | Your matches / Applied | **More** pill | `MoreFilters` | — | Level, workplace, Only, closed, repeats | partially inspected |

Confirm controls (`Confirm` in `bits.tsx`) are inline, not modals: delete draft, remove connections, remove companies with no board.

---

## Overlay triggers

| Overlay | Trigger |
|---|---|
| Welcome | `GET setup` returns `needed: true` and the user has not finished or skipped this session |
| Job inspector | Open a match from Jobs, Applied, Today, Companies, Found on Google, or `?job=` |
| Company drawer | Open a company row, `?c=`, or a Today map square |
| Message | Jobs Recruiter cell or inspector **Message** / **Find** |
| Claude consent | First fit score, Convert, Outreach write, or Settings score, if not already consented |
| Leave without saving | Navigate away from Settings while the draft is dirty |
| Report / idea | Sidenav Help or top-bar `?` |
| Other ways to run | Top-bar chevron beside **Run now** |
| Update pill | `update` query reports a newer version that was not dismissed |
| Update before run | Full / search / since-last-check start, newer version, not already skipped this session |
| What's new | `GET news` returns notes and setup is not needed |
| Toasts | Saves, copies, run errors, Convert, prune undo, and similar |

---

## Shared components

Used across screens. Not pages.

| Component | File | Role |
|---|---|---|
| `App` / `SideNav` | `ui/src/App.tsx` | Shell, nav, notices, toasts |
| `RunControls` | `ui/src/components/RunControls.tsx` | Run now, other run modes, live progress, Convert progress in the top bar |
| `HelpButton`, `FeedbackNav` | `ui/src/components/Feedback.tsx` | Help entry points |
| `UpdateNotice`, `UpdateBeforeRun`, `WhatsNew`, `UpdatesPanel` | `ui/src/components/Update.tsx` | Updates |
| `Welcome` | `ui/src/components/Welcome.tsx` | First-run setup |
| `Tabs`, `SearchInput`, `PillSelect`, `Empty`, `ErrorNote`, `Confirm`, `Drawer`, `QuickView`, `External` | `ui/src/components/bits.tsx` | Shared chrome |
| `Table`, `Pager`, `TableSkeleton` | `ui/src/components/Table.tsx` | Data tables |
| `ActiveFilterStrip` | `ui/src/components/ActiveFilterStrip.tsx` | Removable filter chips |
| `ApplicationStatus` | `ui/src/components/ApplicationStatus.tsx` | Job status control |
| `FitBadge`, `MatchCell`, `Flags`, `GapList` | `ui/src/components/Fit.tsx` | Match tier, fit verdict, posting flags, gap list |
| `RecruiterCell`, `PickBar`, `MessageDialog` | `ui/src/components/Recruiter.tsx` | Recruiter lookup and batch actions |
| `ClaudeConsent` | `ui/src/components/ClaudeConsent.tsx` | AI consent |
| `CompanyStatus` | `ui/src/components/BoardMap.tsx` | Today company bar and map |
| Queries / live / convert | `ui/src/queries.ts`, `live.ts`, `convert.ts` | Server state, SSE, Convert queue |

State: TanStack Query for server data; hash route for screens; `localStorage` / prefs for Jobs filters, sort, density, company map, dismissed update.

---

## Query parameters (complete)

| Param | Screens | Effect |
|---|---|---|
| `job` | `jobs`, `applied` | Open that match in the inspector |
| `found` | `jobs` | `recent`, `run`, or `day` Found filter |
| `result` | `companies` | Filter by last-run result code |
| `c` | `companies` | Open company drawer |
| `c` | `outreach` | Select company |
| `skipped` | `outreach` | `1` includes skipped roles |
| `tab` or `section` | `settings` | Settings tab id |

Pipeline Board / Follow-ups, Analytics day span, Jobs filters other than `found`, and Activity disclosures are not in the URL.

---

## Areas that could not be inspected

| Area | Why |
|---|---|
| Every working screen in the running app | App extras not installed; install forbidden; no token without the server |
| Welcome, empty states, error states, live run progress | Need a running server and real or fixture data |
| Key-gated flows (web search, Hunter, Claude/Ollama Convert, Gmail drafts, ntfy) | Need keys and a running app |
| Windows tray, sign-in startup, native window chrome | This environment is Linux; those surfaces are OS-specific |
| Desktop notifications | Need the running app and OS notification support |
| CLI (`pathfinder run`, `outreach`, `folder`) | Out of the in-app UI inventory; documented in `docs/GUIDE.md` only |
| `jobwatcher/ui_dist` vs `ui/src` drift | Dist is committed; this inventory follows `ui/src` at `18b7086` |

---

## Pages and tabs for later per-view audits

Later workers should audit each of these separately. Overlays can be covered in the parent view if linked.

| View | Route | Primary component |
|---|---|---|
| Today | `#/dashboard` | `Dashboard` |
| Jobs (tab host) | `#/jobs` | `JobsScreen` |
| Your matches | `#/jobs` | `Matches` (`applied={false}`) |
| Close matches | `#/close` | `CloseMatches` |
| Applied | `#/applied` | `Matches` (`applied={true}`) |
| All saved postings | `#/postings` | `Postings` |
| Found on Google | `#/google` | `FoundOnGoogle` |
| Companies | `#/companies` | `Companies` |
| Pipeline Board | `#/pipeline` | `Pipeline` |
| Pipeline Follow-ups | `#/pipeline` | `FollowUps` |
| Outreach | `#/outreach` | `Outreach` |
| Analytics | `#/analytics` | `Analytics` |
| Activity | `#/activity` | `Activity` |
| Settings: Which jobs | `#/settings?tab=jobs` | `Settings` |
| Settings: Finding companies | `#/settings?tab=search` | `Settings` |
| Settings: Runs and alerts | `#/settings?tab=runs` | `Settings` |
| Settings: Claude and email | `#/settings?tab=claude` | `Settings` |
| Settings: Keys | `#/settings?tab=keys` | `Keys` |
| Settings: Appearance | `#/settings?tab=appearance` | `Appearance` |
| Settings: Privacy & Usage | `#/settings?tab=privacy` | `PrivacyUsage` |
| Settings: Updates | `#/settings?tab=updates` | `UpdatesPanel` |

Welcome is a first-run modal, not a route. Audit it with onboarding, not as a sidenav page.
