# 03. Security and entitlements

## 1. The answer in one paragraph

A person who controls the desktop app can change anything in it, including any "Pro" label. That gets them nothing, because the paid work never happens in the app. Job boards are watched, matches are found, alerts are sent and the AI provider key is held on Pathfinder's server. The server decides from its own database, using only an opaque session token to find the account. Nothing the client says about its plan, its account or its usage is read. No secret that would help ships in the app, so making the app proprietary or obfuscated would add nothing.

What this does **not** protect: alerts a paying customer forwards to friends, a customer sharing their own login within the device limit, and someone building their own service from the MIT code.

## 2. Trust boundaries

```mermaid
flowchart LR
  subgraph U["Untrusted: anything on the user's side"]
    D[Desktop app, source, database, clock]
    X[Extension]
    B[Browser page]
  end
  subgraph S["Trusted: Pathfinder server"]
    G[Session check] --> P[Policy evaluator access] --> H[Paid handler]
    H --> Q[(Postgres: plan, grants, ledger)]
    W[Worker] --> Q
  end
  subgraph V[Vendors]
    ST[Stripe]
    ID[Identity provider]
    AI[AI provider]
  end
  D & X & B -->|opaque token, never a plan| G
  ST -->|signed event: look again| Q
  W -->|refetch the subscription| ST
  H -->|server-held key| AI
  B --> ID
```

## 3. Proof, not promise

[evidence/entitlement_model.py](evidence/entitlement_model.py) is a synthetic model of the rules below. It is an example, not product code. On 2026-12-22 all 15 checks passed. Some are attacks and some are reliability cases:

| Check | Attack | Result |
|---|---|---|
| A01 | Modified client claims Pro, another account id and zero usage | 403, no provider call |
| A02 | Forged, expired and revoked tokens | 401 |
| A03 | Reading another account's object | 404, does not reveal that it exists |
| A04 | 80 parallel calls against a quota of 30 | exactly 30 units of work |
| A05 | Same request retried | charged once; may be redone once within 10 minutes; then refused |
| A06 | Duplicate, replayed and unsigned billing events | no change |
| A07 | Old "active" event arrives after cancellation | access stays off |
| A08 | Repeated `past_due` events | one grace window, never extended |
| A09 | Fake checkout success page | no access |
| A10 | Every webhook lost | access ends after the paid period plus grace |
| A11 | Suspension or explicit revoke against an active plan | denied |
| A12 | Provider fails after the quota is reserved | unit returned |
| A13 | A 90-day pass in its second month, and after it ends | fresh quota every 30 days; then denied |
| A14 | A pass bought during a subscription | quota is not doubled; the pass takes over when the subscription ends |
| A15 | The process dies after reserving | unit freed after 15 minutes, same request may retry |

The second review found real bugs in the first version of this model: passes had one quota for life, and a crash could lock a request. A13 to A15 come from that. The model shows the rules hold together. It is not proof about a deployment, and it does not cover refresh tokens, devices, alert delivery or admin. The same 15 cases become API tests against the real service in M2 and must pass in staging before M7.

## 4. Threat model (STRIDE)

Severity is for the proposed service. "Left over" is what remains after the defense.

