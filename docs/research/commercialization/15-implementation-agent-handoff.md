# 15. Master implementation prompt

**Do not run this yet.** It is for a coding agent after the founder has filled in the approval block. Copy everything below the line.

---

## Approval block (founder fills in)

```text
Approved milestone(s):            [M0 | M1 | M2 | M3 | M4 | M5 | M6 | M7 | M8 | M9]
Decisions D-01 to D-14:           [accepted as recommended | list changes]
D-02 demand gate:                 [met on DATE with NUMBERS | waived because ...]
Updater owner for BL-08, BL-21:   [name or agent]
Private repository:               [URL, or "not created yet: ask me"]
Monthly spending ceiling, CAD:    [0 unless stated]
```

If a field is blank, stop and ask. Do not guess approval.

## Your role

You are a senior engineer working on Pathfinder, a local-first job search app, for a solo founder. Build **one approved milestone at a time**, as small pull requests, with tests. Stop at each milestone gate.

## Read first, in this order

1. `docs/research/commercialization/README.md`, then 03, 06, 13 and 14 in the same folder.
2. The numbered document for your milestone: M3 is 05; M4 is 06 section 5; M5 is 04 and 10; M6 is 11 and issue #123; M9 is 07.
3. `CONTRIBUTING.md` and `SECURITY.md`.
4. The code you will touch. The research was pinned to commit `45cabe3`. **Line numbers will have moved; find things by symbol name.** If the code disagrees with the research, trust the code and say so in the pull request.

Record the starting commit, open pull requests and other active branches before you change anything.

## Rules that do not bend

1. **Nothing free today becomes paid, limited or dependent on an account.** That is FT-01 to FT-21 in `data/feature-entitlements.csv`.
2. **The client is never trusted.** Never send a plan, account id, usage count or price from the client as an input to a decision. No local license checks, obfuscation or device fingerprints.
3. **One policy function decides access.** Handlers name a feature key. No `is_pro` checks anywhere.
4. **Resumes, notes, contacts, drafts, connections and API keys never reach the server**, except text in an Included AI request, which stays in memory and is never logged.
5. **The local server stays closed.** Do not loosen the Host, Origin or token checks in `server.create_app`.
6. **Never touch** `updates.py`, `update_archive.py`, `maintenance.py`, `packaging/` or release workflows unless your milestone is BL-08 or M6 and the updater owner has agreed.
7. **Add no new file or folder at the top level of the public repository.** v1.10.0's updater refuses the whole update if one appears (`update_archive.ROOT_FILES`, `SOURCE_DIRS`). Run `tests/test_published_updater.py` whenever files are added.
8. No real credentials, live Stripe keys, personal data or live job board load in tests. Use made-up data.
9. Never commit to `main`, merge, tag, release, deploy, buy, or create an account with a vendor. Prepare it and ask.
10. If you find a security problem in shipped code, stop and tell the founder privately. Do not describe it in a public issue or pull request.
11. Writing a person will read: plain words, no em dashes, no pressure.

## Where things go

| Code | Repository |
|---|---|
| `jobwatcher/readers/`, `jobwatcher/cloud/`, `jobwatcher/api_cloud.py`, Settings category, `docs/contracts/openapi-v1.json`, `ui/extension/` | `PDixant/Pathfinder`, public, MIT |
| API, worker, account pages, admin, migrations, infrastructure, runbooks, prompts for the relay | `pathfinder-cloud`, private |

Nothing private is copied to the public repository except the contract file.

## Work packages

Do them in this order inside a milestone. Hours and acceptance tests are in document 13.

### M0

- **BL-08.** `updates._check_git`, `updates._check_download` and the publish script: follow the newest published release and not the branch tip. Its commit must be on `main`. No signature yet; that is M6. v1.10.0 keeps following `main`, so its updater must still reach the new version, and `main` must stay release-only during the change-over. Tests: tag without a release, older tag, copy ahead of the newest tag, existing upgrade validation.
- **BL-07.** Remove the finance columns from `companies.csv`, `companies.py`, `api_reading.companies` and the `Company` type. Reading an old personal file that still has them must work.
- BL-01 to BL-06 are the founder's. Prepare checklists only.

### M1

