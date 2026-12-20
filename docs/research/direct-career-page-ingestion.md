# Direct career page job ingestion and automated API discovery

Research date: Saturday, December 19, 2026 (America/Toronto).  
Repository: `PDixant/findJobApplications` at `18b708683a289a57ac47a9141b230fec304df0a8` (`main`).  
Scope: research and architecture only. No scrapers, schemas, dependencies, or application code were changed.

Evidence labels used below:

- **Verified (code):** read from this repository at the commit above.
- **Verified (HTTP):** observed by ordinary HTTP GET of public URLs on this date. No headless browser, no CAPTCHA or WAF solving.
- **Verified (docs):** official documentation or standards cited in the text.
- **Hypothesis:** an estimate or design judgment that is not backed by a representative sample of Pathfinder’s company list.
- **Unknown:** not measured in this investigation.

This report does **not** treat any career page as browser-validated. Client-rendered inventories that appear only after JavaScript ran were not observed in a rendered browser.

---

## 1. Executive summary

Pathfinder already has a generic careers-site reader, `website.fetch_website`, plus hand-written JSON readers for Amazon, Oracle, Eightfold, and ADP. Custom career pages remain a coverage gap because that reader is HTTP-and-HTML only: it looks for known ATS marks, JSON-LD, job-like links, and sitemaps, then stops with a JavaScript warning when the list is empty.

The original hypothesis is partly right. Several custom pages do expose job inventory without a browser: Apple hydration JSON, D. E. Shaw `__NEXT_DATA__`, Amazon `/en/search.json`, Jane Street `/jobs/main.json`, Netflix HTML-embedded Eightfold positions, and a Spotify JSON URL named in page JavaScript. The same HTTP sample also shows why a network-interception-first design is the wrong first investment:

- Job inventory is **not** one shape. SSR HTML, hydration JSON, static JSON files, vendor APIs, and client-only shells all appeared.
- JSON-LD `JobPosting` was uncommon on listing pages.
- Public URLs still failed or restricted access: Amazon host redirects, Microsoft PCSX `429` and apply-API `403`, Netflix PCSX `403`, IBM careers-host WAF challenge, Spotify HTTP 200 with zero jobs.
- `robots.txt` and terms language change feasibility independently of technical reachability. Google disallows the jobs results path. Meta’s robots file states that automated collection is prohibited without written permission.
- Pathfinder’s current `RobotFileParser` mishandles real robots files (Google `Disallow: /?`, Eightfold `Disallow: /` plus `Allow: /careers`), so some reachable pages can already be skipped.

**Recommendation: conditional Go for an HTTP-first extraction waterfall. No-Go for building Playwright network discovery as the first milestone, and No-Go for shipping Chromium in the desktop installer.**

Store successful extractors as **versioned ingestion adapters**, not permanent URLs. Replay them with the existing `requests` stack. Add Playwright later, as an optional discovery extra, only after the HTTP baseline is measured on Pathfinder’s own website companies.

A realistic coverage number for custom pages is a **hypothesis**, not a measured result: HTTP tiers might cover on the order of half of currently unreadable custom pages, with a long tail that stays manual, blocked, or legally off-limits. The 10-page sample is biased toward large employers and is not a coverage measurement.

---

## 2. Existing codebase architecture findings

Verified (code) on `18b7086`. Pathfinder is a local desktop job watcher. One process reads public boards and careers pages, stores postings in SQLite, then filters locally.

### 2.1 Ingestion pipeline

Entry points all call `runner.run_once`:

| Entry | Location |
|---|---|
| CLI | `job_watcher.py` → `jobwatcher.cli.main` |
| App “Run now” | `jobwatcher/server.py` `Runs.start` |
| In-app schedule | `jobwatcher/scheduler.py` `Scheduler.tick` |
| CLI `--loop` | `cli.main`, default `interval_minutes` 30 |

`run_once` takes `RunLock`, records a `runs` row, optionally discovers companies, then:

1. `fetch_all` → `fetch_board` → `PostingStore.save_board`
2. `filters.find_new_matches` against saved postings
3. Tracker, CSV export, prune, save state

Only one run proceeds at a time (`RunLock`, `Busy`). There is no Celery/Redis queue. Concurrency is an in-process `ThreadPoolExecutor` with lanes (`website`: 8, `workday`: 3, `other`: 4).

`fetch_board` (`jobwatcher/runner.py`):

1. `companies.entry_for(row)` — website companies become `website:{careers_url}`.
2. If `careers_url` is set, the board is still `auto`, and the entry is unresolved, read the careers page first.
3. Otherwise guess Greenhouse, Ashby, Lever, SmartRecruiters, Workable (`AUTO_ORDER`). Gem, BambooHR, Breezy, Rippling are hint-only. Workday is found from a URL, a careers page, or an explicit slug.
4. If guessing fails and a careers URL exists, fall back to the website reader.

`boards.load_company` selects `FETCHERS`: `greenhouse`, `ashby`, `lever`, `smartrecruiters`, `workable`, `workday`, `gem`, `bamboohr`, `breezy`, `rippling`, plus `website` registered by `website.py`. Amazon, Oracle, Eightfold, ADP, and iCIMS are reached only through `fetch_website` → `systems.detect` / `systems.read`.

### 2.2 Current generic reader

`website.fetch_website` is the existing fallback. Waterfall:

1. `safeweb.address_problem` — public http/https only.
2. `robots_allow` via stdlib `RobotFileParser`. Disallow → empty result, `complete=False`.
3. `get_page` — HTML, 10s start / 20s whole page, 5 MB cap.
4. Hidden ATS: `board_from_url` / `find_boards_in_html`. Success sets `switch_to`.
5. Named systems: `systems.detect`. iCIMS: fetch the iframe search URL, then continue HTML parsing. Amazon / Oracle / Eightfold / ADP: `systems.read`.
6. JSON-LD `JobPosting` and schema.org microdata (`jobs_on_page`).
7. Same-site job-like links (`looks_like_job_link`).
8. One hop to a “Search jobs” link (`job_search_link`).
9. If few links: sitemap job URLs (`sitemap_job_links`, max 3 files / 5000 URLs).
10. Read up to `career_sites.max_new_pages_per_site` (default 15) new job pages per run; cache titles in `state["website_pages"]`.
11. If nothing was found: `systems.system_name` may label Phenom, SuccessFactors, Taleo, Avature, and others. Result is zero jobs and a JavaScript note.

`fetch_website` always returns `complete=False`. `PostingStore.save_board` closes missing postings only when `complete=True`. Website reads therefore do not close vanished jobs.

There is no production Playwright/Selenium reader. Playwright 1.66.0 is a CI/UI-test dependency (`CONTRIBUTING.md`, `.github/workflows/tests.yml`). The Windows freeze (`packaging/pathfinder.spec`) does not bundle Chromium.

