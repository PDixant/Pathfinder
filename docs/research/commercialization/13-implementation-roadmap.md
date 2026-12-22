# 13. Implementation roadmap

Hours are for one experienced developer, with coding agents doing part of the typing. They are guesses with a range. At 10 to 12 hours a week, the first real payment is about **6 to 11 months away**. The founder's time is the real budget.

## 1. Milestones

| | Goal | Needs | Hours | New monthly cost | Gate to pass |
|---|---|---|---|---|---|
| **M0** | Clear the way and test demand | nothing | 25 to 40 | C$0 | Rights clear, updates follow releases, waitlist gate met |
| **M1** | Contract, cloud skeleton, sign-in, one protected fake feature | M0 | 43 to 63 | C$0 | A patched client on a free account gets 403 |
| **M2** | Entitlements, quota, devices | M1 | 30 to 45 | C$0 | A01 to A15 pass on the real service |
| **M3** | One hosted test setup; checkout, webhooks, account pages in test mode | M2 | 45 to 65 | up to C$31 | Lifecycle table passes with test clocks |
| **M4** | Cloud Watch alerts | M2, M3 test setup, reader core | 65 to 95 | same | An alert arrives with the computer off |
| **M5** | Production, backups, admin | M3 | 40 to 60 | about C$37 | Timed restore; every admin write audited |
| **M6** | Signed Windows and macOS apps with safe updates | M0; can run beside M1 to M5 | 45 to 75 | about C$28 | Clean computers install and update; bad files refused |
| **M7** | Private beta, then real payments | M4, M5, M6 | 30 to 45 | none | Go/no-go list |
| | **Subtotal to first payment** | | **323 to 488** | | |
| **M8** | Included AI | M7 | 25 to 40 | per use | No resume text in any log or table |
| **M9** | Extension | M6, M7 | 45 to 70 | C$0 | Saves offline, no host permission |
| **M10** | Sync, cloud inbox, more sources | evidence | open | | 20% of Pro customers ask |

This differs from the brief's order in four ways: demand is tested before anything is built; update safety moves to the front; the first paid feature sends no resume; the extension waits for the signed app it depends on.

```mermaid
gantt
  title Dependency view, not a calendar (units are relative)
  dateFormat YYYY-MM-DD
  axisFormat %b
  section Gate
  M0 clear and validate :m0, 2027-01-04, 6w
  section Service
  M1 identity :m1, after m0, 5w
  M2 entitlements :m2, after m1, 4w
  M3 billing test mode :m3, after m2, 5w
  M5 deploy and admin :m5, after m3, 5w
  section Product
  Reader core :rc, after m0, 4w
  M4 Cloud Watch :m4, after m3, 8w
  section Desktop
  M6 signed apps :m6, after m0, 9w
  section Launch
  M7 beta and payments :m7, after m4, 5w
```

## 2. Workstreams

Files marked **new** do not exist. "Cloud" means the private repository.

### M0

| PR or task | Exact files | Prerequisite | Tests | Accept when | Roll back | Owner decision | Hours |
|---|---|---|---|---|---|---|---|
| BL-01 Protect `main` | repository settings | none | try a direct push from a test branch owner | refused; checks required | switch off | who can approve | 1 |
| BL-08 Updates follow published releases | `jobwatcher/updates.py:191 (_check_git)`, `jobwatcher/updates.py:217 (_check_download)`, `packaging/publish_release.py`, `.github/workflows/release.yml` | BL-01, updater owner agrees | existing `tests/test_updates.py`, `tests/test_published_updater.py`, plus a tag without a release, an older tag and a copy ahead of the newest tag | on the new version, a merge alone offers nothing; v1.10.0 copies can still reach the new version | keep `main` release-only until old copies are rare | which branch daily work uses | 12 to 18 |
| BL-02 to BL-05 Rights, name, terms | private notes | none | none | each has a dated answer | none | D-01, D-08 | 6 to 12 |
| BL-06 Demand page | outside this repository | name check | none | gate in D-02 decided first, then met or not | take the page down | D-02 | 4 to 6 |
| BL-07 Data clean-up | `companies.csv`, `jobwatcher/companies.py`, `ui/src/api.ts:264 (market_cap_b)` | none | company tests, browser gate | no finance columns | revert | none | 2 to 3 |

