# 06. Target architecture and repository

## 1. Options scored

Scores run 1 (poor) to 5 (good) and are the author's judgment.

| Criterion | Weight | A. Small control plane, local app unchanged | B. Local app, one modular service, one worker | C. Several services | D. Hosted only |
|---|---|---|---|---|---|
| Enforceable paid value | 15 | 2 | 5 | 5 | 5 |
| Privacy | 15 | 5 | 4 | 4 | 1 |
| Startup cost | 12 | 5 | 4 | 2 | 2 |
| Work for one developer | 15 | 5 | 4 | 1 | 1 |
| Simple to run | 12 | 5 | 4 | 1 | 2 |
| Reliability for users | 8 | 5 | 5 | 3 | 2 |
| Portability | 6 | 4 | 4 | 3 | 3 |
| Scaling | 5 | 3 | 4 | 5 | 4 |
| Low migration risk | 7 | 5 | 4 | 2 | 1 |
| Room to extend | 5 | 3 | 5 | 5 | 4 |
| **Weighted total of 5** | 100 | **4.29** | **4.28** | **2.92** | **2.34** |

A and B are tied within rounding, so the score alone does not decide. Counting enforcement for nothing puts A well ahead (4.69 to 4.15). Doubling the weight of scaling puts B ahead (4.27 to 4.23). C and D lose in every case tried. The deciding point is outside the matrix: A alone has nothing to sell, so it is a stage and not a destination.

**Launch (ADR-03):** A's footprint with B's shape. One Python code base, two processes (API and worker), one database. **Target:** the same, with modules split out only when a trigger in section 6 fires.

**Why not hosted only:** it would put resumes and job histories on a server, end the promise that brought current users, turn every scan into a hosting cost, and move careers-site reading into a central crawler (F-15). A read-only web view could come later if people ask for sync.

## 2. Why Python

The board readers, the text wrapper for AI and the address checks already exist in Python and have tests. A serverless JavaScript platform would be cheaper per request (S-13) but would mean rewriting and re-testing the readers. One language also means one person can hold the whole system in mind.

## 3. The recommended system

```mermaid
flowchart TB
  subgraph Device["User's computer: free, local, works alone"]
    APP["Pathfinder desktop (MIT)"] --- LDB[(postings.db)]
    APP --- KC[(OS password store)]
    EXT[Browser extension, M9] -->|native messaging| APP
  end
  subgraph Edge[Cloudflare]
    DNS[DNS, TLS, rate limits]
    SITE[Marketing pages, static]
    GATE[Access gate for admin]
  end
  subgraph Host["Render, one region"]
    API["API and account pages<br/>identity, entitlements, billing, relay, admin"]
    WRK["Worker<br/>board reader, matching, alerts, reconcile, purge"]
    PG[(Postgres: accounts, grants, ledger, inbox, queue, watches, postings)]
  end
  APP -->|token: plan status, watches, AI| DNS --> API
  GATE --> API
  API --> PG
  WRK --> PG
  WRK -->|documented public APIs| BOARDS((Greenhouse, Ashby, Lever))
  WRK -->|digest| MAIL((Email, ntfy))
  API --> IDP((WorkOS AuthKit))
  API <--> STRIPE((Stripe Managed Payments))
  API --> LLM((AI provider, from M8))
```

### MVP and target compared

| | MVP (first payment) | Target (if it grows) |
|---|---|---|
| Processes | API with account and admin pages, worker | Same, plus a separate board-reading worker |
| Database | One Postgres, one schema | Postings moved to their own database if they crowd accounts |
| Queue | A Postgres table with `FOR UPDATE SKIP LOCKED` | Same until the trigger fires |
| Clients | Desktop | Desktop, extension, read-only web |
| Regions | One | One, with a tested restore elsewhere |

### Network view

```mermaid
flowchart LR
  I((Internet)) -->|443| CF[Cloudflare]
  CF -->|443, origin accepts Cloudflare only| API
  S((Stripe)) -->|443, signed| CF
  API -->|private network| PG[(Postgres, no public access)]
  WRK[Worker, no inbound port] -->|private network| PG
  WRK -->|443, provider hosts only| OUT((Job boards))
```

