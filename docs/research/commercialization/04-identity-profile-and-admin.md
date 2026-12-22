# 04. Identity, profile and admin

## 1. Who needs an account

Nobody who uses Pathfinder today. An account exists only to use the cloud. The sign-in entry sits in Settings and in the Pro explanation, never in the first-run flow.

## 2. Provider comparison

Prices are USD list prices gathered on 2026-12-22 (S-12, S-16). Rows marked * come from vendor comparison pages and need a check on the vendor's own page at sign-up.

| | WorkOS AuthKit | Clerk | Supabase Auth | Auth0 | Self-hosted (Keycloak, Better Auth and similar) |
|---|---|---|---|---|---|
| Free level | 1,000,000 monthly users* | 50,000 returning users, no MFA* | 50,000 monthly users, idle projects pause after a week | 25,000 monthly users, no MFA* | Software is free; hosting and patching are not |
| Cost once MFA and no pausing matter | $0* | $25 a month* | $25 a month | $70 a month and up* | A server plus your time |
| MFA and passkeys | included* | paid plan* | MFA yes; passkeys not checked | paid plan* | varies |
| Hosted sign-in page | yes* | yes* | build your own | yes | varies |
| Native app with PKCE and loopback | **not verified** | **not verified** | not verified | long-standing support (from general knowledge) | Keycloak yes |
| Custom sign-in domain | $99 a month* | not checked | not checked | included on some plans | yours |
| Leaving | export users; password hash export not checked | same | database is yours | export on request | yours |
| Built for | business apps, usable for consumers | consumer web apps on React | apps already on Supabase | everyone | teams with operators |

**Choice (ADR-06):** WorkOS AuthKit, behind a small adapter, **only if a one-day spike passes**: public client, no secret, PKCE, loopback redirect with a random port, refresh rotation, passkey sign-in, user export. If it fails: Clerk, then Auth0. Supabase Auth wins only if Supabase is also chosen as the database, which it is not.

What keeps the exit cheap: Pathfinder's tables hold their own `account.id`, with the provider's subject in a separate mapping table. Sessions after sign-in are Pathfinder's own. Only the adapter and the sign-in page know the vendor.

Why not write our own: password storage, recovery and takeover defense are full-time problems. Pathfinder does issue its own opaque session tokens after the provider has proved who someone is. That is ordinary session handling, not password handling.

## 3. Sessions by surface

| Surface | Sign-in | What is held where | Life |
|---|---|---|---|
| Desktop | System browser, code with PKCE, `127.0.0.1` on a random port, state checked, listener open 5 minutes | Refresh token in the OS password store under a new name beside `jobwatcher/keys.py:21 (SERVICE)`; access token in memory of the Python process. The React page never sees either | Access 15 minutes; refresh 60 days, rotated on each use. Only the app process refreshes, under a file lock, and the previous token works for 60 more seconds, so a lost reply does not sign anyone out. After 60 days offline the person signs in again and loses nothing |
| Account website | Redirect to the provider, code exchanged on the server | HttpOnly, Secure, SameSite=Lax cookie; server-side session | 12 hours idle, 30 days at most |
| Admin website | Same provider, separate application and audience | Separate cookie on a separate host | 30 minutes idle, 8 hours at most, fresh check for writes |
| Extension | None in the first version (it talks to the desktop app). Later: provider flow through the browser's identity API | `chrome.storage.session` | Access 15 minutes |

The website pattern is a backend for the frontend. RFC 10017, published August 2026 as a Best Current Practice, describes that pattern and names the authorization code grant with PKCE as current practice for browser apps (S-21).

Rules:

- No client secret in any shipped app. Exact redirect allowlist; loopback host fixed, port free.
- Check issuer, audience, signature, expiry, state and nonce. Reuse of an old refresh token ends that device's session.
- No password store on this computer: keep the session for this launch only and say so. The `.env` fallback used for API keys is not offered.
- Cookie-authenticated writes need a CSRF token and an Origin check. The API sends no CORS headers except for the extension's fixed origin, later.
- Email change needs a recent sign-in, a link to the new address and a notice to the old one. The Stripe customer email follows.
- Link accounts only after proving control of both. Never merge on a matching email alone.
- "Sign out everywhere" revokes every session at once. Five devices per account; the sixth asks which to remove.

## 4. Profile and account pages