| ID | Threat | Type | Needs | Severity | Defense | Left over | Test |
|---|---|---|---|---|---|---|---|
| T-01 | Edited local plan state or interface | Tampering | the app | Low | Server decides; local plan state is display only | None of value | A01 |
| T-02 | Direct calls to paid endpoints | Elevation | a free account | High | Default deny in one evaluator on every handler | Bugs in a new handler; caught by the coverage test in section 6 | A01 |
| T-03 | Forged, stolen or expired session | Spoofing | malware or a leaked token | High | 256-bit random tokens stored as hashes, short access life, rotation with a 60-second overlap and reuse detection, revoke by device | Malware on the user's own machine can act as them | A02 |
| T-04 | Reading another account's data | Disclosure | an account | High | Owner comes from the session; every query carries the account id; row-level security as a second net | Logic errors in admin queries | A03 |
| T-05 | Racing the quota | Tampering | a paid account | Medium | Reserve inside a transaction before spending | None found in the model | A04 |
| T-06 | Replayed, reordered or forged billing events | Spoofing | network access | High | Raw-body signature, unique event id, state refetched from Stripe | Stripe outage delays changes | A06, A07 |
| T-07 | Fake checkout success | Spoofing | a browser | Low | The redirect only shows "checking" | None | A09 |
| T-08 | Account sharing | Elevation | a friend | Low | Five devices, per-account rate and quota limits | Two people sharing one plan. Accept it | device cap test |
| T-09 | Relay used as a cheap general AI | Elevation | a paid account | High | Fixed prompts and tool schema on the server; structured fields only; output cap | Odd text inside a "posting", limited by quota | schema test |
| T-10 | Prompt injection from a posting | Tampering | a hostile posting | Medium | Existing untrusted-text wrapper kept (`jobwatcher/ai.py:139 (posting_block)`); no tools with side effects; LaTeX check stays on the client | A misleading score | existing AI tests |
| T-11 | Resume text leaks through logs or errors | Disclosure | log access | High | Bodies never logged; error reports scrub request data; canary test | Provider keeps data under its own terms | canary in CI |
| T-12 | Board reader tricked into internal addresses | Elevation | a hostile board | High | Fixed provider hosts only; `safeweb` checks kept; no egress to private ranges | Low | SSRF tests |
| T-13 | A false or hostile posting is sent as an alert | Tampering | control of a listed board | Medium | Links only to the provider or employer host already on file; plain text; company name from our list; daily limit | A fake job on a real board | hostile posting test |
| T-14 | Malicious page drives the extension or local app | Elevation | a visited page | High | No page-to-local path; messages checked by sender and schema ([07](07-browser-extension.md)) | Browser flaws | message fuzz test |
| T-15 | Admin account taken over | Elevation | phishing | Critical | Separate host whose routes check the gate's signed token themselves, passkey or authenticator, fresh check for writes, second gate in front, small powers | Founder's own device | admin tests |
| T-16 | Server secrets leak | Disclosure | host access | Critical | Host secret store, separate keys by environment, restricted Stripe key, written rotation steps | Time to notice | rotation drill |
| T-17 | Free sign-ups flood email or storage | Denial | a script | Medium | Email check, sign-up and send limits, free accounts hold almost nothing | Nuisance | rate test |
| T-18 | Runaway AI or hosting bill | Denial | heavy use or a bug | High | Global daily AI cap, per-account quota, provider spend limit, fixed instance count | Service pauses for the day | cap test |
| T-19 | Compromised update | Tampering | release access | Critical | Published releases only, protected `main` and tags, then signed installers and release files (M6) | Stolen signing identity | refusal cases in issue #123 |
| T-20 | Server down | Denial | none | Medium | Every local feature works without it | Alerts delayed; next pull catches up | outage test |
| T-21 | Paying user forwards alerts | Disclosure | a paid account | Low | Daily limit and terms | Real and accepted | none |
| T-22 | Subpoena or breach of stored data | Disclosure | server access | Medium | Store little: no resumes, no tracker, no mailbox | Email, titles, places, usage counts | data inventory review |

## 5. Authorization design

Four separate ideas that must not be mixed:

| Idea | Question | Where |
|---|---|---|
| Authentication | Who is calling? | Identity provider, then Pathfinder's session |
| Ownership | Is this object theirs? | Every query filters by the session's account |
| Entitlement | Does their plan include this, and is any left? | `access(account, feature)` |
| Feature flag | Is it switched on for this release? | Server config; can only turn things off |

Staff roles are a fifth, separate system. A plan never gives a staff permission, and staff status never gives a plan.

**Precedence, first match wins:** account suspended; explicit revoke; live grant (trial, pass, beta, goodwill); subscription in good standing; free defaults. Anything unknown is denied.

**Stable keys:** `alerts.away`, `ai.fit`, `ai.tailor`, `ai.draft`. Plans map to keys and limits in one reviewed table in the API code. Handlers ask for a key and never for a plan name.

```python
# Example only. Not applied anywhere.
@router.post("/v1/ai/fit")
def fit(body: FitRequest, caller: Caller = Depends(session), use: Meter = Depends(meter("ai.fit"))):
    with use.reserve(caller.account_id, key=body.request_id) as unit:   # 403 or 429 before any spend
        result = relay.fit(body)                                        # fixed prompt, server-held key
        unit.commit()
        return result
```

**Quota period.** A subscription uses its billing period. A pass or grant uses 30-day steps from its first day. The two never add up; a paying subscription wins while it lasts.

**Retries.** AI answers are never stored, so a lost answer cannot be replayed. The same request id may run again once, free, within 10 minutes. After that it answers `already_completed`.

**Workers check twice.** A job stores the account id and feature, never "is Pro". The worker calls `access` again just before the costly or visible step. If access ended, the job closes as `skipped_not_entitled`.

**Timing.** The API reads the plan from its own database on each request, so a change takes effect on the next call. The longest acceptable delay from a Stripe change is one hour, set by the hourly reconciliation when webhooks fail. If Stripe is down, the last known state holds until the period end plus 7 days.

### Stripe Entitlements or our own

| | Stripe Entitlements only | Own only | Chosen: Stripe for billing facts, own policy |
|---|---|---|---|
| Quotas, grants, passes, suspension | Needs extra work | Yes | Yes |
| Works when Stripe is down | Only with a cache | Yes | Yes |
| Moving to another processor | Hard | Easy | Easy |
| Extra parts | Few | Few | One projection table |

