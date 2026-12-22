# Pathfinder: from free app to paid service

Research and plan, 2026-12-22. Baseline commit `45cabe3`. **Status: proposal.** Nothing here has been built, bought, deployed or approved. Not legal, tax or financial advice.

## Executive summary for the founder

**Keep the app free and MIT licensed. Sell one thing it cannot do alone: keep looking while the computer is off.**

1. **You cannot sell the app itself.** It is MIT licensed, public and already forked. Any "Pro" check inside it can be deleted in a minute. So nothing that works today should be locked.
2. **You can sell work done on your server.** A small service reads public job boards every hour and tells Pro customers about a matching job while they are away from the computer. A changed copy of the app gets none of it, because the server decides. A small model of that design passes 15 attack and failure checks; it is not yet a real service.
3. **Start with demand, not code.** There is no evidence yet that anyone would pay. Six weeks and one honest web page can find out before you spend more than 300 hours.
4. **It is cheap to run and slow to build.** Nothing a month at first, about C$65 during a free beta, and about 11 customers at C$14 cover the standing cost. The first payment is 6 to 11 months away at 10 to 12 hours a week.
5. **The hard part is keeping customers.** People leave when they find a job. If a quarter leave each month, 100 paying customers means finding 25 new ones every month.
6. **Fix one thing whatever you decide.** Every merge to `main` is offered to your users as an update today, release or not. Make updates follow published releases first.

## Recommended architecture

```mermaid
flowchart LR
  subgraph PC["User's computer: free, private, works alone"]
    APP[Pathfinder app, MIT] --- DB[(jobs, notes, resume, keys)]
  end
  subgraph CLOUD["Pathfinder service: private code, small"]
    API[API: sign-in, plan check, account pages, admin]
    WRK[Worker: reads job boards, sends alerts]
    PG[(Postgres)]
    API --- PG --- WRK
  end
  APP -->|"token only, no plan claim"| API
  WRK --> BOARDS((Public job boards))
  WRK -->|away alerts| PHONE((Phone or email))
  API <--> STRIPE((Stripe, as legal seller))
  API --> ID((Sign-in provider))
```

One Python service with two processes and one database, on Render behind Cloudflare. Stripe Managed Payments is the legal seller and handles sales tax. The server learns only the titles, places and words a customer chooses to share for alerts. Resumes, notes and the tracker stay on their computer. Diagrams for every level are in [01](01-current-state-audit.md) and [06](06-target-architecture-and-repository.md).

## What is free, what is paid

| Free, on your computer, no account | Pro: C$14 a month, or C$36 for 90 days (prices to test) |
|---|---|
| Everything Pathfinder does today | Cloud Watch: alerts for new matching jobs while the computer is off |
| AI with your own key or Ollama | Up to 5 watches, by email or phone |
| Export, updates, security fixes | Later: included AI, no key needed |

Paywalls that **cannot** be enforced and are not proposed: company counts, scheduled scans, match scores, stats, themes, export, own-key AI. Full matrix: [29 features](data/feature-entitlements.csv).

## Money

CAD a month, typical use, before income tax and before paying you. Details and the high-use case: [09](09-cloud-cost-and-unit-economics.md).

| Customers | Revenue | All costs | Left over |
|---|---|---|---|
| 0, free beta | 0 | 65 | -65 |
| 10 | 140 | 143 | -3 |
| 100 | 1,400 | 576 | 824 |
| 1,000 | 14,000 | 3,637 | 10,363 |

One-time costs before the first payment: C$1,260 to C$11,100, mostly legal and tax advice. These are guesses until you have quotes.

## Top risks

| ID | Risk | What to do |
|---|---|---|
| R-01 | Nobody pays, or customers leave faster than they arrive | Demand gate before building; stop rules in [13](13-implementation-roadmap.md) |
| R-02 | Job boards' terms forbid a paid central reader | Read them first (BL-05); if so, lead with Included AI |
| R-03 | A bad or stolen release reaches every user | Updates from published releases, protected `main`, then signed installers |
| R-04 | Rights are unclear: name, one theme, agreements, AI-written code | Settle in M0, with counsel where needed |
| R-05 | The service leaks personal data | Store almost none; no resumes; tests that prove logs are clean |

## Decide first

Full list with reasons: [14](14-decisions-and-open-questions.md).

1. **D-14** Should this research stay in a public repository? Decide now, and do not merge it to `main` before that.
2. **D-01** Keep the app MIT and sell a separate service. *Recommended: yes.*
3. **D-02** What demand is enough. *Recommended: 40 sign-ups and 10 who agree to a call or paid beta in 6 weeks.*
4. **D-03** First paid feature. *Recommended: Cloud Watch.*
5. **D-05** Who handles sales tax. *Recommended: Stripe Managed Payments.*

## Go or no-go

**Go** for M0: clear rights, make updates follow releases, test demand. **No-go** for payments. None of the 14 launch gates is met yet ([list](13-implementation-roadmap.md#4-gono-go-for-real-payments)).

## Documents

| | |
|---|---|
| [01 Current state audit](01-current-state-audit.md) | What exists, with evidence and 21 findings |
| [02 Commercial model and licensing](02-commercial-model-and-licensing.md) | License history, tiers, prices to test |
| [03 Security and entitlements](03-security-and-entitlements.md) | Threat model, enforcement, sequences |
| [04 Identity, profile and admin](04-identity-profile-and-admin.md) | Sign-in providers, sessions, roles |
| [05 Stripe and business](05-stripe-billing-and-business.md) | States, webhooks, tax, checklists |
| [06 Target architecture and repository](06-target-architecture-and-repository.md) | Options, diagrams, extraction |
| [07 Browser extension](07-browser-extension.md) | Scope, permissions, bridge |
| [08 Data, privacy and reliability](08-data-privacy-and-reliability.md) | Data model, sync, backups |
| [09 Cost and unit economics](09-cloud-cost-and-unit-economics.md) | Stacks, scenarios, limits |
| [10 Docker, infrastructure, CI/CD](10-docker-terraform-and-cicd.md) | Environments, examples, runbooks |
| [11 Desktop packaging](11-desktop-packaging-and-updates.md) | Signing, installers, moving from source |
| [12 Monetization UX](12-monetization-ux.md) | Places, states, copy |
| [13 Roadmap](13-implementation-roadmap.md) | Milestones, tests, launch gates |
| [14 Decisions](14-decisions-and-open-questions.md) | Approvals, decision records, open questions |
| [15 Implementation prompt](15-implementation-agent-handoff.md) | For a coding agent, after approval |
| [Sources](sources.md) | What was read, how far, what was not |
| [Progress](PROGRESS.md) | Tracker and review log |
| [Data](data/) and [evidence](evidence/) | Tables as CSV; two small example scripts |

Finding, threat, risk, feature, backlog, decision and question ids (F, T, R, FT, BL, D, Q) are stable across all files.