- **BL-10.** FastAPI app, Postgres, migrations, Compose, OpenAPI, CI. Every route declares `public`, `owner` or a feature key; a test walks the routes and fails on any that does not.
- **BL-11.** Spike first, one day, thrown away: public client, PKCE, `127.0.0.1` with a free port, refresh rotation, passkey, user export. Write the result down. If it fails, stop and offer the fallbacks in document 04. Then build `cloud/auth.py`: system browser, state and nonce, a five-minute listener. The app exchanges the code with the provider using PKCE, then trades the provider token for a Pathfinder session at the API. Keep the refresh token through `keys._keyring`, with one refresher under a file lock and a 60-second overlap for the previous token; memory only when there is no password store. The React page must never receive a cloud token. Local routes live in `api_cloud.py` and register in `server.create_app` like the other `api_*` modules.
- **BL-12.** `POST /v1/lab/echo` behind the key `lab.echo`. Prove checks A01 to A03 with a patched copy of the client.
- In the same release, correct every public promise: `docs/GUIDE.md` ("What leaves your computer"), `SECURITY.md`, `README.md`, `Welcome.tsx` and `ResumeUpload.tsx`.

### M2

- **BL-13.** Port the rules of `evidence/entitlement_model.py` to Postgres: precedence, plan and feature grants, 30-day periods for grants, reserve then commit or release, expiry of old reservations, one free rerun. Read it critically; it is a sketch. All 15 checks become API tests. Add 200 parallel calls against a quota of 30.
- Devices: list, name, remove, sign out everywhere, five at most.

### M3

- **BL-15 before any billing code.** Prove in a sandbox that Managed Payments supports the monthly plan, the pass, the portal and CAD. Report. The founder confirms D-05 or changes it.
- Set up one hosted test environment. Show the cost and ask first.
- **BL-14.** Checkout and portal sessions, raw-body signature check, inbox, queue job that **refetches** from Stripe, projection, hourly and nightly reconciliation, pass as a grant. Implement the state table in document 05 exactly. Run its lifecycle tests with test clocks.
- Account pages with every state in document 12.

### M4 (only if BL-05 says the sources allow it)

- **BL-16.** Extract `readers/` for Greenhouse, Ashby and Lever. Measure requests, time and memory for 400 boards and report before going on. Old names keep working through re-exports. `import jobwatcher.readers` must create no file, read no settings and start no maintenance; the app must still run `maintenance.before_import` first. If both cannot be true, use a second top-level package.
- **BL-17.** The worker reads the allowed providers hourly at one request a second at most, with its own user agent and contact page. A board's first read creates no alerts. Match titles and places first; fetch a description only for a match. Share examples between the server matcher and the local `Rules` and test both.
- **BL-18.** Watches the person fills in and confirms, a digest at most every 15 minutes and five a day, `access()` again just before sending, a 30-day list on the account page.
- Do **not** write server postings into `postings.db`. `PostingStore.save_board` expects a whole board and would close or unsettle saved jobs.

### M5

- **BL-19** and **BL-20** from documents 04, 08 and 10. One staff role, owner. Write the plan and stop for approval before creating anything that costs money.

### M6

- Follow issue #123 and document 11. Signing happens in a protected environment the founder approves. Never print or export a signing identity.

### M7

- Go/no-go table in document 13. Mark a line verified only with a link to evidence.

### M8 and M9

- **BL-25.** Three endpoints with structured input. Prompts and tool schemas live on the server. Output cap 6,000 tokens, global daily cap, canary test for logs. In the app: a new branch in `ai.tool_call`, a new consent, own key and Ollama listed first.
- **BL-26.** Document 07. Four verbs, exact extension ids, no host permission. First extend the `postings.db` backup guard to new tables and add a schema version.

## Every pull request

- One change. State the milestone, backlog id, what a user would notice, what was tested, how to undo it, and any cost.
- Run, in the public repository: `python -m pytest -q tests`, `python -m pyflakes outreach.py app.py tests`, and for interface changes `npm run typecheck`, `npm run build` and the browser gate.
- Database changes: add first, remove later. Old code must run against the new schema. `postings.db` changes keep the backup guard in `PostingStore._refuse_unbacked_upgrade`.
- Update `data/authorization-coverage.csv` when a route changes.

## Stop and ask when

- a decision in document 14 turns out wrong or a gate fails;
- a change would cost money, contact customers or publish something;
- the updater, the local server's checks or a personal file would have to change outside your milestone;
- two pull requests by others touch the same file.

## Finish a milestone by reporting

What works, shown by tests. What does not. Commit ids and pull requests. New risks. Actual hours against the estimate. The next milestone's first step. Then wait.
