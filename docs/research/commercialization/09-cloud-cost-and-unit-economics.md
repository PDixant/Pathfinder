# 09. Cloud cost and unit economics

All results come from [evidence/cost_model.py](evidence/cost_model.py). Inputs, sources and what was not verified are in [cost-inputs.csv](data/cost-inputs.csv). CAD at 1.45 per US dollar; the Bank of Canada rate on 2026-12-18 was 1.4426 (S-11). Estimates, not quotes.

## 1. Stacks compared

| | 1. Render and Cloudflare | 2. Cloudflare only | 3. One small server with Compose | 4. Supabase plus a container host |
|---|---|---|---|---|
| Parts | API, worker, Postgres; DNS, static files | Workers, D1, Queues, R2 | A virtual server, own Postgres | Database and auth, plus API and worker |
| Entry price a month | US$13 for one instance and a small database (S-14); US$21.50 with worker and 5 GB | US$5 minimum (S-13) | about US$6 and up (S-15, not checked at the vendor) | US$25 (S-12) plus the container host |
| Reuses the Python readers | yes | **no** | yes | yes |
| Patching the system | theirs | theirs | **yours** | theirs |
| Sleeps when idle | not on paid instances | no servers to sleep | no | not on Pro; free projects pause after a week (S-12) |
| Free tier fit for payments | no: free instances sleep, free database expires (S-14, S-15) | limits reset daily and then return errors (S-13) | none | no |
| Bill shape | fixed steps, some bandwidth charge | usage, no hard cap found | fixed | base plus usage |
| Leaving | container and standard Postgres | rewrite | easy | container and standard Postgres |

Google Cloud Run, Railway, Fly.io, Hetzner and Neon were considered from general knowledge or third-party comparisons only. A comparison dated 2026 put a small app plus database at about US$35 on Render, US$46 on Fly.io and US$59 on Koyeb with a 1 GB database and heavier traffic (S-27).

**Choice (ADR-04):** stack 1. It is not the cheapest. It costs a few dollars more a month and saves the founder from rewriting readers (2) or being a system administrator (3). **Fallback:** the same containers on a DigitalOcean region in Canada if residency becomes a selling point (region and prices to be checked). **Up:** bigger instances first, a second API instance next, then the splits in [06](06-target-architecture-and-repository.md).

## 2. Cost before any customer

| Stage | Monthly | What it covers |
|---|---|---|
| M0 to M2: building | **C$0** | Local containers, free developer tiers. Optional domain at C$20 a year |
| M3 to M4: one hosted test setup | **up to C$31** | API, worker and small database; suspend it between uses |
| M5 to M7: free beta | **about C$65** | C$37 hosting for beta and part-time staging, C$28 for signing and domain spread over the year |
| First 10 customers | **about C$113 standing** | C$37 hosting, C$76 for signing, domain, bookkeeping and a business account |

| One-time before the first payment | Range | Basis |
|---|---|---|
| Business registration | C$60 to C$500 | guess |
| Legal text review | C$1,000 to C$4,000 | guess |
| Accountant's advice | C$200 to C$600 | guess |
| Name search help, if needed | C$0 to C$1,000 | guess |
| Security review, optional | C$0 to C$5,000 | guess |
| **Total** | **C$1,260 to C$11,100** | Lawyers, not servers, are the real startup cost |

Also budget for things people forget: coding agent subscriptions you already pay for, access to a Mac for testing, and sales tax on vendor bills. The suggested C$3,000 one-time ceiling (D-10) covers registration, the accountant, signing and a short legal review. It does **not** cover an outside security review or a contested name.

## 3. Monthly scenarios at C$14

Everyone pays monthly. "Typical" is 120 fits, 8 tailored resumes and 10 drafts each. "High" is every customer using every quota at the largest allowed size, which is a stress test and not a forecast.

| Customers | Revenue | Hosting and email | Fixed, spread | AI | Payment fees | Refunds | **Left over, typical** | **Left over, high** | Support hours |
|---|---|---|---|---|---|---|---|---|---|
| 0, free beta | 0 | 37 | 28 | 0 | 0 | 0 | **-65** | -65 | 0 |
| 10 | 140 | 38 | 76 | 7 | 17 | 4 | **-3** | -53 | 0.2 |
| 100 | 1,400 | 131 | 160 | 73 | 170 | 42 | **824** | 323 | 1.7 |
| 1,000 | 14,000 | 371 | 418 | 730 | 1,697 | 420 | **10,363** | 5,352 | 17 |
| 10,000 | 140,000 | 1,834 | 1,460 | 7,301 | 16,971 | 4,200 | **108,234** | 58,115 | 167 |

