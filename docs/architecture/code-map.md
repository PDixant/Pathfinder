# Pathfinder code map

Start with [agent coordination](../AGENTS.md), [the contribution guide](../../CONTRIBUTING.md)
and [storage ownership](../../jobwatcher/contracts.py). This map describes the main source line.
The [ledger](refactor-ledger.md) records measurements, decisions and next steps.

```mermaid
flowchart LR
  CLI[job_watcher.py] --> runner[runner.run_once]
  desktop[desktop.main] --> factory[server.create_app]
  factory --> runs[api_runs.register]
  runs --> control[Runs and RunControl] --> runner
  runner --> boards[boards and website]
  runner --> discovery[discovery] --> companies[companies]
  runner --> store[store and tracked]
  ui[React App] --> api[api.ts and live.ts] --> factory
  factory --> reading[api_reading.register] --> store
  factory --> settings[api_settings.register] --> save[settings.save]
```

Arrows above describe operational flow. They include callbacks. For literal import edges use
[the machine-readable snapshot](dependency-graph.json).

## Find the owner

| Change | Start here | Contract to protect |
|---|---|---|
| Startup | [package bootstrap](../../jobwatcher/__init__.py#L6), [desktop](../../jobwatcher/desktop.py#L146), [CLI](../../jobwatcher/cli.py#L16) | Finish pending maintenance before third-party imports. Preserve both script aliases and the legacy facade. |
| Scan | [run_once](../../jobwatcher/runner.py#L737), _run_lifecycle, _run_once | One run lock, cancellation, partial results, event order, history and scheduler ownership. |
| Search | [search_queries](../../jobwatcher/config.py#L1052), [discovery](../../jobwatcher/discovery.py), [open lists](../../jobwatcher/openlists.py) | Keep provider limits, removed queries and board attribution separate. Searches take turns (search.asked), so a limit can't starve the same ones. The open list has no cursor: next_boards picks failed and due, then unread, then oldest. |
| Found companies | [company_changes](../../jobwatcher/company_changes.py), [commit_company_rows](../../jobwatcher/tracked.py) | What a run changed is in the state before the list is replaced, with the name of the file that replaces it. That file is gone exactly when the list was replaced (went_in), so a killed run is neither lost nor repeated. What can't be saved waits in the state. A change made in another program during a run counts more than the run's. |
| Edit | [reading routes](../../jobwatcher/api_reading.py), [save_company_rows_with_edits](../../jobwatcher/tracked.py#L499) | Apply queued edits before saving. Acknowledge only after successful CSV replacement. |
| Settings | [save](../../jobwatcher/settings.py#L379), [settings screen](../../ui/src/screens/Settings.tsx) | Preserve hand edits and unknown keys, draft state and the leave guard. |
| AI and outreach | [consent](../../jobwatcher/ai.py#L254), [outreach routes](../../jobwatcher/api_outreach.py), [drafts](../../jobwatcher/outreach_app.py) | Separate automatic consent from interactive consent. Saving a draft must never send mail. |
| UI | [main](../../ui/src/main.tsx), [App](../../ui/src/App.tsx), [Matches](../../ui/src/screens/jobs/Matches.tsx), [styles](../../ui/src/styles.css) | Jobs and Pipeline share Matches. Preserve cache keys, saved preferences, focus and ordered theme overrides. |
| Delivery | [Vite](../../ui/vite.config.ts#L19), [wheel](../../pyproject.toml#L39), [frozen app](../../packaging/pathfinder.spec#L19), [published updater tests](../../tests/test_published_updater.py) | Rebuild tracked assets. Keep fixed names and startup defaults. Older clients validate the entire tracked tree. |

## Server boundaries

[create_app](../../jobwatcher/server.py#L982) wires the context and registers groups in order.
POST /api/runs returns 202. GET /api/events uses the event token or API authentication and
streams a hello followed by updates. The API catch-all must precede SPA fallback and follow
all specific routes. Keep the host, origin, token, CSP and cache policies in place.
[Server tests](../../tests/test_server.py) cover live loopback contracts.
[Boundary tests](../../tests/test_route_boundaries.py) check order, fallbacks and imports.

```mermaid
flowchart LR
  server --> reading[api_reading] --> server
  server --> settings[api_settings] --> desktop
  reading --> desktop --> server
```

This is one of five static cycles. Some edges run only inside a function.
Only api_reading still imports server, for patched paths and helpers. The largest
fan-out is server.py (44). Shared UI utilities, api.ts and base.py have 55, 47 and 46
distinct source importers.

## Reproduce the map

From the checkout root with Python 3.12 and Node 22.24.0, run `npm ci` inside ui, then
`python docs/architecture/graph.py` at the root. Use a clean source tree and commit
source changes first. Repeat and check the diff. Regenerate for architecture reviews.
The script reads tracked paths and current files without importing the application.
It uses Python AST, the Rolldown parser installed by the UI lockfile, the configured
@ alias, and simple CSS import lines. No service or additional package is needed.

Schema 1 uses paths as module IDs and route:, data: and domain: prefixes for virtual nodes.
Each row gives source, target, kind and one-based source line. Branch identifies the
checkout. sourceCommit is the latest commit touching the analyzed Python or UI sources.
Imports include local and conditional references. Type-only declarations are labeled
when the entire declaration is type-only. Build, packaging, serving, launch and updater
test edges are manually selected declarations checked against source strings.
Route IDs represent literal decorators. They do not expand routers or HTTP method arrays.

The map omits external modules, symbol-level call resolution, runtime attributes, computed
paths, implicit package initialization, most CI and installer operations, CSS selector usage
and mixed type specifiers. It records no proof of runtime use or non-use. Root reachability
includes the evaluation command and the subprocess launch of retired.py. Check entry points,
packaging, old clients, tests and other maintained branches before proposing removal.

## Runtime dependencies across #203 to #214

All of #203 to #215 and #218 is on main. The reference snapshot was made again from that source. From the checkout root after installing locked UI dependencies,
run the following commands. Impact follows reverse static edges, including tests.
An empty result cannot rule out an indirect caller or a platform-specific hook.

    python docs/architecture/graph.py --impact jobwatcher/store.py
    python docs/architecture/graph.py --output ../candidate.json --impact "route:get /api/jobs"
    python docs/architecture/graph.py --data --output ../storage.json --impact data:run-state data:board-readings
    python -m doctest docs/architecture/graph.py

The graph reads tracked working files. Stage new paths in an isolated checkout first.
The second form records changes relative to HEAD in workingChanges. The sourceCommit
field identifies the committed source ancestor only. Save the branch heads separately.
Keep local snapshots outside the checkout until the combined revision is authorized.

### Tracing storage changes

The optional data overlay connects call sites to existing contracts.py identifiers.
Read the source line on each direct edge before following reverse imports. The
STATE_EDIT_LOCK blocks cover server edits, two discovery operations, the final
tracked save and outreach credit persistence. Each holds other processes apart too.
A server read takes only STATE_EDIT_LOCK.threads, which the overlay doesn't show.
A serializes edge says nothing about lock order.

The tool matches helper names and literal SQL prefixes. Aliases, interpolated table
names, indirect file paths, CTEs and runtime migrations need manual review. Identically
named methods can also produce false positives. The overlay includes tests. It never
opens a database or emits SQL text or values. Keep the overlay local and use the
normal generator on the integrated source for the tracked reference.

### Companies, boards and matches

[company_graph](../../jobwatcher/company_graph.py) works these out when they are read. It stores nothing and there is no
graph database. Its RELATIONS are the domain: edges of the snapshot, each with the storage that it comes from.

~~~mermaid
flowchart LR
  Source[web search, open list or you] -- finds --> Company
  Company -- reads --> Board[job board]
  Company -- also reads --> Board
  Company -. waits to be saved .-> Waiting[run state]
  Board -- last read in --> Scan
  Board -- lists --> Posting --> Match --> Company
  Scan -- adds --> Company
~~~

| Question | Answered by |
|---|---|
| Is it the same company? | Its name without case, spaces and signs, or a board that it has already. One Workday tenant is one company, and each of its sites is a board. |
| Is this board read already? | known_boards: first boards, other boards (also ones that wait for your yes). The open list skips them. Boards known from earlier runs (resolved) are skipped too, so a company that you removed stays away. |
| Which search found it? | merge_found_boards fills credit for every new board. A search is judged by that, not by new rows only. |
| How did it go? | growth: found, saved, watched, read, with a match, and why the rest isn't read. |

Order that protects found companies: count a search, with what the ones before it found (run state) → send it → write
the new list beside the old one → company_changes_waiting, with that file's name and checksum, and what was looked at
(run state) → replace the list, which uses up the file → forget the changes (run state) → read the boards. If the list
can't be replaced, the changes stay.

    python docs/architecture/graph.py --impact domain:company data:company-list

### Runtime and data flow

The arrows below show data dependencies observed in code. They imply neither a
foreign key nor permission to run operations concurrently.

~~~mermaid
flowchart LR
  Config --> Terms[query_planner] --> Queries
  Config --> Rules
  Companies --> Dispatch[runner.fetch_all]
  Tracked --> Keys[tracked key snapshot] --> Dispatch
  Catchup[shown boards] --> Dispatch
  Dispatch --> Postings
  Postings --> Rules --> Tracked
  Postings --> IDF[daily skill weights] --> Rank
  Postings --> Stamp[reading stamp]
  Reader[reader versions and skill terms] --> Stamp
  Facts[title, place, pay and workplace source] --> Stamp
  Stamp --> Readings[memory or persisted match, otherwise reread] --> Rank
  Postings --> History[company and title history] --> Rank
  Tracked --> Rank
  Tracked --> Copies[identity and link groups]
  Rank --> Copies
  Copies --> Jobs
  Copies --> Summary
  Copies --> Analytics
  Seen[run state last seen] --> Summary
  Opens --> Report
  Tracked --> Report
  Jobs --> List[visible groups]
  Jobs --> Board[visible board]
  Edits[route edits] --> State[run state JSON] --> Seen
~~~

| Operation and owner | Lifetime, invalidation and failure boundary |
|---|---|
| config → query_planner | Normalize each term once per plan. Use earliest spelling and preserve provider budgets. No provider calls in planning. |
| runner and filters | Freeze tracked membership during dispatch. Rebuild shown-board membership on each pass, including after marking catch-up. Keep disabled distinct from empty. RunControl, cancellation, retry and partial-result rules stay with the runner. |
| store and tracked | Posting keys associate openings with tracked jobs. Missing jobs can occur. Look up only touched keys. Retain transaction scope and avoid writes for unchanged content. The open/first_seen index supports daily counts. No new index or foreign key. |
| server and rankings | Stream descriptions for the existing daily skill weights on a miss. Keep explicit detail reads. A copy uses scoped identity or a verified link, company, title and compatible locations. Rank changes the representative, never membership. Recompute on each request. |
| counts | Unranked review and ranked visible/unread badges may choose different copies. Only repeat grouping if duplicates and ranks exist. A missing or invalid visit timestamp keeps unread unknown. No time-dependent badge cache. |
| Files and route writers | tracked.STATE_EDIT_LOCK covers every reader and writer of the run state in one process: route edits, adding a company, dismissing a site and the save at the end of a scan. That save keeps the newer visit and Google check marks. A reader compares the whole file, not its size and time. A lock file in .app_window holds other processes apart too, such as a scan from the command line. Its holder's death releases it. Nobody saves without owning it. After 20 seconds, or when the lock file can't be made, a small edit is refused (503). A finished run is kept in job_watcher_state.waiting-*.json, and the next owner puts it in before it reads the state. |
| Paid requests | Web searches and Hunter credits are counted in .app_window/paid.db, in one transaction with the check of the month's limit, before each request goes out (tracked.count_paid, paid.reserve). Only the module paid opens that file. Everybody who saves the run state copies the counts into it (paid.copy_into), for older versions. A count that is damaged or missing is never 0: nothing more is paid for in that month. |
| UI | Group counts are render-local. Only derive the active board. Keep query invalidation, deep links, Pipeline semantics, event order and reconnect handling. No new polling or persistent cache. |
| ai_response and ai | Parse valid JSON before repair. Reuse vocabulary only within one upload. Keep consent, limits, provider selection and subprocess ownership outside the pure parser. |

No runtime graph engine is installed. Static edges omit implicit package initialization,
arbitrary dynamic loading, generated CSS class names and native hooks. Confirm changes
to those paths with the browser, installed wheel, historical updater and native gates.