| Page | Shows | Actions | States |
|---|---|---|---|
| Overview | Plan, status, period end, what is included | Upgrade, manage billing | free, active, ending on a date, payment problem, pass with days left, suspended |
| Usage | Fits, tailors, drafts and alerts used, reset date | none | normal, near limit, at limit, unavailable |
| Devices | Label, system, app version, last used day | Remove, sign out everywhere | one, several, limit reached |
| Watches | Titles, places, words, delivery, matches from the last 30 days | Edit, pause, delete | none, active, paused by plan |
| Profile and security | Display name, email, passkeys and MFA link | Edit, change email | unverified, verified |
| Privacy | What is stored, in a list | Download my data, delete account | idle, preparing, ready, scheduled |
| Help | Contact, status | Send a message | none |

Receipts, invoices, card changes and cancellation stay in the billing portal.

**Delete account:** recent sign-in, plain summary, type the email. An active subscription is canceled first, with the refund rule stated. Access ends at once, personal data goes within 30 days, backups expire within 35 more, and billing records stay as long as the law requires. The local app and its data are not touched, and the page says so.

### Where it goes in the current interface

| Today | Proposed |
|---|---|
| `ui/src/screens/settings/catalog.ts:35 (TABS)` | One more category, `account`: "Account and Pro", hint "Optional. Pathfinder works without it" |
| `ui/src/screens/settings/connections.tsx` | Included AI appears as one choice beside own-key providers |
| `ui/src/components/ClaudeConsent.tsx` | Reused for the relay, naming Pathfinder and the AI provider |
| `ui/src/components/Feedback.tsx:142 (Support)` | Unchanged; donations stay |
| `ui/src/router.ts` | New Settings tab address only; no new top-level place |
| `ui/src/components/ui/meter.tsx`, `badge.tsx`, `alert.tsx` | Reused for usage and plan state |

The account website reuses the Kanso tokens and the same components. The Utthana theme is left out until F-04 is settled.

## 5. Admin

A separate small web app on its own host, with its own session, behind an access gate in front of the server (for example Cloudflare Access; price and limits not checked). It shares the API process, so admin routes must verify the gate's signed token themselves and refuse every other host name. Otherwise the hosting provider's default address would be a way around the gate.

**Launch with one role, owner.** The table is the design for later; build the check once, and add roles when a second person joins. There is no admin switch in the desktop app and no master token.

| Permission | Owner | Billing | Support | Auditor |
|---|---|---|---|---|
| Find an account, see plan and usage (email partly hidden) | yes | yes | yes | no |
| Reveal the full email, with a reason | yes | yes | yes | no |
| Give or end a grant, with reason and expiry | yes | yes | no | no |
| Suspend or restore, fresh check | yes | no | no | no |
| Webhook health, queue, service health | yes | yes | yes | yes |
| Replay an event, fresh check | yes | yes | no | no |
| Read the audit log | yes | no | no | yes |
| Change staff roles, fresh check | yes | no | no | no |

**Launch set:** account lookup, grants, suspend, webhook health and replay, audit log. Refunds, invoices and revenue charts stay in Stripe's dashboard. **Later:** feature flags, support notes, an adoption count based on cloud sign-ins only.

**Never:** reading resumes or trackers (the server has none), signing in as a customer, exporting the user list from the browser.

Every write needs a reason, shows what will change, and writes an audit row in the same transaction: actor, action, target, reason, request id, time, before and after. The application's database role may insert audit rows and not change them. Break-glass means the owner's offline recovery codes; using them alerts the owner's email. Rows are deleted after two years by a separate role. Once there is a second person, review roles every quarter.

### Admin screens in words

1. **Search.** One field for email or Stripe customer id. Results show a masked email, plan and status.
2. **Account.** Left: plan, period, grants. Right: usage, devices, last events. Buttons: Give access, Suspend, Open in Stripe.
3. **Give access.** Feature or plan, end date (required, 12 months at most), reason. A sentence sums it up before saving.
4. **Events.** Age of the oldest unhandled event, failures, Replay.
5. **Audit.** Newest first, filter by actor and target.

### Admin acceptance tests

- A Pro customer, and a staff member without the role, get 404 on every admin route.
- A customer cookie is refused on the admin host, and an admin cookie on the customer host.
- A write without a reason, or without a fresh check, is refused and changes nothing.
- An audit row cannot be updated or deleted by the application's database role.
- Removing a role ends that person's session within one minute.

### Numbers, defined once

| Number | Definition |
|---|---|
| Monthly recurring revenue | Active monthly subscriptions at list price less discounts, before fees, without tax. Passes are **not** included |
| Pass revenue | Pass price spread evenly over its 90 days |
| Churn | Subscriptions that ended this month divided by those active on the first. Report "found a job" separately; it is a good ending |
| Conversion | Accounts that paid within 30 days of signing up |
| Failed payments | Renewals still unpaid after the last retry |