Everything, Stripe included, comes through Cloudflare. The API refuses unknown host names and any request without a secret header that Cloudflare adds, because the host also gives each service a public default address.

## 4. Modules and ownership

| Module | Owns | May call | Stays local? |
|---|---|---|---|
| `identity` | accounts, subject mapping, sessions, devices | provider adapter | no |
| `entitlements` | plan table, grants, `access()` | `billing` projection, read only | no |
| `billing` | customers, subscriptions, inbox | Stripe | no |
| `usage` | ledger | `entitlements` | no |
| `boards` | sources, postings | reader core | no |
| `alerts` | watches, matches, deliveries | `boards`, `entitlements` | no |
| `relay` (M8) | nothing stored | `usage`, AI provider | no |
| `admin` | staff roles, audit | service functions of the others, never their tables | no |
| Search rules, ranking, tracker, outreach, export | local tables | none | **yes, always** |
| Releases | GitHub releases | none | public repository |

Rule: a module reads and writes only its own tables. Others call its functions. An import check in CI enforces it. That keeps later extraction possible without pretending to have services now.

### Service cards

| | API | Worker |
|---|---|---|
| Runtime | Python 3.12, FastAPI, 1 instance | Same image, different command |
| In | HTTPS from clients, Stripe | Queue rows, timers |
| Out | Postgres, Stripe, identity, AI | Postgres, job boards, email, ntfy |
| Auth | Session, Stripe signature, staff session | Its own database role |
| If it fails | No sign-in, purchases or Included AI; local app unaffected | Alerts are late, then catch up |
| Target | 99.5% a month | Boards read within 90 minutes, 95% of the time (unproven until BL-16 measures it) |
| Cost at launch | US$7 a month | US$7 a month |

## 5. How Cloud Watch works

1. The person creates a watch: titles, places and optional words. The screen lists exactly what will be stored on the server. Nothing is copied from Search setup without that step.
2. Every 60 minutes, spread out, the worker reads each listed board through the shared reader core, at one request a second per provider at most.
3. A posting is new if the server had read that board before and had not seen it. The first read of a board never causes alerts.
4. Titles and places are matched first. Only matches need the full description, so the server does not fetch every job page. Greenhouse lists come without descriptions, which makes this matter.
5. The worker checks `access()` again and sends a digest: at most one message every 15 minutes and five a day, by email or ntfy, with the employer's own link.
6. Matches from the last 30 days are listed on the account page.
7. When the app next opens, its ordinary free scan picks up whatever is still open. The server writes nothing into the local database.

The matcher is a small shared version of the title and place rules in `jobwatcher/filters.py:130 (Rules)`, with tests that compare both on the same examples. It will not cover every local setting, and the screen says so.

**Left out on purpose:** downloading a server feed into the app (FT-22). An earlier draft had it. The second review showed that it would close or unsettle jobs already saved (`jobwatcher/store.py:231-239 (mark_unverified)`), hide or invent "new" jobs because first reads are treated differently (`jobwatcher/runner.py:513-514 (known_boards)`), and mostly repeat what the free scan does. If it ever returns, it needs its own merge function with explicit closures.

## 6. When to split something out

| Trigger, sustained for two weeks | Action |
|---|---|
| Board reads finish later than 90 minutes | Second worker for reading only |
| Postings take more than 60% of database storage or time | Postings get their own database |
| Queue wait over 5 minutes at the 95th percentile | Separate alert worker, then a managed queue |
| AI relay holds more than half of API connections | Relay as its own process |
| A customer needs data kept in Canada | Move to a Canadian region (fallback stack in [09](09-cloud-cost-and-unit-economics.md)) |
| A second developer who only works on one part | Consider a separate deploy, not a separate repository |

Kafka, Kubernetes, Redis, GraphQL and event sourcing are not needed for anything in this plan.

## 7. Repositories