Search of the repository found no `__NEXT_DATA__` parser, no RSS/Atom reader, no GraphQL helper, and no `ETag` / `If-Modified-Since` / `If-None-Match` handling.

### 2.3 Normalization, duplicates, failures

Fetchers return `base.result(slug, jobs, host, complete, note, partial)`. Downstream job dict:

```text
{key, title, locations, url, posted, text, optional load_detail, optional detail_attempted}
```

Website keys: `website:{netloc}:{sha1(careers)[:6]}:{sha1(clean_url)[:16]}`.  
ATS keys: `{provider}:{slug}:{id}`.

Duplicates: one SQLite row per `key`; `SAME BOARD` when two companies share a board; UI grouping in `ranking.same_job_groups`. `find_new_matches` skips keys already in `state["jobs"]`.

Failed reads live in `state["companies"][company]` (`OK`, `NO JOBS READ`, `NOT FOUND`, `ERROR`, `RETRY`, `PENDING`, `MANUAL`, `SAME BOARD`). There is no consecutive-failure counter, schema hash, or extraction-health state machine.

Retries: `_request` three times; 429 uses `Retry-After`; `get_page` two attempts; `NO JOBS READ` / `NOT FOUND` retried at most once a day when `check_all_every_run` is true. Politeness: `HostLimiter`, careers `website_interval` 1.0s, robots for careers pages. ATS JSON fetchers do **not** call `robots_allow`.

### 2.4 Data model

No ORM and no migrations directory. Schema is `CREATE TABLE IF NOT EXISTS` plus a few `ALTER TABLE` guards. SQLite file: `postings.db`.

`postings`: `key, board, company, provider, title, locations, url, posted, first_seen, last_seen, closed, open, baseline, text, detail_checked`.

Companies live in CSV (`companies.csv` / gitignored `my_companies.csv`), not a companies table. Career URL field: `careers_url`. Detected ATS cache: `state["resolved"]` as `{provider, slug, host}`. There is no fetch-recipe table, discovery-history table, or extraction-health table.

Shipped `companies.csv` on this commit: 974 rows, all `enabled=yes`. Boards: website 258, auto 200, greenhouse 189, ashby 117, workday 90, workable 64, lever 40, smartrecruiters 10, other 5, gem 1. Status: ok 752, not_found 130, empty 92. `ats=internal`: 236, of which 131 are `board=website`. Live `NO JOBS READ` counts on a real install are **unknown** (`job_watcher_state.json` is gitignored and was not present).

Sample companies on the shipped list:

| Company | CSV board | CSV careers_url |
|---|---|---|
| Amazon | website | `https://www.amazon.jobs` |
| Microsoft | website | `https://careers.microsoft.com` |
| IBM | website | `https://www.ibm.com/careers` |
| Apple | website | `https://jobs.apple.com` |
| Google | website | `https://www.google.com/about/careers/applications/` |
| Meta | website | `https://www.metacareers.com` |
| Netflix | website | `https://jobs.netflix.com` |
| Jane Street | website | `https://www.janestreet.com/join-jane-street` |
| Spotify | lever / `spotify` | `https://www.lifeatspotify.com` |

D. E. Shaw is not on the shipped list. Spotify is already classified as Lever, so the custom Life at Spotify site is a research sample rather than Pathfinder’s current Spotify reader.

### 2.5 Technology

Runtime: Python `>=3.10`, `requests`, stdlib `html.parser`. App: FastAPI, uvicorn, pywebview. Tests: pytest; `httpx` is a dev dependency. Pydantic appears in `alerts_api.py`, not in ingestion. HTML parsing does not use BeautifulSoup, lxml, or Selectolax.

### 2.6 Reuse, extend, introduce, conflicts, integration point

**Reuse:** `run_once` / `fetch_all` / `fetch_board`; `load_company` / `FETCHERS`; `fetch_website` waterfall; `systems.detect` / `systems.read`; JSON-LD and sitemaps; `get_json` / `post_json` / `get_page`; `HostLimiter`; `safeweb`; `scan_recent`; the job dict → `save_board` → `find_new_matches` contract.

**Extend:** `fetch_website` after hidden-ATS and `systems.read`; `systems.detect` / `systems.read` for more named systems; `find_boards_in_html`; `state["companies"]` status text; `get_json` content-type strictness; website `complete=False`; job-key stability; website tests.

**Introduce:** runtime browser automation if discovery needs it; versioned adapter storage; discovery separate from recurring reads; embedded-state parsers; optional RSS; health model; JSON job-array scoring.

**Conflicts:** desktop packaging vs Chromium; `get_json` requires `"json"` in `Content-Type`; careers robots vs ATS JSON; `safeweb` is not wired to Playwright; key changes orphan tracked jobs; `state["resolved"]` cannot store a recipe; website lane of 8 workers; `max_detections_per_run` budget; `SETTINGS` / `CANCEL` process globals.

**Cleanest integration point:** `website.fetch_website`, after hidden-ATS and `systems.read`, before the sitemap/job-page crawl and the `NO JOBS READ` outcome. Recurring replay of a stored adapter can later become a `FETCHERS` provider. Do not hang discovery off `Scheduler` or `find_career_pages`.

Workday, Oracle, Eightfold, and ADP are existing precedents for “custom frontend, public JSON API,” but each reader is hand-written.

Two current-code defects matter for this project, both verified:

1. **Amazon host check uses the final URL.** `systems.detect` returns `"amazon"` only when `urlparse(final).hostname` ends with `amazon.jobs`. On this date, `GET https://www.amazon.jobs/en/` redirected to `https://atoz.amazon/en-us/jobs/`. If `get_page` follows that redirect, the Amazon JSON reader never runs.
2. **`RobotFileParser` disagrees with RFC 9309 on real files.** Google’s robots.txt contains `Disallow: /?`. Python’s parser treated that as a sitewide disallow: `can_fetch` returned false for `/about/careers/applications/`. Microsoft and Netflix Eightfold hosts publish `Disallow: /` plus `Allow: /careers` and `Allow: /api/pcsx`. The same parser returned false for `/careers` and `/api/pcsx`. Pathfinder’s `robots_allow` uses this parser, so those pages can be skipped even when a longest-match reading of the file allows them.

Eightfold reading is also stale relative to at least one live host. `systems.eightfold` calls `{base}/api/apply/v2/jobs`. On this date:

- Netflix explore: that URL returned HTTP 200 JSON, `count` 452, 10 positions.
- Microsoft apply: that URL returned HTTP 403 JSON `{"message": "Not authorized for PCSX"}`.

---

## 3. Problem analysis and technical feasibility

