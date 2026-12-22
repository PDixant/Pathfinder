# 08. Data, privacy and reliability

## 1. What the cloud would store

Proposed tables. None exist. Names are suggestions.

```mermaid
erDiagram
  account ||--o{ identity_link : has
  account ||--o{ device_session : has
  account ||--o| billing_customer : has
  billing_customer ||--o{ subscription : has
  account ||--o{ entitlement_grant : has
  account ||--o{ usage_ledger : has
  account ||--o{ watch : has
  watch ||--o{ delivery : sends
  source_board ||--o{ posting : lists
  posting ||--o{ delivery : about
  staff_role }o--|| account : given_to
  account {
    uuid id PK
    text email
    text status
    timestamptz delete_after
  }
  identity_link {
    text provider PK
    text subject PK
    uuid account_id FK
  }
  device_session {
    uuid id PK
    uuid account_id FK
    bytes refresh_hash UK
    uuid family_id
    text label
    timestamptz expires_at
    timestamptz revoked_at
  }
  billing_customer {
    uuid account_id PK
    text stripe_customer_id UK
  }
  subscription {
    text stripe_subscription_id PK
    uuid account_id FK
    text plan_key
    text status
    timestamptz period_start
    timestamptz period_end
    timestamptz grace_until
  }
  entitlement_grant {
    uuid id PK
    uuid account_id FK
    text plan_or_feature
    text kind
    text reason
    timestamptz expires_at
  }
  usage_ledger {
    uuid id PK
    uuid account_id FK
    text feature
    date period_start
    text state
    text idempotency_key
  }
  watch {
    uuid id PK
    uuid account_id FK
    jsonb titles
    jsonb places
    jsonb words
    text delivery_address
  }
  delivery {
    uuid watch_id FK
    text posting_key FK
    text state
  }
  source_board {
    text provider PK
    text slug PK
    timestamptz last_complete
  }
  posting {
    text key PK
    text provider FK
    text title
    jsonb locations
    timestamptz closed_at
  }
  staff_role {
    uuid account_id FK
    text role
  }
```

Tables without a customer link: `webhook_inbox` (event id unique, type, state), `job_queue`, `admin_audit` (append only).

| Rule | Detail |
|---|---|
| Uniqueness that prevents bugs | `stripe_customer_id`; provider and subject; event id; account, feature and idempotency key; watch and posting |
| Indexes | Ledger by account, feature and period; queue by state and next try; postings by closed date |
| Time | UTC everywhere. A usage month follows the billing period, not the calendar |
| Source of truth | Money: Stripe. Who someone is: identity provider. Access: our policy plus the projection. Search history and notes: the user's computer |
| Tenancy | Account id in every query, tested with two accounts on every route. Row-level security is a good second net; add it before the first business customer |
| Database roles | API, worker, migration and read-only are separate. The API role cannot change audit rows or the schema |
| Migrations | Add first, use next, remove at least one release later |

## 2. What stays on the computer

Resumes, notes, applied dates, contacts, drafts, connections, keys and the usage log. The table with evidence, minimum sent and retention is [data-classification.csv](data/data-classification.csv).

| Capability | Now | Proposed | Why | Minimum sent | Cost | Enforceable | Offline |
|---|---|---|---|---|---|---|---|
| Scans, rules, ranking | local | local | Private, free to run | nothing | none | no | saved data yes |
| Tracker, notes, export | local | local | It is their record | nothing | none | no | yes |
| Own-key AI | local to provider | same | Free today | nothing | none | no | Ollama |
| Cloud Watch alerts | none | cloud | Runs while the computer is off | chosen titles, places and words, and where to send | shared reading, small messages | yes | alerts arrive on the phone |
| Included AI | none | cloud, in memory | Key and quota must be on the server | the request itself | per call | yes | no |
| Recruiter lookup | local with own key | local | Hosting it makes us a supplier of personal data | nothing | none | no | no |

## 3. The AI relay (M8)

- Request and response live in memory only. No body in logs, traces, error reports, the queue or the ledger. A canary phrase in a CI test proves it.
- The provider still receives the text. Its retention and training terms must be read and quoted in the privacy policy before M8. They were not read here.
- Consent is asked again and names both Pathfinder and the provider. Consent for the user's own key does not carry over. The current record is a dated flag (`jobwatcher/ai.py:247 (give_consent)`), so the relay gets a new one.
- Own key and Ollama stay one click away in the same list.

## 4. Privacy duties

General knowledge unless cited; **counsel** confirms.

