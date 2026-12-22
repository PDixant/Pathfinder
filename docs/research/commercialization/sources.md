# Sources

Repository baseline: `45cabe3bd5e0079cfb82f0d280e88fd782f660aa`, read 2026-12-22. External pages were retrieved on 2026-12-22.

**How far each source was read.** "Page" means the page was fetched and read through a reader tool. "Excerpt" means only the search result's extract was seen. Prices from excerpts must be checked on the vendor's page before anyone signs up. "Confidence" is about the source, not about how fully it was read: high means the vendor or authority itself.

| ID | Source | Read | Used for | Confidence |
|---|---|---|---|---|
| S-01 | [Stripe Canada pricing](https://www.stripe.com/en-ca/pricing), [payments pricing](https://stripe.com/en-ca/payments/pricing), [fee disclosures](https://stripe.com/legal/ca-required-regulatory-disclosures) | Excerpt | 2.9% + C$0.30, 0.8% international, 2% conversion, C$15 dispute | High |
| S-02 | [Stripe pricing](https://stripe.com/pricing?region=canada) | Page; it showed the **US** version | Billing 0.7%, Tax 0.5%, Managed Payments 3.5% | Medium for Canada |
| S-03 | [Managed Payments](https://stripe.com/en-cy/managed-payments), [Canadian pricing page](https://stripe.com/en-ca/managed-payments/pricing) | Excerpt | 3.5% on top of standard fees; what it covers | High |
| S-04 | [Managed Payments eligibility](https://docs.stripe.com/payments/managed-payments/eligibility) | Page | Canada listed as a business location; tax codes; exclusions; refunds within 60 days | High |
| S-05 | [Managed Payments overview](https://docs.stripe.com/managed-payments), [how it works](https://docs.stripe.com/payments/managed-payments/how-it-works) | Excerpt | More than 80 countries; Checkout support | High |
| S-06 | [Webhooks with subscriptions](https://docs.stripe.com/billing/subscriptions/webhooks) | Excerpt | Event names and meaning | High |
| S-07 | [How subscriptions work](https://docs.stripe.com/billing/subscriptions/overview) | Excerpt | States; revoke at `unpaid` | High |
| S-08 | [Pause subscriptions](https://docs.stripe.com/billing/subscriptions/pause) | Excerpt | Paused and resumed events | High |
| S-09 | [CRA: when to register for GST/HST](https://www.canada.ca/en/revenue-agency/services/tax/businesses/topics/gst-hst-businesses/when-register-charge) | Excerpt | C$30,000 over four quarters | High |
| S-10 | [Revenu Quebec: small suppliers](https://www.revenuquebec.ca/en/citizens/consumption-taxes/taxable-zero-rated-or-tax-exempt-goods-and-services/gst-and-qst/other-situations/details-concerning-small-suppliers/) | Excerpt | Worldwide and associates' sales count | High |
| S-11 | [Bank of Canada daily digest](https://www.bankofcanada.ca/rates/daily-digest/) | Excerpt | 1.4426 on 2026-12-18 | High |
| S-12 | [Supabase pricing](https://supabase.com/pricing.md), [billing](https://supabase.com/docs/guides/platform/billing-on-supabase) | Excerpt | Free 50,000 users, pause after a week, Pro US$25 | High |
| S-13 | [Cloudflare Workers pricing](https://developers.cloudflare.com/workers/platform/pricing/), [D1 pricing](https://developers.cloudflare.com/d1/platform/pricing/), [R2 in the price list](https://workers.cloudflare.com/pricing/.md) | Excerpt | US$5 minimum, daily free limits, no egress fee for R2 | High |
| S-14 | [Render: hosting costs for small businesses](https://render.com/articles/how-much-does-cloud-application-hosting-cost-for-small-businesses) | Excerpt | About US$13 for web plus small Postgres, July 2026; free database limits | High |
| S-15 | Third-party Render price reviews: [one](https://jwatte.com/blog/render-com-platform-review/), [two](https://temps.sh/blog/render-pricing-2026), [three](https://xcloud.host/render-pricing-real-cost/), [four](https://deployhandbook.com/pricing/render) | Excerpt | Instance and database sizes; a small server from US$6 | Medium |
| S-16 | Sign-in provider comparisons: [Clerk](https://clerk.com/articles/clerk-pricing-explained), [WorkOS](https://workos.com/blog/auth0-vs-workos-pricing-comparison), [independent, 18 December 2026](https://andrew.ooo/answers/best-auth-providers-for-saas-2026-clerk-auth0-workos-supabase/) | Excerpt | Free levels and MFA limits. Two of the three are written by a competitor in the table | Medium |
| S-17 | Claude API prices: [November 2026 summary](https://www.morphllm.com/anthropic-claude-api-pricing), [Haiku 5.5](https://apidog.com/blog/claude-haiku-5-5-pricing/), [Sonnet 5.5](https://apidog.com/blog/claude-sonnet-5-5-pricing/) | Excerpt | Cost per call. The [official page](https://platform.claude.com/docs/en/about-claude/pricing) appeared without its table | Medium |
| S-18 | [Apple: program enrollment](https://developer.apple.com/help/account/membership/program-enrollment/) | Excerpt | US$99 a year | High |
| S-19 | [Microsoft: signing options](https://learn.microsoft.com/en-sg/windows/msix/package/signing-package-overview) | Excerpt | About US$10 a month; SmartScreen reputation takes weeks | High |
| S-20 | [Microsoft Q&A on individual identity](https://learn.microsoft.com/en-us/answers/questions/5810735/cant-create-a-new-trusted-signing-individual-ident) | Excerpt | Individuals in the US and Canada. The accepted answer was generated by AI | Low |
| S-21 | [RFC 10017, OAuth 2.0 for Browser-Based Applications](https://datatracker.ietf.org/doc/rfc10017/) | Excerpt | Best Current Practice, August 2026; code grant with PKCE; backend pattern | High for status, medium for detail |
| S-22 | [Prices read 30 November 2026](https://gravity.fast/blog/huntr-alternatives/), [second source](https://www.flashfirejobs.com/blog/huntr-alternatives) | Excerpt | Teal, Huntr, Simplify and Careerflow prices. Both authors sell competing products | Medium |
| S-23 | [Consumer Protection BC: subscription contracts](https://www.consumerprotectionbc.ca/consumer-help/subscription-contracts/), [cancellation form](https://www.consumerprotectionbc.ca/wordpress/wp-content/uploads/2026/07/Aug-Subscription-Services-Contract-Cancellation.pdf) | Excerpt | Renewal notice and cancellation rights; 60-day distinction | Medium |
| S-24 | [Osler: evolving consumer protection laws](https://www.osler.com/en/insights/reports/2025-legal-outlook/evolving-consumer-protection-laws-will-affect-suppliers/) | Excerpt | Ontario and BC renewal rules | Medium |
| S-25 | [Churnkey guide to Canada](https://churnkey.co/guides/canada-subscription-cancellation-law), [Quebec](https://churnkey.co/guides/quebec-consumer-protection-act) | Excerpt | Ontario notice, Quebec Bill 10. A vendor's blog, not legal authority | Low |
| S-26 | [A commercial scraper's summary of source terms](https://apify.com/factpipe/ats-jobs-scraper) | Excerpt | Claims about Greenhouse, Lever and Ashby. An interested party; not a substitute for BL-05 | Low |
| S-27 | [Hosting comparison](https://devtoolpicks.com/blog/railway-alternatives-priced) | Excerpt | Render, Fly.io and Koyeb totals | Medium |

## Not retrieved

The following starting points in the brief were **not** opened, so statements that rest on them are general knowledge and are marked that way where they appear: OSI definition and FAQ; RFC 8252 and RFC 9700; OWASP ASVS and API Security; Stripe Tax, Entitlements and Checkout guides; Chrome Manifest V3, remote code and store policy pages; Apple's notarization guide; Docker Compose; Terraform state; Electron signing. Vendor pages for Google Cloud Run, Railway, Fly.io, Hetzner, DigitalOcean, Neon, email senders and error tracking were not opened either. The terms of Greenhouse, Ashby and Lever, the license of the open company list, and the privacy law texts were not read.

## Repository evidence

| Finding | Files |
|---|---|
| License and rights | `LICENSE`, `README.md:368`, `git log -- LICENSE` |
| Local API and protections | `jobwatcher/server.py`, `jobwatcher/api_*.py` |
| Updates and releases | `jobwatcher/updates.py`, `jobwatcher/update_archive.py`, `jobwatcher/maintenance.py`, `.github/workflows/` |
| Readers | `jobwatcher/boards.py`, `jobwatcher/website.py`, `jobwatcher/systems.py` |
| Secrets | `jobwatcher/keys.py` (structure only; no value was read) |
| Dependencies | `pyproject.toml`, `requirements*.txt`, `ui/package-lock.json`, installed metadata |

## Checks run

| Check | Result |
|---|---|
| Synthetic entitlement model | 15 of 15 passed after three bugs were fixed |
| Cost model | Reproduces [09](09-cloud-cost-and-unit-economics.md) and [cost-scenarios.csv](data/cost-scenarios.csv) |
| Cited paths, lines and symbols against the baseline | Every one resolved, by script |
| Mermaid diagrams | All parsed |
| Pathfinder's own test suite, unchanged, Python 3.13 on Linux | 787 passed, 9 skipped |
| Update rule of v1.10.0 on proposed paths | Root folders refused; `docs/`, `jobwatcher/` and `ui/` accepted |
