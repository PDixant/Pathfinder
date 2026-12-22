# 01. Current state audit

Baseline: `PDixant/Pathfinder`, branch `main`, commit `45cabe3bd5e0079cfb82f0d280e88fd782f660aa` (2026-12-22), version 1.10.0. Everything below was read from that commit. No scan was run, no personal data folder was opened and no key was read.

Labels: **Observed** means the cited line shows it. **Inferred** means it follows from several observed facts. **Proposed** means it does not exist.

## 1. What Pathfinder is today

A single-user Python desktop app. A FastAPI server listens on `127.0.0.1`, a React interface runs in a pywebview window, and everything a person saves lives in local files. There is no Pathfinder server, account or payment code of any kind. The [guide says so in public](../../GUIDE.md#what-leaves-your-computer), at `docs/GUIDE.md:291`.

| Part | Size or fact | Evidence |
|---|---|---|
| Core package | about 60 Python modules | `jobwatcher/` |
| Local API | 121 routes, one token (live events use a second one) | [authorization-coverage.csv](data/authorization-coverage.csv) |
| Interface | React 19, Tailwind 4, Vite 8, committed as built files | `ui/package.json:1`, `jobwatcher/ui_dist/` |
| Board readers | 10 providers with a public list, plus careers sites and about 16 employer systems | `jobwatcher/boards.py:752 (FETCHERS)`, `jobwatcher/systems.py:1` |
| Shipped company list | 974 companies; 298 are plain careers sites | `companies.csv:1` |
| Tests | about 45 files, Ubuntu, Windows and macOS in CI | `tests/`, `.github/workflows/tests.yml:1` |
| Distribution | source releases only; Windows files are built as unpublished candidates | `.github/workflows/release.yml:1`, `.github/workflows/windows-candidates.yml:1` |

### Concurrent work seen (not touched)

| PR | Subject | Overlap with this plan |
|---|---|---|
| #111 | Job pipeline recall foundations | `boards`, `store`, `runner`: land before BL-16 extracts the reader core |
| #128 (draft) | Data visualization system | `Analytics.tsx`, `Pipeline.tsx`: none |
| #129 (draft) | Ujas theme | design docs and one stylesheet: none |
| #131 | Jobs table layout | `Matches.tsx`, built files: land before any new Jobs element |
| Issue #123 | Verified in-place updates for packaged Windows | becomes milestone M6; its plan is adopted, not replaced |

## 2. System context (C4 level 1)

```mermaid
flowchart LR
  P([Job seeker]) --> PF[Pathfinder on their computer]
  PF -->|public listings| ATS[Greenhouse, Ashby, Lever, Workday and others]
  PF -->|robots.txt respected| SITES[Company careers sites]
  PF -->|update check, open company list| GH[GitHub]
  PF -.->|user key: search phrases| SEARCH[Serper, Brave or SerpApi]
  PF -.->|user key: resume, posting, notes| AI[Anthropic, Gemini, OpenAI or Ollama]
  PF -.->|user key: company, addresses| HUNTER[Hunter]
  PF -.->|app password: drafts| GMAIL[Gmail IMAP]
  PF -.->|topic: company, title, region, link| NTFY[ntfy]
```

Solid lines happen by default. Dotted lines need a key or setting first.

## 3. Containers (C4 level 2)

```mermaid
flowchart TB
  subgraph PC["Trust boundary: the user's OS account"]
    WIN[pywebview window or browser] -->|X-Token on a random loopback port| API[FastAPI and Uvicorn]
    API --> RUN[Runs thread]
    SCH[Scheduler thread] --> RUN
    CLI[pathfinder run or outreach] --> CORE
    RUN --> CORE[runner, boards, filters, ranking]
    CORE -->|run lock| DB[(postings.db, SQLite WAL)]
    API --> DB
    CORE --> XLS[job_tracker.xlsx copy]
    API --> CFG[my_settings.toml, my_companies.csv, resume files]
    API --> KEYS[(OS password store)]
    TRAY[Tray or menu bar] --> RUN
    MNT[maintenance, before import] --> DB
  end
  CORE --> NET[safeweb: public addresses only]
  NET --> WWW((Internet))
```

| Boundary | Protection today | Evidence |
|---|---|---|
| Web page to local API | loopback bind, Host allowlist, Origin check, constant-time token check, CSP | `jobwatcher/server.py:979-1004 (guard)`, `jobwatcher/server.py:60 (_allowed_origin)` |
| Live events | separate token, because EventSource cannot send headers | `jobwatcher/server.py:979-1004 (events_token)` |
| Second launch to first | port and tokens in a private file | `jobwatcher/desktop.py:129 (running_instance)`, `jobwatcher/keys.py:239 (write_private)` |
| Careers page to private network | address checked before sending, on redirects and after connecting | `jobwatcher/safeweb.py:85 (address_problem)`, `jobwatcher/safeweb.py:156 (PublicOnlyAdapter)` |
| Posting text to AI | wrapped as untrusted, fixed tool schema, LaTeX checked | `jobwatcher/ai.py:139 (posting_block)`, `jobwatcher/ai.py:1275 (unsafe_tex)` |
| Keys to logs | registered secrets are redacted | `jobwatcher/base.py:739 (redact)` |

Ports: a free loopback port per launch, or 8765 with `--dev`; Vite uses 5173 in development only.

## 4. Key components (C4 level 3) and dependency direction

```mermaid
flowchart LR
  base --> config --> boards --> website --> companies --> store --> filters --> discovery --> tracker --> tracked --> runner
  runner --> server
  server --> api_reading & api_settings & api_runs & api_outreach & api_system & api_telemetry & api_ui
  ai --> api_reading
  outreach_app --> api_outreach
  updates --> api_system
  maintenance --> init["jobwatcher/__init__.py"]
```

Arrows read "is used by". Two facts matter for hosting:

1. Importing any `jobwatcher` module runs maintenance first (`jobwatcher/__init__.py:6 (before_import)`) and then star-imports the whole app.
2. `base.py` picks a data folder at import time (`jobwatcher/base.py:105 (BASE)`) and holds process-wide limiter and cancel state (`jobwatcher/base.py:329 (HostLimiter)`).

So the readers cannot be reused on a server by importing the package as it is. That extraction is real work (BL-16), not a detail.

## 5. Start, build and update by system

| | Windows | macOS | Linux |
|---|---|---|---|
| Install | `Install Pathfinder.bat` runs `install/install.py`, makes `.venv`, shortcuts through `pythonw` and `app.py` | `install.sh`, app bundle shortcut | `install.sh`, desktop entry |
| Start | `app.py`, then `jobwatcher/desktop.py:196 (open_app)` | same | same |
| Update, git copy | fast-forward to the reviewed commit on `main` | same | same |
| Update, ZIP copy | commit ZIP checked against its Git tree, journaled replace | same | same |
| Update, packaged | refused on purpose until artifacts can be verified | no package exists | no package exists |
| Build a package | PyInstaller then Inno Setup | not built | not built |

Update evidence: `jobwatcher/updates.py:71 (kind)`, `jobwatcher/updates.py:217 (_check_download)`, `jobwatcher/updates.py:359 (apply)`.

## 6. Data flows

```mermaid
flowchart LR
  subgraph Local
    R[Resume, about-me] --> FIT[ai.fit or ai.tailor]
    POST[(postings)] --> RULES[filters.Rules] --> JOBS[(jobs: decisions, notes)]
    JOBS --> XLSX[Excel copy]
    JOBS --> STATS[Stats]
    EV[(telemetry_events)] --> STATS
  end
  BOARDS((Job boards)) --> POST
  FIT -->|consent, user key| PROVIDER((AI provider))
  JOBS -->|company, title, link| NT((ntfy))
  LOG[job_watcher.log, redacted] -->|only if the user submits it| ISSUE((GitHub issue))
```

There is no sync. The full classification, with where each item may go in future, is in [data-classification.csv](data/data-classification.csv).

SQLite tables: `postings`, `posting_alias`, `inventory_revision` (`jobwatcher/store.py:11-24 (postings)`); `jobs`, `meta`, `company_edits`, `runs`, `drafts`, `my_contacts`, `my_websites`, `readings`, `opens` (`jobwatcher/tracked.py:39-58 (opens)`); `connections` (`jobwatcher/referrals.py:15 (connections)`); three telemetry tables (`jobwatcher/telemetry.py:114 (ensure_schema)`).

## 7. Representative paths, end to end

| Path | Main steps | Other ways in | Side effects |
|---|---|---|---|
| Scan | `POST /api/runs` to `Runs.start` to `run_once` to `fetch_all` to `save_board` to `find_new_matches` | scheduler, tray, CLI `run`, `--loop` | requests to boards, Excel rewrite, ntfy, optional AI and Hunter |
| Refresh company lists | `openlists.explore`, `discovery.run_search` | Companies screen, CLI `--search`, `--import` | search credits, edits to `my_companies.csv` |
| Update an application | `PATCH /api/jobs` to `tracked.edit_job` | Excel edits until the app is first opened | event log, follow-up dates |
| Stats | `GET /api/analytics` and `/api/telemetry/usage` | none | none |
| Recruiter lookup | `POST /api/outreach/contacts` to `outreach_app.find_contacts` to Hunter | after-scan thread, CLI `outreach` | Hunter credits, cached contacts |
| AI fit | `POST /api/jobs/fit` to `ai.fit` to `ai.request_tool` to `ai.tool_call` | automatic scoring thread | provider cost, local counter |
| Notification | `alerts.new_matches` to ntfy | desktop pop-up, tray | company and title leave the computer |
| Import and export | companies import, telemetry export, Excel copy | CLI `--import` | local files |
| Update | `POST /api/update/apply` to `updates.apply` to restart to `maintenance` | `git pull` by hand | program files, packages, database backup |

`ai.request_tool` and `ai.tool_call` (`jobwatcher/ai.py:1005 (request_tool)`, `jobwatcher/ai.py:978 (tool_call)`) form one clean seam where a "Pathfinder" provider can be added. There is **no** ready seam for merging a server feed: `store.save_board` (`jobwatcher/store.py:179 (save_board)`) expects one board's whole list. Rows it does not see are closed when the list is complete and marked "unverified" when it is not (`jobwatcher/store.py:231-239 (mark_unverified)`). That is one reason the first paid release does not write into the local database.

## 8. Findings

| ID | Finding | Evidence | Current behavior | Commercial impact | Security or privacy impact | Recommendation | Priority | Confidence |
|---|---|---|---|---|---|---|---|---|
| F-01 | The whole client is MIT licensed and public | `LICENSE`, `README.md:366` | Anyone may copy, change and sell it | No local feature can carry a durable paywall | none | Sell server work only (ADR-01, ADR-02) | P0 | High |
| F-02 | No human outside contributor has commits on main; 257 of 462 commits name an AI agent as author | `git shortlog -sn` | Relicensing needs no contributor consent on this evidence | Copyright in AI-written parts is unsettled law | none | Ask counsel; rely on service, brand and data, not code secrecy | P0 | Medium |
| F-03 | Third parties may have claims through employment, school or client agreements | not visible in a repository | unknown | Could block a sale or a round | none | Founder checks privately (BL-02) | P0 | Low |
| F-04 | The Utthana theme is used by permission outside the MIT license | `README.md:368`, `jobwatcher/server.py:180 (utthana)` | Shipped in a repository whose LICENSE says MIT | Permission may not cover paid products | none | Get written permission that covers a commercial product. If it is refused, removing the theme is the one exception to "nothing free is taken away", with notice and a switch to Kanso | P0 | High |
| F-05 | Every merge to `main` is offered to git and ZIP users as an update, with or without a release | `jobwatcher/updates.py:42 (BRANCH)`, `jobwatcher/updates.py:217 (_check_download)` | Trust rests on the GitHub account and TLS | One bad merge is one click away for every customer | Supply chain risk grows with paid users and cloud tokens | Follow published releases, protect `main` and tags now (BL-01, BL-08); add our own signature in M6 | P0 | High |
| F-06 | Packaged builds exist only as unsigned CI candidates | `.github/workflows/windows-candidates.yml:1`, issue #123 | Users install from source with Python | Most paying customers will not do this | Unsigned downloads train users to click past warnings | Milestone M6 | P0 | High |
| F-07 | Local API protections are strong and must not be loosened | `jobwatcher/server.py:979-1004 (guard)` | Token, Host, Origin and CSP checks | none | An extension that calls loopback directly would weaken them | Native messaging, not an open port ([07](07-browser-extension.md)) | P0 | High |
| F-08 | The AI monthly limit is a local counter | `jobwatcher/ai.py:1005-1030 (monthly_limit)` | Protects the user's wallet | Cannot meter a paid service | A modified client skips it | Server ledger for Included AI | P0 | High |
| F-09 | Reader code has import side effects | `jobwatcher/__init__.py:6 (before_import)`, `jobwatcher/base.py:105 (BASE)` | Fine on a desktop | Blocks reuse on a server | Server would run desktop maintenance | Extract an import-safe core (BL-16) | P0 | High |
| F-10 | Keys use the OS password store, with a consented file fallback | `jobwatcher/keys.py:78 (_keyring)`, `jobwatcher/keys.py:143 (save_key)` | Good | Reusable for cloud session tokens | `.env` fallback is not acceptable for session tokens | No password store: keep the session in memory only | P1 | High |
| F-11 | Public text promises no server and no account | `docs/GUIDE.md:291`, `SECURITY.md:14`, `README.md:9`, `ui/src/components/Welcome.tsx:249`, `ui/src/screens/ResumeUpload.tsx:161` | True today | Silent change would break trust | none | Reword in the same PR that ships cloud code; keep it true for people who do not sign in | P0 | High |
| F-12 | Telemetry is local, allowlisted and never uploaded | `jobwatcher/telemetry.py:29-93 (EVENT_NAMES)` | "Share weekly summary" stores a preference only | There is no usage evidence to price from | Uploading it later without fresh consent would break a promise | Ask users; do not reuse that switch | P0 | High |
| F-13 | Finance columns still ship for 173 companies after the stock checker was removed | `companies.csv:1 (market_cap_b)`, commit `547564c` | Stale numbers from a third-party source | Source terms for paid use unknown | none | Drop the columns (BL-07) | P1 | High |
| F-14 | The open company list comes from another person's repository | `jobwatcher/openlists.py:16 (LIST_URL)` | Downloaded weekly by each client | License not verified in this research; the source can vanish | A poisoned list could steer scans, limited by safeweb | Confirm license; keep a reviewed copy for the server | P1 | High |
| F-15 | About a third of shipped companies need careers-site or employer-system readers | `jobwatcher/systems.py:1`, `jobwatcher/website.py:125 (robots_allow)` | One person reads for themselves, robots.txt respected | A paid central crawler is a different legal position | More exposure to site terms | The hosted reader uses only documented public job board APIs whose terms are checked (BL-05) | P0 | High |
| F-16 | The user agent says "personal job search" | `jobwatcher/base.py:138 (USER_AGENT)` | True for a local user | False for a paid server | Misleading to site owners | The server uses its own name, a contact page and lower rates | P0 | High |
| F-17 | Comments in packaging say releases ship an installer; the workflow does not | `packaging/pathfinder.iss:3`, `packaging/pathfinder.spec:7`, `.github/workflows/release.yml:1` | Harmless but confusing | Slows the next packager | none | Correct in M6 | P2 | High |
| F-18 | Packaged and source installs keep data in different places | `jobwatcher/base.py:78 (find_home)`, `jobwatcher/maintenance.py:67 (data_dir)` | Source uses its own folder; packaged uses `%APPDATA%\JobWatcher` | A user moving to the installer would see an empty app | Risk of apparent data loss | Import step on first packaged start ([11](11-desktop-packaging-and-updates.md)) | P0 | High |
| F-19 | "Pathfinder" is a common product name | general knowledge, no search done | none | Rename after launch is expensive | none | Clearance search before spending on brand (BL-04) | P0 | Medium |
| F-20 | Postings.db upgrades are guarded by a verified backup | `jobwatcher/store.py:91 (_refuse_unbacked_upgrade)`, `jobwatcher/maintenance.py:378 (back_up_database)` | Good for the `postings` table. Other tables are created without the guard, and no schema version is stored | A new local table needs the guard extended | A downgrade has no clear message | No local schema change in the first paid release. Extend the guard and add a version before M9 adds a table | P1 | High |

### Security history checked

Past fixes are present at this commit: Amplitude sending is disabled (`jobwatcher/amplitude_client.py:1`), redirects are refused on keyed calls (`jobwatcher/keys.py:264-330 (allow_redirects)`), ntfy and Ollama destinations are validated (`jobwatcher/destinations.py:39 (service_base)`), and CI runs secret scanning and dependency audits (`.github/workflows/tests.yml:338 (gitleaks)`). GitHub shows no published security advisories. This was a design review, not a penetration test.

| ID | Finding | Evidence | Current behavior | Commercial impact | Security or privacy impact | Recommendation | Priority | Confidence |
|---|---|---|---|---|---|---|---|---|
| F-21 | v1.10.0 refuses any update that adds an unknown file or folder at the top level | `jobwatcher/update_archive.py:23-32 (ROOT_FILES)`, `jobwatcher/update_archive.py:71 (source_file)` | Protects users from strange archives | A new root folder such as `extension/` or a root `NOTICE` file would strand every existing user | none | New files go under `docs/`, `jobwatcher/`, `packaging/`, `ui/` and the other listed folders only | P0 | High |

## 9. Dependencies and licenses

Resolved on 2026-12-22 in a throwaway environment. Every Python runtime package found is MIT, BSD, Apache-2.0, PSF or MPL-2.0 (`certifi`). PyInstaller is GPL-2.0 with an exception that permits bundled apps under other licenses; confirm the exception text at packaging time. The interface packages are MIT, ISC, 0BSD, BSD and Apache-2.0, plus MPL-2.0 for the build tool `lightningcss` and OFL-1.1 for eight font packages. Nothing found forces source disclosure of a separate server.

Obligations for paid builds: ship a third-party notices file with the MIT, BSD, Apache, MPL and OFL texts; do not sell the fonts alone; keep the MIT notice. No such file ships today. It is **proposed** for M6, under `docs/` because of F-21. Windows builds also rely on the system WebView2 runtime, which was not reviewed.

## 10. What to keep, change or leave

| Code | Action |
|---|---|
| `filters.py`, `ranking.py`, `tracked.py`, `store.py`, `tracker.py`, all screens | Leave unchanged; stays free and local |
| `boards.py` readers and the parts of `base.py` they need | Extract Greenhouse, Ashby and Lever into an import-safe core used by app and server |
| `ai.py` | Adapt: one more provider branch beside `tool_call`; prompts for the relay move server-side as copies |
| `alerts.py` | Adapt the provider pattern for away alerts on the server |
| `keys.py` | Adapt: store the cloud session under a new name, no `.env` fallback |
| `systems.py`, `website.py` | Isolate: never run on the server |
| `updates.py`, `update_archive.py`, `maintenance.py` | Do not touch until M0 and M6, as their own reviewed work |
| `telemetry.py`, `amplitude_client.py` | Leave local |

## 11. Unknowns

| Unknown | How to settle it |
|---|---|
| How many people use Pathfinder each week | An honest survey link in release notes, and the M0 waitlist |
| Real match volume and AI use per person | Five to ten beta volunteers share numbers by hand |
| Live behavior of the readers | The repository's own status report says none is verified live |
| Memory, requests and time to read 400 boards on a small server | Measure in BL-16 |