| Topic | Plan |
|---|---|
| Canada, federal law | Consent that people understand, limited use, access and correction, safeguards, breach records and notices, a named contact (the founder) |
| Quebec | Extra duties, including an assessment before personal data leaves the province. Either do it or say at sign-up that Quebec is not served yet |
| Europe and the UK | Not marketed to at launch. Adding them needs a lawful basis record, a processor list and possibly a representative |
| Where data sits | United States at launch, stated plainly. A Canadian region is the fallback stack |
| Processors | Render, Cloudflare, WorkOS, Stripe, email sender, AI provider from M8. Listed publicly with what each gets |
| Access and export | JSON download of everything held, within minutes |
| Deletion | 30 days live, 35 more in backups. A deletion list is replayed after any restore |
| Young people | 18 and over for cloud accounts |
| Cookies | Sign-in only. No ad or analytics trackers on the account site |

### If something leaks

1. Stop it: revoke keys and sessions, pause the feature.
2. Write down what is known with times.
3. Decide with counsel whether people and the regulator must be told, and tell them quickly in plain words.
4. Fix, test, publish what happened.

Keep a contact list and a draft notice before M7.

## 5. Sync: not now

Sync is the most expensive thing on the wish list and nobody has asked for it yet (ADR-12). It would need a change log and stable ids in `postings.db`, which stores each job as one JSON value today (`jobwatcher/tracked.py:39 (jobs)`), rules for two computers editing one job, deletion markers and recovery.

If at least 20% of Pro customers ask:

- Opt in by category: applications first; never keys, resumes or contacts.
- Change records per field with a device id and a counter. Newest wins for status and dates; notes keep both versions.
- Deletion markers for 180 days. A device away longer starts from a fresh copy.
- Encrypt on the device with a key the server never sees. That gives up web access and server search. Call it end-to-end encrypted only if that is really how it is built, and warn that a lost recovery key means lost cloud data.
- Until then: a one-file backup and restore in the app, free. It solves "new laptop" for a small fraction of the work.

## 6. Reliability

| Target | Launch value | Reason |
|---|---|---|
| Availability, sign-in and API | 99.5% a month (about 3.6 hours down) | One instance, one person |
| Time since a board was read | under 90 minutes, 95% of the time | Hourly reads; unproven until measured |
| Alert delay after we see a posting | under 20 minutes, 95% | Digest window is 15 minutes |
| Data loss after a disaster (RPO) | 24 hours; billing is rebuilt from Stripe | Daily dump |
| Time to recover (RTO) | 8 waking hours | One person, no night shift |

Backups: the host's own, plus a nightly encrypted dump to object storage in a separate account, kept 35 days. Restore to an empty database every quarter and write down how long it took. A backup that has never been restored does not count.

### Watch these, and nothing else at first

| Signal | Alert when | First step |
|---|---|---|
| Uptime check on `/v1/health` | 2 failures in 5 minutes | Host status page, then roll back |
| Oldest unhandled Stripe event | over 15 minutes | Admin events page, replay |
| Differences found by reconciliation | same account twice | Compare with Stripe, open a bug |
| Oldest board read | over 3 hours | Worker log, provider status |
| Queue wait | over 10 minutes | Restart the worker |
| Error rate | over 2% for 10 minutes | Latest deploy |
| AI spend today | 70% of the cap | Look for one heavy account |
| Database size | 75% | Purge job, then a bigger plan |
| Last good backup | older than 26 hours | Run by hand |

Logs hold time, route pattern, status, duration, request id and a one-way account tag. No email, address, body, search title or full URL. Kept 14 days. Metrics never use an account as a label.

### When a vendor fails

| Down | Effect | Behavior |
|---|---|---|
| Everything of ours | No sign-in or alerts | Account page says so; the desktop app works as always |
| Stripe | No purchases or changes | Current access holds to the period end plus 7 days |
| Identity provider | No new sign-ins | Existing device sessions keep working |
| AI provider | No Included AI | Unit returned, own-key option shown |
| A job board | That provider is stale | Circuit opens after 5 failures; local scans still try it |
| Email | Late alerts | Retry for 6 hours, then drop alerts older than a day |

Limits: 60 requests a minute per account, 10 sign-in attempts a minute per address, 30 seconds per request except AI at 120.

## 7. Incident card

Who: the founder. Where: status page and pinned issue. Order: protect data, protect money, restore service, explain. Billing mistakes in the customer's disfavor are refunded the same day. Every incident ends with one written change.