Stripe sends `entitlements.active_entitlement_summary.updated` when a customer's features change (S-06). It can be added later as a cross-check. It is not needed for one tier (ADR-07).

### Offline licenses

Not built. No paid feature runs offline, so a signed local lease would protect nothing. The app shows the last known plan with its date. If a lease is ever needed, use Ed25519, an audience, a 7-day life and key ids, and accept that a modified client can skip its own check.

## 6. Enforcement coverage

[authorization-coverage.csv](data/authorization-coverage.csv) lists every entry point: 121 local routes, 9 other local entries (CLI, threads, launch handoff) and 30 proposed cloud entries.

- **Local entries never check a plan.** They stay protected by the per-launch token.
- **Every cloud entry names its check.** CI walks the API's route table and fails if a route has neither a declared feature, an ownership rule nor an explicit `public` marker. This is how a forgotten check is caught.

## 7. API contract

| Situation | Status | `code` | What the client does |
|---|---|---|---|
| No or bad session | 401 | `unauthenticated` | Quietly refresh once, then offer sign-in |
| Signed in, plan lacks it | 403 | `entitlement_required` | Explain and link to plans |
| Suspended | 403 | `account_suspended` | Show the support contact |
| Not theirs or missing | 404 | `not_found` | Ordinary not found |
| Same request sent twice | 409 | `in_progress` or `already_completed` | Wait, or start a new request |
| Quota used | 429 | `quota_exhausted` with `resets_at` | Show the reset date and own-key option |
| Too fast | 429 | `rate_limited` with `Retry-After` | Wait and retry |
| App too old for the cloud | 426 | `upgrade_required` | Offer the update; local features carry on |
| Vendor down | 502 | `provider_unavailable` | "Not your plan, try later" |
| Planned pause or cap | 503 | `service_paused` | Same, never an upgrade prompt |

Body: `{"code": "...", "message": "plain words", "request_id": "..."}`. 402 is avoided because its meaning is not settled across clients. The path carries the major version; fields are only added within `v1`; each version is supported for at least 12 months after its successor ships. The client sends its app version for support only, never for access.

## 8. Sequences

### Sign in from the desktop

```mermaid
sequenceDiagram
  participant A as Desktop app
  participant B as System browser
  participant I as Identity provider
  participant C as Pathfinder API
  A->>A: make PKCE verifier and state, listen on 127.0.0.1 random port
  A->>B: open the authorize page
  B->>I: sign in, passkey or MFA
  I->>A: code and state to the loopback address
  A->>I: code and verifier
  I->>A: provider tokens
  A->>C: exchange for a device session
  C->>C: check issuer, audience, signature, expiry
  C->>A: opaque access and refresh tokens
  A->>A: save the refresh token in the OS password store
```

### A paid call

```mermaid
sequenceDiagram
  participant A as Client, possibly modified
  participant C as API
  participant D as Postgres
  participant P as Provider
  A->>C: POST /v1/ai/fit, token, request id
  C->>D: session to account, access(account, ai.fit)
  alt not entitled
    C->>A: 403 entitlement_required
  else entitled
    C->>D: reserve one unit in a transaction
    C->>P: fixed prompt with the server key
    P->>C: result
    C->>D: commit the unit
    C->>A: result
  end
```

### Checkout, renewal and cancellation

```mermaid
sequenceDiagram
  participant W as Account page
  participant C as API
  participant S as Stripe
  participant D as Postgres
  W->>C: start checkout for plan key pro_monthly
  C->>S: create session for this account's customer and an allowlisted price
  S->>W: hosted checkout
  S->>C: signed event
  C->>D: save the event id, answer 200
  C->>S: refetch the subscription
  C->>D: update the projection
  W->>C: poll entitlements until active, then show it
  Note over S,D: renewal, failure and cancellation take the same path
```

### A missed webhook

```mermaid
sequenceDiagram
  participant S as Stripe
  participant C as API
  participant R as Hourly reconcile
  participant D as Postgres
  S--xC: event lost
  R->>S: list subscriptions changed since the last run
  R->>D: compare and correct, record drift
  R->>R: alert if drift is found twice in a row
```

### Offline

```mermaid
sequenceDiagram
  participant A as Desktop app
  participant C as API
  A->>A: scan, review, export need nothing from Pathfinder
  A-xC: plan status cannot be refreshed
  A->>A: show the last known plan and its date
  Note over C: alerts keep going to the phone or email meanwhile
  A->>C: next time online, refresh the status
```

## 9. Security work before real payments

Use OWASP ASVS level 2 as the checklist for sign-in, sessions and access control, and the OWASP API Security list for the API. Neither was re-read for this research, so check the current editions in M1. Book an outside review before M7 if the budget allows (C$1,500 to C$5,000 is a guess); if not, publish a security contact and start with the private beta only.