The coverage problem is real. Hundreds of shipped rows are `board=website` or `auto`. The generic reader can already recover hidden Greenhouse/Lever/Ashby/Workday boards and a few named enterprise systems. What it cannot do is read a custom page whose job list exists only as hydration JSON, a first-party JSON file, or a client-side API.

The proposed two-stage design (browser discovery, then HTTP replay) is technically feasible **as a later tier**. Playwright’s Python API can subscribe to `request` / `response` events and read XHR, fetch, and document traffic ([Playwright Network](https://playwright.dev/python/docs/network)). That does not make it the cheapest or most reliable first step.

HTTP inspection of ten public career pages on this date showed four practical facts:

1. A useful fraction of custom pages already put job records in the first HTML response or in a JSON URL named by that HTML or its JavaScript.
2. Those sources are heterogeneous. A single “find the jobs API” engine would still need per-shape parsers.
3. Observing a request in a browser would not prove the same request is replayable, allowed, complete, or stable.
4. Several failures are policy or access failures, not missing selectors.

Direct HTTP ingestion is feasible for some companies and infeasible or disallowed for others. The architecture should assume a waterfall with explicit stop conditions, not universal automation.

Named public ATS APIs already used by Pathfinder remain the preferred path when they apply. Greenhouse’s Job Board API lists published jobs without auth for reads ([Greenhouse Job Board API](https://docs.greenhouse.io/job-board)). Ashby’s posting API is a public GET of published jobs ([Ashby Job Postings API](https://developers.ashbyhq.com/docs/public-job-posting-api)). Lever’s postings API returns published jobs as JSON with `mode=json` ([lever/postings-api](https://github.com/lever/postings-api)). Custom-page work should keep those integrations in front of any new extractor.

---

## 4. Automated network discovery investigation

### 4.1 What Playwright can do

Verified (docs): Playwright can monitor every request a page makes, including XHR and fetch; wait for a matching response with `page.expect_response()`; and inspect status, headers, and bodies ([Playwright Network](https://playwright.dev/python/docs/network), [Page](https://playwright.dev/python/docs/api/class-page)). Service workers can hide traffic from routing unless `service_workers` is `'block'`.

A discovery process could:

1. Open the careers URL in a fresh browser context with the same public-address rules as `safeweb`.
2. Wait for network idle or a job-list selector, with a hard timeout.
3. Record method, URL, request headers, post body, status, content type, and a truncated JSON body.
4. Drop obvious analytics, ads, fonts, and images by host and resource type.
5. Score remaining JSON responses for job-like arrays.
6. Replay the winning request with `requests`, outside the browser.
7. Store a versioned adapter only if replay returns the same job identifiers.

This investigation did **not** run Playwright against the sample pages. Network waterfalls were not captured. Meta’s GraphQL URI is known only as a string that a prior HTTP inspection reported in HTML; this report does not treat GraphQL replay as observed.

### 4.2 Distinguishing job traffic from noise

Deterministic filters are sufficient for a first implementation:

- Ignore resource types other than `xhr`, `fetch`, and maybe `document`.
- Ignore known analytics/ad hosts.
- Require a JSON content type or a body that parses as JSON.
- Prefer responses whose URL or body contains job-like tokens (`job`, `position`, `opening`, `requisition`, `posting`).
- Require an array of objects with a title-like field and either an id or a URL.

Scoring signals that worked on HTTP samples:

| Signal | Seen on |
|---|---|
| Array of objects with title + id | Jane Street `main.json`; Amazon `jobs`; Apple `searchResults`; Netflix `positions`; D. E. Shaw `regularJobs` |
| Total count | Apple `totalRecords` 4807; Netflix `count` 452; Amazon `hits` 10000 (possibly capped) |
| Detail URL or slug | Amazon `job_path`; Apple detail hrefs; D. E. Shaw `jobUrl` slug |
| Pagination metadata | Apple `page`; Amazon offset/limit |

A lightweight LLM is not justified for MVP scoring. The expensive mistakes are empty HTTP 200s, capped totals, internal-job placeholders, and robots/ToS stops. Those need deterministic health checks, not a model. An LLM could later help map unfamiliar field names after a candidate payload is already isolated. If used, it should run locally or as an optional user-keyed call, receive only a truncated JSON schema sample, and never be on the recurring path.

### 4.3 Reusable fetch recipes

To replay a discovered request, store:

| Field | Static or refreshed |
|---|---|
| Adapter id, company, careers URL, version, created/validated timestamps | Static until rediscovery |
| Strategy (`embedded_json`, `json_feed`, `named_system`, `http_recipe`, `browser_dom`) | Static until rediscovery |
| Endpoint URL, method, query template, body template | Static; invalidate on 404/410/schema failure |
| Required non-secret headers (`Accept`, `Content-Type`) | Static |
| JSON path to the job array, field map, detail-URL template | Static until schema drift |
| Pagination style and completeness rule | Static until drift |
| Rate limit / backoff hints | Static, updated from 429s |
| Cookies, CSRF tokens, bearer tokens, signed query params | **Dynamic.** Refresh per run or abandon HTTP replay |
| ETag / Last-Modified | Dynamic cache validators |

Do not store session cookies or short-lived tokens as if they were permanent. If replay needs browser-generated state, the adapter is not an HTTP recipe.

Hypothetical adapter for a Jane Street-like static feed, using the shape observed on this date:

```json
{
  "company": "Example Trading",
  "careers_url": "https://www.example.com/careers/open-roles/",
  "version": 3,
  "strategy": "json_feed",
  "request": {
    "method": "GET",
    "url": "https://www.example.com/jobs/main.json",
    "headers": {"Accept": "application/json"}
  },
  "response": {
    "jobs_path": "$",
    "id": "id",
    "title": "position",
    "locations": ["city"],
    "url_template": "https://www.example.com/join/position/{id}/"
  },
  "pagination": {"style": "none"},
  "completeness": {"style": "full_array"},
  "health": {"min_jobs_if_previously_nonzero": 1}
}
```

Jane Street’s live internships feed is a second array (`/jobs/internships.json`, 49 objects on this date, mixed `status` values including `closed`). A real adapter would need an explicit include/exclude rule rather than concatenating every JSON file the page loads.

### 4.4 Discovery versus recurring ingestion

Keep the stages separate.

- **Discovery:** HTML fetch first; optional browser later. Runs on first sight of a custom page, after adapter failure, and on a slow periodic refresh. Budget it like `max_detections_per_run`.
- **Recurring ingestion:** HTTP only, on the normal schedule, through `HostLimiter` and the existing job contract.

Rediscovery triggers:

- Replay returns 404/410, non-JSON, or a schema that fails required fields.
- Job count falls to zero after a previously healthy non-zero inventory.
- Job count drops by a large fraction without a matching close wave on the source’s own total.
- Repeated 401/403 on a previously public recipe.
- Careers URL or detected vendor changes.
- Adapter age exceeds a slow ceiling (hypothesis: 14–30 days) even if health looks fine.

Do not rediscover on every run. Do not treat one captured browser request as indefinitely replayable.

---

## 5. Tiered extraction strategy comparison

Network interception is one tier, not the system.

| Strategy | Reliability | Discovery cost | Recurring cost | Maintenance | Coverage | Recommended priority |
|---|---|---|---|---|---|---|
| Known ATS / named systems already in Pathfinder | High when detection works | Low | Low | Low–medium; vendor APIs still change | High for supported vendors | 1 |
| Hidden ATS marks in HTML | High when the mark is real | Low | Low | Low | Medium; custom hosts still hide vendors | 2 |
| JSON-LD / microdata `JobPosting` | High when present and complete | Low | Low | Low | Low on listing pages in this sample | 3 |
| Embedded SSR / hydration JSON | Medium–high if the payload is the inventory | Low | Low | Medium; framework payloads drift | Medium | 4 |
| JSON URL named in HTML or JS, then replayed | Medium; empty 200s and authz failures occur | Low–medium | Low | Medium | Medium | 5 |
| Sitemaps of job URLs | Medium for discovery of detail pages; weak as a full inventory | Low | Medium if every URL is fetched | Medium | Medium | 6 |
| Browser network discovery → stored HTTP recipe | Medium; replay and permission are separate problems | High | Low if replay works | High | Unknown; not browser-measured here | 7 |
| Browser DOM extraction | Medium for a snapshot; poor for unattended completeness | High | High | High | Last resort | 8 |

Move to the next tier only when the current tier returns no valid jobs **and** health checks do not already prove a temporary failure (429, timeout, robots skip). Stop when:

- robots.txt or published terms disallow automated reading;
- the host returns a WAF/CAPTCHA challenge;
- the only remaining method is fingerprint spoofing or challenge solving;
- repeated discovery finds no public inventory.

### Tier notes from this sample

**Tier 1.** Microsoft apply HTML contained Eightfold and SuccessFactors marks and `"domain":"microsoft.com"`. Netflix explore HTML contained Eightfold marks. Amazon job JSON included `id_icims`. Detection is not the same as a working reader: Microsoft’s current Pathfinder Eightfold URL returned 403.

**Tier 2.** Listing-page `JobPosting` JSON-LD was absent on Apple, Amazon, IBM, Spotify, Jane Street, and Netflix explore (Netflix JSON-LD was `WebSite`). D. E. Shaw listing JSON-LD was `Organization` / `Person`; the inspected detail page did contain `JobPosting`. Schema.org defines `JobPosting` fields such as `title`, `datePosted`, `jobLocation`, and `hiringOrganization` ([Schema.org JobPosting](https://schema.org/JobPosting)). Pathfinder already parses those fields in `job_from_jsonld`. Sitemaps help only when job URLs are listed and detail pages carry data. Spotify’s sitemap, as previously inspected over HTTP, listed marketing URLs rather than job URLs; this report did not re-fetch that sitemap.

**Tier 3.** Next.js Pages Router serializes page data as `__NEXT_DATA__` JSON in HTML ([Next.js large page data](https://nextjs.org/docs/messages/large-page-data)). App Router uses a different payload. Verified (HTTP): D. E. Shaw `__NEXT_DATA__.pageProps.regularJobs` had 94 items; internships 5; `internalJobs` 92, of which 0 had `activeOnJobsListing` true and 9 looked like placeholders. Apple search HTML contained `window.__staticRouterHydrationData = JSON.parse(...)` with 20 `searchResults`, `totalRecords` 4807, `page` 1; `page=2` returned a different 20 titles. IBM search HTML contained `__NEXT_DATA__` whose `pageProps` was a list and whose serialized size was about 747 bytes, with no job records. Spotify `__NEXT_DATA__.pageProps.data` contained only `meta`; category `positions` were 0.

**Tier 4.** Amazon `GET /en/search.json` returned 10 jobs, `hits` 10000, first title `Brand Specialist - German`, keys including `id_icims` and `job_path`. Jane Street `GET /jobs/main.json` returned 214 objects. Spotify’s jobs chunk named `https://api.lifeatspotify.com/wp-json/animal/v1/` and `job/search`; unfiltered GET returned `{"main_categories":[],"result":[],...}`. Microsoft PCSX GET returned 429 `Please try again later` on this re-check. Netflix PCSX GET returned 403 `PCSX is not enabled for this user.` A JSON URL named in JavaScript is a candidate, not a proven reusable public API.

**Tier 5.** Not used. IBM search, Spotify jobs, Jane Street open-roles HTML, and Meta (not re-fetched here) did not expose a usable listing in the first HTML. Whether a browser would reveal a stable inventory is **unknown**.

RSS/Atom: no reader exists in Pathfinder; none of the inspected listing pages were evaluated as feeds. Treat RSS as a cheap extra check, not a primary tier.

When to stop: Google’s jobs results path is disallowed; Meta’s robots file prohibits automated collection without permission; IBM `careers.ibm.com` returned a WAF challenge. Those companies are not HTTP-extraction successes.

---

## 6. Failure modes and mitigation strategies

### 6.1 Authentication and request dependencies

Verified (HTTP): Apple search, Amazon search JSON, Jane Street JSON, D. E. Shaw HTML, Spotify pages, and Netflix explore HTML were readable without login. Amazon set session cookies; they were not required to receive search JSON. Microsoft apply HTML loads reCAPTCHA; that is an application-flow control, not proof that listing JSON requires a solved challenge.

Replay is impractical when a request depends on short-lived CSRF tokens, signed query strings, browser-only cookies, or GraphQL persisted-query hashes that rotate with the frontend. Those values can sometimes be refreshed by repeating discovery. They should not be stored as static recipe fields. If refresh requires a browser on every run, recurring cost collapses back to Tier 5.

GraphQL persisted queries and Meta’s `/api/graphql/` were **not** replay-tested.

### 6.2 Pagination and incomplete ingestion

Observed pagination styles:

| Style | Example | Completeness signal |
|---|---|---|
| Page number, fixed size | Apple, 20 per page, `totalRecords` | Walk pages until collected count equals total, with a hard page cap |
| Offset / limit | Amazon `search.json` | Stop on short page; treat `hits` 10000 as a possible cap, not proof of inventory |
| Single full array | Jane Street `main.json`; D. E. Shaw `regularJobs` | Array length, plus a second feed if internships are separate |
| Embedded first slice + total | Netflix HTML, 10 positions, `count` 452 | First page is incomplete; need a working list API or sitemap |
| Client-side chunking after one fetch | Spotify JS, previously reported `PAGE_CHUNK_SIZE: 5` | Irrelevant while the API returns zero jobs |
| Cursor | Not observed in a job payload in this HTTP pass | Must persist cursor until empty; Meta robots disallow `/*cursor=` |

`scan_recent` already encodes Pathfinder’s completeness caution: a page cap, missing total, or overlapping ids means `complete=False`. New adapters should reuse that rule. Website reads should keep `complete=False` until an adapter can prove a full inventory.

Department or location filters can hide jobs. Prefer the unfiltered public list. Amazon’s existing reader searches `SETTINGS["search_terms"]` and is already incomplete by design (`complete=False`).

### 6.3 Bot protection and access restrictions

Verified (HTTP) on this date or in the same-day HTTP sample set:

- IBM `https://careers.ibm.com/` → HTTP 202, empty body, `x-amzn-waf-action: challenge`. Challenge was not solved.
- Microsoft PCSX → 429 after earlier successful sample calls; this re-check received 429 immediately.
- Netflix PCSX → 403.
- Microsoft `/api/apply/v2/jobs` → 403 `Not authorized for PCSX`.
- Prior HTTP sample attempts that returned 403/406 and were not retried here: Tesla, Uber, Citadel, Bloomberg, Intel jobs search.

Legitimate access is an ordinary GET of a public careers URL or a public JSON feed the site itself uses, at Pathfinder’s existing polite rate, honoring robots and published terms. Ordinary browser access for discovery is acceptable when HTTP cannot see the inventory **and** the site allows automated reading. Challenge solving, fingerprint camouflage, and proxy rotation are out of scope.

Responsible fallback: mark the company `Blocked` or `MANUAL`, keep the careers URL visible in the Companies UI, and leave the user to open the page. Do not escalate.

### 6.4 Schema drift and silent failures

HTTP 200 is not success. Spotify returned 200 HTML with empty filters and 200 JSON with `result: []`. That can be a true empty board or a broken extract. Pathfinder cannot tell those apart today.

Recommended health states, stored per company:

| State | Meaning |
|---|---|
| Healthy | Valid jobs, schema matches, count within band |
| Degraded | Partial inventory, pagination cap, or missing optional fields |
| Suspected schema change | Required fields missing or JSON path empty while HTTP 200 |
| Authentication failure | 401/403 on a previously public recipe |
| Rate limited | 429 |
| Blocked | WAF/CAPTCHA/robots/ToS stop |
| Needs rediscovery | Adapter invalid |
| Disabled | User or policy turned extraction off |

Validation checks:

- Empty result where the last healthy run had jobs → not Healthy.
- Required fields: stable id, title, URL.
- Duplicate-heavy ids → Degraded, `complete=False`.
- Detail URL sample returns 404 → Degraded.
- Total present and collected count disagrees → Degraded / incomplete.
- Stale `Last-Modified` with a falling count → investigate before closing jobs.

Distinguish a legitimately empty board from a broken recipe by requiring **two independent empty signals** (listing payload and a second source such as sitemap or previous non-zero history) before accepting zero, and by never closing website jobs on an incomplete read.

Actions:

- 429 / timeout → retry next run (`RETRY`).
- Schema failure or sudden zero → Needs rediscovery; keep last good postings open.
- 401/403 / WAF → Blocked; do not hammer.
- Robots/ToS → Disabled for automation.
- Repeated rediscovery failure → MANUAL; alert in the Companies UI.

### 6.5 Companies not worth automating

Skip or leave manual when any of these hold:

- robots.txt or terms prohibit automated collection (Google results path; Meta notice).
- WAF/CAPTCHA is required to see the inventory.
- The only working method is a logged-in candidate session.
- Discovery would need a browser on every recurring run.
- Maintenance would be a one-off reverse engineer of a hostile frontend for a company the user can open by hand.

Pathfinder is a personal desktop app. A company that costs a Chromium session four times a day is a poor trade against opening the careers page.

---

## 7. Proposed system architecture

Treat each successful extractor as a versioned adapter. A company may move from REST to GraphQL to a new frontend. Invalidate the old adapter, rediscover, and keep history.

```mermaid
flowchart TD
  csv[Company CSV careers_url] --> detect[Existing ATS guess and fetch_website]
  detect --> known{Known ATS or named system?}
  known -->|yes| ats[Existing FETCHERS / systems.read]
  known -->|no| robots{Robots and terms allow?}
  robots -->|no| stop[Blocked or Disabled]
  robots -->|yes| t2[JSON-LD / sitemap]
  t2 -->|jobs| norm[Normalize to job dict]
  t2 -->|none| t3[Embedded hydration JSON]
  t3 -->|jobs| norm
  t3 -->|none| t4[Named JSON URL or stored HTTP adapter]
  t4 -->|replay ok| norm
  t4 -->|fail or absent| later{Optional later discovery budget?}
  later -->|no| unread[NO JOBS READ / MANUAL]
  later -->|yes| browser[Playwright discovery]
  browser -->|recipe replays| store[Store adapter version]
  store --> norm
  browser -->|no public inventory| unread
  ats --> save[save_board / find_new_matches]
  norm --> health[Validate health]
  health -->|ok| save
  health -->|broken| rediscover[Invalidate adapter and rediscover]
```

Lifecycle:

1. Company career URL enters through CSV / `add_company` / `find_career_pages`.
2. Existing ATS detection runs (`load_company`, `find_boards_in_html`).
3. Supported ATS and named systems keep precedence (`systems.read`).
4. Unknown pages enter the HTTP waterfall inside `fetch_website`.
5. A successful strategy is stored as adapter version *n*.
6. Recurring runs replay the adapter over HTTP.
7. Jobs are normalized to the existing dict and passed through `save_board`.
8. Health validation runs on every read.
9. Failure triggers retry, fallback to the next HTTP tier, or rediscovery.
10. Browser discovery, if added later, writes a new adapter version; it does not become the recurring reader unless HTTP replay is impossible and the user accepts the cost.

Amazon, Microsoft, Apple, Netflix, and Jane Street already sit on `board=website` in the shipped CSV. The architecture should improve that path rather than invent a parallel crawler.

---

## 8. Database schema recommendations

Do not add a companies table. Keep CSV identity.

Minimum new SQLite tables, following the existing `CREATE TABLE IF NOT EXISTS` style:

```sql
CREATE TABLE IF NOT EXISTS career_adapters (
    id INTEGER PRIMARY KEY,
    company TEXT NOT NULL,
    careers_url TEXT NOT NULL,
    version INTEGER NOT NULL,
    strategy TEXT NOT NULL,
    config_json TEXT NOT NULL,
    status TEXT NOT NULL,          -- active, invalid, disabled
    discovered_at TEXT NOT NULL,
    validated_at TEXT,
    UNIQUE(company, version)
);

CREATE TABLE IF NOT EXISTS career_discovery (
    id INTEGER PRIMARY KEY,
    company TEXT NOT NULL,
    started_at TEXT NOT NULL,
    duration_ms INTEGER,
    result TEXT NOT NULL,          -- selected, none, blocked, error
    strategy TEXT,
    candidates_json TEXT,
    failure_reason TEXT
);

CREATE TABLE IF NOT EXISTS career_health (
    company TEXT PRIMARY KEY,
    adapter_version INTEGER,
    state TEXT NOT NULL,
    last_success_at TEXT,
    last_job_count INTEGER,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    last_schema_hash TEXT,
    next_discovery_at TEXT,
    last_error TEXT
);
```

Relationships: all three key by CSV `company` name, the same identity `state["companies"]` already uses. `career_adapters.config_json` holds the recipe. `postings` stays the job inventory. `runs` stays run-level.

`state["resolved"]` should continue to cache known ATS slugs only. Do not overload it with recipes.

If the first milestone is HTTP-only embedded JSON and named feeds, health can start as extra fields in `state["companies"]` (`adapter`, `job_count`, `health`). Add the three tables when adapters become versioned and discovery history matters. Do not add tables before the HTTP baseline exists.

Job keys: keep website URL hashes when the public job URL is stable. If an adapter switches a company from HTML URLs to API ids, mint keys from the source’s requisition id **and** keep a mapping so tracked jobs are not orphaned. That mapping does not exist today.

---

## 9. Python tooling recommendations

Smallest practical set:

| Tool | Discovery | Recurring ingestion | Notes |
|---|---|---|---|
| `requests` (already runtime) | HTML, JSON, robots | Yes | Keep as the only runtime HTTP client |
| stdlib `html.parser` / `json` / `re` | Embedded JSON, links | Yes | Matches current `PageParser` |
| `RobotFileParser` | Yes, after fixing match rules | Yes | Current parser is not RFC 9309 compliant on observed files |
| Playwright | Optional later extra | No | Not a runtime dependency today; Chromium is large |
| HTTPX | No | No | Dev/test only; no need to switch |
| BeautifulSoup / lxml / Selectolax | No | No | Stdlib parser already extracts JSON-LD and links |
| Pydantic | Optional | Optional | Useful for adapter validation; not required if recipes are checked with explicit functions |

Use Playwright only in an optional extra, never in the default desktop install, unless packaging later accepts Chromium. Recurring ingestion should stay on `get_page` / `get_json` / `post_json`. Relax `get_json` only enough to accept JSON bodies with a nonstandard content type after a successful parse; do not treat HTML error pages as jobs.

Discovery, if added, must honor `Stopped` / `CANCEL`, `safeweb`, and `HostLimiter`. Playwright is not wired through `safeweb` today.

---

## 10. Integration strategy

Do not rebuild scheduling, storage, or matching.

1. Keep `Scheduler` / `run_once` / `fetch_all` unchanged in role.
2. Extend `fetch_website` after `systems.read`:
   - parse `__NEXT_DATA__` and other hydration JSON already in the HTML;
   - if the HTML or linked JS names a same-site or clearly first-party JSON job URL, GET it;
   - score the payload; emit the existing job dict.
3. Keep `switch_to` when a real ATS board is found.
4. Fix Amazon detection to consider the original careers host, not only the post-redirect host.
5. Align Eightfold reading with the live API the careers host actually serves; Microsoft’s apply v2 URL was not authorized on this date.
6. Make `robots_allow` follow RFC 9309 longest-match rules so `Allow: /careers` works and `Disallow: /?` does not ban a whole site.
7. Follow cross-host job-board links that `job_search_link` currently drops. `jobs.netflix.com` links to `explore.jobs.netflix.net/careers`; `_site_of` treats `netflix.com` and `netflix.net` as different sites, and the explore host is not in the `on_system` list.
8. Normalize through `result()` and `save_board`. Keep website `complete=False` until an adapter proves completeness.
9. Record health in `state["companies"]` first; add SQLite tables when adapters are versioned.
10. Surface `NO JOBS READ`, Blocked, and Needs rediscovery in the existing Companies UI fields (`result`, `note`, `system`).

Concurrency: stay inside the website lane. A future browser discovery pass needs its own budget of one browser at a time, not eight Chromium instances.

Logging: `job_watcher` logger, redact secrets, never log cookies or tokens.

Transactions: keep `save_board(..., commit=False)` batching.

Retries: reuse `RateLimited`, `ONCE_A_DAY`, and `LIMITER.silent`.

Dedup and filters stay downstream of the job dict. Changing keys is the main tracker risk.

---

## 11. MVP implementation roadmap

No implementation in this investigation.

### Phase 0 — Codebase audit and research

- **Objective:** finish this report and identify integration points.
- **Components:** none.
- **Dependencies:** none.
- **Complexity:** done.
- **Risks:** treating the 10-page sample as coverage.
- **Acceptance:** this document; go/no-go recorded.

### Phase 1 — Simple HTTP extraction coverage

- **Objective:** raise website coverage with methods that need no browser.
- **Components:** robots-parser fix; Amazon host fix; Netflix-style cross-host hop; `__NEXT_DATA__` / hydration parsers; JSON-feed fetch when the URL is named in HTML or JS; health fields for empty-vs-broken; keep JSON-LD and sitemaps.
- **Dependencies:** none beyond current runtime.
- **Complexity:** moderate; mostly `website.py` / `systems.py` plus tests with fake local pages.
- **Risks:** false job arrays; internal jobs mixed with public ones; robots mistakes.
- **Acceptance:** on a labeled set of Pathfinder website companies, measure how many move from `NO JOBS READ` to a non-zero valid inventory; zero new runtime dependencies; robots still enforced.

### Phase 2 — Automated API discovery

- **Objective:** find candidate job APIs when Phase 1 fails.
- **Components:** optional Playwright extra; network capture; deterministic scoring; replay validation.
- **Dependencies:** Playwright + Chromium as an extra, not the default installer.
- **Complexity:** high; packaging, cancellation, and `safeweb` wiring.
- **Risks:** capturing non-replayable requests; ToS violations; desktop size.
- **Acceptance:** discovery produces a recipe only after HTTP replay returns the same ids; blocked sites stay blocked.

### Phase 3 — Direct HTTP ingestion of stored recipes

- **Objective:** recurring reads without a browser.
- **Components:** adapter store; pagination; completeness; ETag where offered; health.
- **Dependencies:** Phase 2 recipes, or Phase 1 feeds promoted to adapters.
- **Complexity:** moderate.
- **Risks:** silent schema drift; key churn.
- **Acceptance:** recurring runs for adapted companies use HTTP only; health leaves Healthy on empty-after-nonzero.

### Phase 4 — Resilience and optimization

- **Objective:** rediscovery, fallback, observability, cost control.
- **Components:** adapter versioning; rediscovery triggers; UI health; conditional requests.
- **Dependencies:** Phase 3.
- **Complexity:** moderate.
- **Risks:** rediscovery storms; alert fatigue.
- **Acceptance:** a broken recipe invalidates without closing the last good inventory; rediscovery is budgeted.

**First implementation milestone:** Phase 1, measured on Pathfinder’s own `board=website` rows. Do not start with Playwright.

---

## 12. Real-world validation plan

Inspection window: evening of December 19, 2026, America/Toronto. Method: ordinary HTTP. Browser rendering: **not performed**.

CSV career URLs were fetched as well as listing URLs, because Pathfinder stores the CSV URL.

| Company | URL inspected | Framework / host clues | SSR vs CSR jobs in first HTML | Structured metadata | API / embedded data | Pagination | Auth for listing | Best tier | Direct HTTP | Maintenance |
|---|---|---|---|---|---|---|---|---|---|---|
| Google | CSV URL `/about/careers/applications/`; results path not fetched | `HiringCportal`, `AF_initDataCallback` | Careers home HTML fetched; results inventory **not re-inspected** because robots disallow `/about/careers/applications/jobs/results` | No JSON-LD types parsed on the home HTML | Results data not re-fetched | Unknown here | Home readable | Stop: robots | Home GET succeeded; results path disallowed | High |
| Apple | `jobs.apple.com` redirected to `https://www.apple.com/careers/us/`; search URL inspected separately | Custom `jobsite.main.*.js`; `__staticRouterHydrationData` | Search HTML contained 20 titles and hydration JSON | No JSON-LD on search | Hydration `searchResults`, `totalRecords` 4807 | `page=2` different 20 titles | No login | 3 | Feasible on the search URL; CSV URL is a marketing hop | Medium |
| Amazon | CSV `https://www.amazon.jobs` redirected to `atoz.amazon`; `/en/search.json` stayed on amazon.jobs | Search JSON is the inventory | Search HTML redirected or lacked job cards depending on request | No JSON-LD observed | `/en/search.json` returned jobs | Offset/limit; `hits` 10000 may be a cap | JSON without login | 4, existing named reader | JSON feasible; HTML host unstable | Medium |
| Meta | robots.txt only | Not re-fetched | Unknown in this pass | Unknown | Unknown | robots disallow `/*cursor=` | Unknown | Stop unless permission exists | Not attempted | High |
| IBM | CSV `/careers` and `/careers/search` | AEM clientlibs; `__NEXT_DATA__` | Search HTML had marketing copy, no job list; `__NEXT_DATA__` had no jobs | JSON-LD `WebPage` on search | No job API in first HTML | Not observed | Search HTML without login | 5 until an API is found | HTML shell only | High |
| Spotify | `https://www.lifeatspotify.com/jobs` | Next.js Pages `__NEXT_DATA__` | Empty filters, “Hang on…” copy | None on `/jobs` | JS names `api.lifeatspotify.com/.../job/search`; GET returned `result: []` | Not observed with jobs | No login | 4 candidate, unhealthy now | Endpoint reachable and empty | Medium–high |
| Microsoft | CSV home, then `apply.careers.microsoft.com/careers` | Eightfold, SuccessFactors, reCAPTCHA | Apply HTML had no position objects | No JobPosting JSON-LD parsed | PCSX 429; apply v2 403 | Unknown this pass | Apply HTML without login | 1 detect, 4 blocked/limited | First HTML yes; list API no | Medium–high |
| Netflix | CSV `jobs.netflix.com`; board `explore.jobs.netflix.net/careers` | Marketing Next.js; explore Eightfold | Explore HTML embedded 10 positions, `count` 452 | JSON-LD `WebSite` | apply v2 returned 10 positions, `count` 452; PCSX 403 | First slice only in HTML | HTML and apply v2 without login | 1 + 3/4 | Feasible if hop and robots parser work | Medium |
| Jane Street | CSV overview redirects; open-roles HTML; `main.json` | Custom hashed JS | Open-roles HTML had headings, not titles | None observed | `main.json` 214 jobs; internships 49 | None on `main.json` | No login | 4 | Feasible | Low–medium |
| D. E. Shaw | `/careers/choose-your-path` | Next.js `__NEXT_DATA__` | Job links in HTML; 94 `regularJobs` | Listing Organization; detail JobPosting | Full objects in `pageProps` | None observed | No login | 3 | Feasible | Low–medium |

Additional verified (HTTP) notes:

- Apple `jobs.apple.com/robots.txt` redirected to Apple’s not-found page.
- Jane Street internships include `status: closed` records; completeness is not “concatenate both files.”
- D. E. Shaw robots disallow `/careers/open-roles`; `/careers/choose-your-path` was not disallowed. `internalJobs` must be filtered by `activeOnJobsListing`.
- Google robots disallow the results path and several `page=` variants. Pathfinder’s parser also failed the careers home URL because of `Disallow: /?`.
- Prior same-day HTTP attempts that this pass did not retry: Tesla/Uber/Citadel/Bloomberg/Intel 403-class failures.

This sample is **not** representative of the 258 website rows. It over-represents large employers with custom stacks.

### Benchmark metrics and MVP targets

| Metric | What we want to measure | MVP target (hypothesis) |
|---|---|---|
| Discovery success rate | Companies where an HTTP strategy is identified | 40% of currently `NO JOBS READ` website companies, measured on the user’s list |
| Extraction success rate | Runs returning valid jobs | 90% of adapted companies on a given day |
| Job completeness | Full inventory vs source total when a total exists | Required for `complete=True`; otherwise stay incomplete |
| Job freshness | Time from publication to ingestion | Same as today’s schedule, several runs per day |
| Execution time | Seconds per company | HTTP path under ~10s median, excluding 1s politeness |
| Browser dependency | Recurring runs needing Playwright | 0% in MVP |
| Maintenance frequency | Manual adapter repairs | Track; no numeric promise until Phase 1 data exists |
| Cost per company | Recurring infrastructure | One to a few HTTP requests, no browser |

Do not set a 95% custom-page coverage target. The sample does not support it.

Proposed Pathfinder validation set, using shipped CSV website rows plus the research pages: Amazon, Microsoft, Apple, Google, Meta, Netflix, IBM, Jane Street, plus 10–20 additional `board=website` companies drawn from `companies.csv` after Phase 1 exists. Label each result with the evidence method (HTTP vs later browser).

---

## 13. Cost and operational considerations

Pathfinder runs on a user’s machine, several times a day, with a 1.0s careers spacing. Recurring cost is request count, wall clock, and politeness, plus installer size if Chromium is added.

**HTTP recurring path.** Apple-style pagination at 20 jobs/page and 4807 US records would be hundreds of requests if the whole inventory were walked. Pathfinder’s product goal is matching a user’s titles and regions, not mirroring every global requisition. Adapters should reuse the existing look-back window and country filters where the source supports them, and otherwise cap pages the way Workday already does.

**Browser discovery cost.** A Chromium launch per company is acceptable only as a rare, budgeted event. Doing it for every website/auto row on every run would dominate a personal app. Hypothesis: discovery belongs on first failure and on invalidation, with a per-run cap similar to `max_detections_per_run`.

**Caching.** RFC 9111 defines validators `ETag` / `If-None-Match` and `Last-Modified` / `If-Modified-Since`, and 304 reuse ([RFC 9111](https://www.rfc-editor.org/rfc/rfc9111.html)). Several inspected responses already sent `ETag` or `Last-Modified` (Apple HTML, Amazon JSON, Jane Street JSON, Spotify HTML, D. E. Shaw HTML). Pathfinder does not use them. Conditional requests are a cheap Phase 3/4 optimization, not a substitute for health checks.

**robots.txt.** RFC 9309 is the robots standard ([RFC 9309](https://www.rfc-editor.org/rfc/rfc9309.html)). Pathfinder already intends to honor robots for careers pages. The parser must implement longest-match Allow/Disallow correctly. ATS JSON fetchers currently skip robots; a newly discovered first-party API should follow the careers-site rule, not the ATS exception.

**Terms.** Meta’s robots.txt states that automated collection is prohibited without express written permission. That is a stop, independent of whether HTML can be downloaded.

**Crawl frequency.** Keep the current schedule. Empty or blocked companies should stay on the daily retry, not a tighter loop.

**Rate limits.** Microsoft PCSX 429 on this date is enough reason to keep `HostLimiter` and `Retry-After`. Do not add proxy rotation.

**Not worth scraping:** WAF-challenged hosts, ToS-prohibited hosts, login-walled inventories, and pages whose only working reader is a per-run browser.

---

## 14. Risks, limitations, and unresolved questions

**Risks**

- Building Playwright first would spend the packaging budget before measuring HTTP coverage.
- Silent HTTP 200 empties can look like “this company has no jobs.”
- Adapter key changes can orphan tracked jobs.
- Robots parser bugs can hide companies that are actually allowed, or the reverse if a future parser is too loose.
- Vendor APIs change under custom frontends (Microsoft apply v2 403 vs Netflix apply v2 200).
- Amazon’s public host redirect can bypass the existing named reader.
- Cross-host boards (Netflix) can be invisible to the one-hop follower.
- Large inventories (Apple 4807 US records) can explode request counts if completeness is pursued naively.

**Limitations of this investigation**

- No browser rendering and no network waterfall capture.
- Meta listing HTML was not re-fetched because of the robots/ToS notice.
- Google results HTML was not re-fetched because robots disallow that path.
- Live Pathfinder `NO JOBS READ` counts are unknown without user state.
- Eightfold/PCSX behavior was measured from this client on this date only.
- Spotify’s empty API was not confirmed in a rendered browser.
- D. E. Shaw is a research page, not a shipped CSV company.

**Unresolved questions**

- How many of the 258 website rows currently return jobs through JSON-LD or sitemaps?
- Does Pathfinder’s live Amazon read succeed or fail after the `atoz.amazon` redirect?
- Does Pathfinder currently skip Google, Microsoft, or Netflix careers because of `RobotFileParser`?
- Would IBM’s job API appear in browser traffic, and would replay be allowed?
- Is Spotify’s Lever board complete relative to Life at Spotify, given CSV `board=lever`?
- What fraction of `ats=internal` website rows are actually hidden Greenhouse/Workday boards the current HTML scanner already finds?

---

## 15. Final recommendation

### Answers to the engineering questions

1. **Is automated API discovery through network interception technically viable?**  
   Yes, as a discovery technique. Playwright can observe XHR/fetch traffic. Viability stops at observation: replay, permission, completeness, and token lifetime still have to be proven. This investigation did not browser-validate that path.

2. **Is it worth building, or would simpler methods provide better ROI?**  
   Simpler HTTP methods provide better ROI first. Several sample pages already expose inventory in HTML, hydration JSON, or a named JSON URL. Network discovery is worth a later optional phase for the remainder, not the first milestone.

3. **What percentage of custom career pages could the waterfall cover?**  
   **Hypothesis only:** an HTTP waterfall (hidden ATS, named systems, JSON-LD, embedded JSON, named JSON feeds) might cover roughly 40–60% of Pathfinder website companies that are unreadable today. Browser discovery might add another slice. A material remainder will stay blocked, disallowed, or manual. The 10-page sample cannot support a tighter number.

4. **Store reusable API fetch recipes, or rediscover every run?**  
   Store versioned adapters and replay them. Rediscover on invalidation, not on every run. Never treat a captured URL as permanent.

5. **Most cost-effective recurring architecture?**  
   HTTP replay of a stored adapter, or a cheap HTML/JSON parse, on the existing schedule, with `complete=False` until inventory is proven. Browser only for rare discovery.

6. **First implementation milestone?**  
   Phase 1: robots-parser correctness, Amazon/Netflix detection and hop fixes, embedded JSON and named JSON feeds, and empty-vs-broken health checks, measured on real website companies.

7. **Biggest reasons this project could fail?**  
   - Starting with Chromium and packaging.  
   - Silent empty successes.  
   - Ignoring robots/ToS/WAF stops.  
   - Unstable keys and false closures.  
   - Vendor API drift behind custom hosts.  
   - Spending maintenance on hostile pages that a user can open manually.

### Close

- **Recommended architecture:** HTTP-first waterfall inside `fetch_website`, known ATS first, versioned adapters, health validation, optional later Playwright discovery, no browser on the recurring path.
- **Recommended MVP scope:** Phase 1 only, plus measurement on the shipped website list.
- **Features to defer:** Playwright discovery, DOM extraction, LLM field mapping, HTTP cache validators, full completeness crawls of multi-thousand-job boards, proxy or fingerprint work.
- **Biggest technical risks:** robots parser errors, silent empties, vendor API authorization changes, key instability, Chromium packaging.
- **Estimated implementation complexity:** Phase 1 moderate (parser and website-reader work, extensive fixtures). Phases 2–4 high, mostly operational and packaging rather than scoring logic.
- **Go / No-Go:** **Conditional Go** for the HTTP-first MVP. **No-Go** for a Playwright-first discovery engine and **No-Go** for bundling Chromium in the default desktop app.

The original idea is useful as a later tier. The best engineering solution for coverage with low operational overhead is to exhaust public HTML and JSON that Pathfinder can already fetch, store whatever works as a versioned adapter, and refuse to automate sites that withhold public access.