### M1

| PR | Exact files | Prerequisite | Tests | Accept when | Roll back | Hours |
|---|---|---|---|---|---|---|
| Cloud skeleton (BL-10) | cloud `app/`, `migrations/`, `infra/compose/`, contract file **new**, copied to public `docs/contracts/` | M0 | contract, migration up and down | Compose starts it on a clean computer | delete | 14 to 20 |
| Identity spike and sign-in (BL-11) | public `jobwatcher/cloud/{__init__,auth,client}.py`, `jobwatcher/api_cloud.py` **new**; `jobwatcher/server.py:926 (create_app)` registers routes; `jobwatcher/keys.py` gains a session entry | contract | state mismatch, wrong issuer, no password store, reuse of a refresh token, three systems | token never in the page, a file or a log | feature flag off | 22 to 32 |
| Synthetic feature (BL-12) | cloud `app/entitlements/`, `POST /v1/lab/echo` **new** | sign-in | A01 to A03, a forged local plan, two accounts | server call count stays zero for free accounts | delete route | 5 to 8 |
| Public wording | `docs/GUIDE.md:291`, `SECURITY.md:14`, `README.md:9`, `ui/src/components/Welcome.tsx:249`, `ui/src/screens/ResumeUpload.tsx:161` | same release as sign-in | copy tests | true for people with and without an account | revert | 2 to 3 |

### M2 and M3

| PR | Exact files | Tests | Accept when | Hours |
|---|---|---|---|---|
| Policy and ledger (BL-13) | cloud `app/entitlements/policy.py`, `app/usage/ledger.py` **new** | A01 to A15, property tests on precedence, 200 parallel calls on Postgres | route walk finds no unmarked route | 18 to 26 |
| Devices | cloud `app/identity/devices.py`; public Settings category in `ui/src/screens/settings/catalog.ts` and a new `account.tsx` | sixth device, sign out everywhere | removed device fails on its next call | 12 to 19 |
| Billing proof (BL-15) | sandbox only | recurring, pass, portal, CAD | written result; ADR-08 kept or changed | 4 to 6 |
| Checkout, inbox, reconcile (BL-14) | cloud `app/billing/` **new** | whole table in [05](05-stripe-billing-and-business.md) | drift repaired within one run | 26 to 38 |
| Account pages | cloud `app/web/` **new** | browser tests, keyboard, CSRF | all states in [12](12-monetization-ux.md) reachable with test data | 15 to 21 |

### M4

| PR | Exact files | Tests | Accept when | Hours |
|---|---|---|---|---|
| Reader core and measurement (BL-16) | `jobwatcher/readers/` **new**, from `jobwatcher/base.py:329 (HostLimiter)`, `jobwatcher/safeweb.py`, `jobwatcher/boards.py:56 (fetch_greenhouse)`, `jobwatcher/boards.py:93 (fetch_ashby)`, `jobwatcher/boards.py:162 (fetch_lever)`, `jobwatcher/__init__.py:6 (before_import)` | `tests/test_adapter_contracts.py`, `tests/test_module_contracts.py`, `tests/test_maintenance.py` unchanged; new import test | import touches no file; app behavior identical; requests, time and memory for 400 boards written down | 22 to 32 |
| Server board reader and matcher (BL-17) | cloud `app/boards/`, `app/alerts/match.py` **new** | first read makes no alerts; moved and closed postings; provider down; matcher agrees with `jobwatcher/filters.py:130 (Rules)` on shared examples; hostile posting text | reads recorded boards correctly twice, then 20 live boards at a gentle rate | 22 to 34 |
| Watches and alerts (BL-18) | cloud `app/alerts/` **new**; public Settings page links to it | digest window, daily limit, plan ends between match and send, delivery failure | alert within 20 minutes of being seen, with the computer off | 21 to 29 |