| | One repository | Public client, private service | One per part |
|---|---|---|---|
| Leak risk for private code | High: one wrong setting | Low | Low |
| Contract drift | Low | Medium, solved by a published contract | High |
| Fit with the MIT client | Poor | **Good (ADR-15)** | Good |
| Upkeep | Low | Low | High |

```text
PDixant/Pathfinder                     public, MIT, stays where it is
  jobwatcher/                          unchanged app
  jobwatcher/readers/                  NEW import-safe reader core (BL-16)
  jobwatcher/cloud/                    NEW small client: auth, client, plan display
  jobwatcher/api_cloud.py              NEW local routes /api/cloud/*
  ui/extension/                        NEW in M9
  docs/contracts/openapi-v1.json       NEW copy of the public contract

pathfinder-cloud                       private, proprietary
  app/{identity,entitlements,billing,usage,boards,alerts,relay,admin}/
  app/web/  admin-web/                 account and admin pages
  migrations/  tests/  infra/  docs/runbooks/
```

**Hard rule:** no new file or folder at the top of the public repository. The updater in v1.10.0 refuses an update that contains one (F-21), so every existing user would be stuck. This was checked by running that version's own rule on the paths above.

The private service installs the public reader core from a pinned tag, as any MIT user could. Nothing flows the other way except the contract file. Private build logs, source maps and images never go to the public repository. The two repositories never share Actions secrets.

### Extraction order, by file

| Step | Public repository change | Source today | Risk control |
|---|---|---|---|
| 1 | `readers/http.py`: session, limiter, JSON helpers with no module-level folder | `jobwatcher/base.py:161 (session)`, `jobwatcher/base.py:329 (HostLimiter)`, `jobwatcher/base.py:397 (_request)` | `base.py` re-exports the old names |
| 2 | `readers/safeweb.py` | `jobwatcher/safeweb.py` | Move with a re-export; same tests |
| 3 | `readers/boards.py`: Greenhouse, Ashby, Lever first | `jobwatcher/boards.py:56 (fetch_greenhouse)`, `jobwatcher/boards.py:93 (fetch_ashby)`, `jobwatcher/boards.py:162 (fetch_lever)` | Adapter contract tests unchanged |
| 4 | `readers/dates.py`, posting facts and the parts of settings, cancel and scan context the readers use | `jobwatcher/acquisition.py`, `jobwatcher/evidence.py`, `jobwatcher/base.py:486 (scan_recent)` | Passed in as arguments, not globals |
| 5 | Lazy package start so `import jobwatcher.readers` skips maintenance and the star imports | `jobwatcher/__init__.py:6 (before_import)` | Test: importing it touches no file |
| 6 | `cloud/` client and `api_cloud.py` | new | Feature off by default; no request without sign-in |

Step 5 is the delicate one: `maintenance.before_import` must still run first for the app. If it cannot be done safely, publish the readers as a second top-level package in the same repository.

Old releases keep working for good because nothing they call is removed. Only versions with cloud code ever contact the service.

```mermaid
flowchart LR
  M0[M0 clear and validate] --> M1[M1 contract and identity]
  M1 --> M2[M2 entitlements] --> M3[M3 billing, test mode]
  M0 --> X[Reader core] --> M4[M4 Cloud Watch]
  M2 --> M4
  M3 --> M5[M5 deploy, admin]
  M4 --> M7[M7 beta, payments]
  M5 --> M7
  M0 --> M6[M6 signed apps] --> M7
  M7 --> M8[M8 Included AI] & M9[M9 extension]
  M6 --> M9
```

## 8. Contracts

The API's OpenAPI file is the source of truth. CI in the private repository fails on a breaking change; a release copies the file to `docs/contracts/`; the public client has a contract test against it. The client is about six calls, so write it by hand on the existing `requests` dependency. A code generator would add more than it saves.

Internal events are rows in the queue table: `stripe.sync`, `boards.read`, `alert.match`, `alert.send`, `privacy.purge`. Each has an idempotency key, a try count, a next-try time, and a dead state after eight tries. A row is written in the same transaction as the change that caused it, which is all the outbox this needs.