CAD a month, before income tax and before paying anyone, including you. Sales tax is excluded from revenue; it only raises percentage fees. The 10,000 row is far outside anything there is evidence for: at that size there would be staff, and support alone is a full-time job.

"Hosting and email" assumes 45 messages a customer a month at US$0.001 each, a guess until an email vendor is chosen. Free accounts cost almost nothing, because free means local. An account without a plan is a few database rows.

**Uncertainty.** Hosting at 0 to 100 customers is within about 30%. AI depends on real use, which is unknown. The number of customers is the only figure that really matters, and it is the least known.

## 4. Per customer

| | C$9 | **C$14** | C$19 |
|---|---|---|---|
| Payment fees with Managed Payments | C$1.21 (13.5%) | C$1.70 (12.1%) | C$2.18 (11.5%) |
| Payment fees doing tax yourself | C$0.92 | C$1.24 | C$1.55 |
| Left per customer, typical AI | C$6.72 | **C$11.09** | C$15.45 |
| Left per customer, full quota | C$1.71 | C$6.08 | C$10.44 |
| Customers to cover C$113 standing cost, typical | 17 | **11** | 8 |
| Same, full quota | 67 | 19 | 11 |

At C$9 one heavy user eats most of the margin, so do not go below C$12 a month with Included AI in the plan.

The 90-day pass at C$36 is C$12 a month. It leaves C$9.57 a month at typical use and C$4.56 at full quota, paid up front.

What if the guesses are wrong? With 10% refunds, C$14 leaves C$10.11 per customer and the picture holds. With 5 minutes of support per customer, 1,000 customers need 83 hours a month, which is half a job. The model charges 2% currency conversion on foreign customers even though the first price is in CAD only, so fees are slightly overstated.

### The number to take seriously: churn

People stop when they find a job. If 25% leave each month (a guess), then:

- customers you can hold = new customers a month divided by 0.25
- to hold 100 paying customers you need **25 new ones every month**
- about 517 customers would leave C$5,000 a month before tax; holding them needs roughly **130 new ones every month**

That is a marketing problem, not an infrastructure problem. The M0 test exists to learn whether that flow of people is realistic.

## 5. Who pays for AI and search

| | Own key (today) | Included |
|---|---|---|
| Cost to Pathfinder | none | C$0.73 typical, C$5.74 worst case per customer |
| Privacy | straight from the user to their provider | through our server's memory |
| Setup | account, card and key at a provider | none |
| Abuse risk | none to us | quota, fixed prompts, daily cap |

Cost per call: US$0.0014 for a fit score and US$0.0015 for a draft on Claude Haiku 5.5, and US$0.04 for a tailored resume on Claude Sonnet 5.5 (S-17, and assumed token counts). Test quality on the smaller model before promising it. Web search and recruiter credits stay on the user's own key.

## 6. Spending limits

| Risk | Limit |
|---|---|
| AI bill | Per-account quota; output cap; a global daily cap of US$5 or US$0.20 per customer, whichever is higher, checked before each call; prepaid credit or a spend limit at the provider |
| Hosting | Fixed instance count, no autoscaling; one worker; alerts at 50% and 80% of the ceiling in D-10 |
| Bandwidth | The service sends small JSON answers and messages; installers stay on GitHub |
| Database growth | Closed postings deleted after 30 days; descriptions kept once |
| Email and ntfy | At most 5 digests a day per account; an overall cap of 10 a day per customer. At a personal cap, the message says so and links to the list |
| Fraud and disputes | Stripe's checks; no quota beyond day one's share for the first 24 hours |

At the global cap the service pauses Included AI and says so. It never turns into an open bill. The cap is above what every customer using a full quota would cost (US$0.13 a day each), so honest use never hits it. Worst AI month in the beta: US$150, or about C$220.

## 7. By hand or automatic

| By hand at first | Automatic from day one |
|---|---|
| Refunds, goodwill grants, support replies | Webhooks, reconciliation, expiry |
| Bookkeeping export | Backups and purge |
| Production deploy approval | Tests, scans, image build |
| Release signing approval | Uptime, spend and backup alerts |