### M5 to M7

| PR | Files | Tests | Accept when | Hours |
|---|---|---|---|---|
| Environments (BL-19) | cloud `infra/` **new** | restore, rollback, secret rotation | restore time written down | 20 to 30 |
| Admin (BL-20) | cloud `app/admin/`, `admin-web/` **new** | list in [04](04-identity-profile-and-admin.md) | nobody but staff can tell it exists | 20 to 30 |
| Windows (BL-21) | `packaging/`, `.github/workflows/windows-candidates.yml`, `jobwatcher/updates.py:359 (apply)` | issue #123 and [11](11-desktop-packaging-and-updates.md) | update from the last signed build | 25 to 40 |
| macOS (BL-22) | `packaging/` **new** macOS files, `jobwatcher/tray/macos.py` | same | opens without a warning | 20 to 35 |
| Beta and launch (BL-23, BL-24) | texts, status page, runbooks | go/no-go list | ten testers for four weeks, then the first payment | 30 to 45 |

### Safe to do side by side

- BL-16 beside M1, once PR #111 has landed or been closed.
- M6 beside M1 to M5, by one owner who also owns the updater.
- Not side by side: anything in `catalog.ts` or `Jobs.tsx` while interface PRs are open.

## 3. Test matrix

| Area | Unit | API | Integration | End to end | By hand |
|---|---|---|---|---|---|
| Sign-in | state, claims | issuer, audience | fake provider | three systems | real provider |
| Access | precedence | every route, two accounts | row-level security | patched client | try to break it for an hour |
| Quota | arithmetic | parallel calls | Postgres locks | limit screen | none |
| Stripe | state table | signatures | duplicates, order, outage | test clocks | one real C$1 payment and refund |
| Old and changed clients | none | old version, missing fields | none | v1.10.0 beside the service | none |
| Admin | permissions | every write | audit chain | role removal | none |
| Cloud Watch | matching rules | watches, limits | fixtures, first read | alert with the computer off | 20 live boards |
| Privacy | log scrubbing | export, deletion | canary phrase | delete everything | read the logs |
| Offline and outages | back-off | 5xx mapping | vendor down | pull the plug | none |
| Installers | version rules | none | update chain | clean machines | real computers |
| Migration | none | none | up, old code, down | source to installer | founder's own copy, backed up |
| Restore | none | none | dump and load | whole service | every quarter |
| Extension (M9) | schema | none | helper messages | offline save | store review |

**The proof that matters:** a scripted copy of the public client is changed to believe it is Pro, sends every paid request from a free account, and the test asserts 403 each time **and** zero provider calls and zero alerts. It runs on every change to the service.

What no test can fix: a customer may forward alerts or share a login within the device limit, and anyone may run the MIT app without paying. That is by design.

## 4. Go/no-go for real payments

Status on 2026-12-22. Documentation alone proves none of these.

| Gate | Status |
|---|---|
| Ownership, name and theme rights settled | Not started |
| Job source terms allow a paid reader | Not started |
| Demand gate met | Not started |
| Updates come only from published releases, and packaged builds are signed | Not started |
| Enforcement tests pass in staging | Not started. Logic checked in a synthetic model only |
| Billing lifecycle passes in test mode | Not started |
| Managed Payments confirmed for these products | Not started |
| Accountant and lawyer have replied in writing | Not started |
| Terms, privacy, refund and cancel pages live | Not started |
| Signed Windows and macOS builds installed on clean computers | Blocked by issue #123 and enrollment |
| Restore and rollback rehearsed | Not started |
| Spending caps tested by hitting them | Not started |
| Alerts reach a phone; support address answered | Not started |
| Incident card and status page ready | Not started |

**Stop rules:** the M0 gate is missed twice; job source terms forbid a central reader **and** testers do not want Included AI; or fewer than 15 people pay within 90 days of launch. In each case keep Pathfinder free, keep donations, and shut the service down with 90 days of notice. The app loses nothing.
