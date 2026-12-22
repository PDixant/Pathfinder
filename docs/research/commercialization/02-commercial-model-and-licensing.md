# 02. Commercial model and licensing

Not legal advice. Questions marked **Counsel** need a lawyer before money changes hands.

## 1. What the license history allows

- The first commit is dated 2026-11-09. `LICENSE` (MIT) was added on 2026-11-22 in commit `992f8f5`. Three public forks exist.
- MIT lets anyone use, change, sublicense and sell the copies they received, provided the notice stays. Rights already granted cannot be taken back.
- Making the repository private would not reach forks, ZIPs or releases already downloaded. It would mainly cost trust.
- New code can carry a different license. A new private service never has to be published.
- Commits on `main` come from the founder and automated agents (F-02), so there is no known outside contributor to ask. Add a short contribution statement (a Developer Certificate of Origin line in `CONTRIBUTING.md`) before accepting outside code.

**Counsel:** ownership of AI-assisted code; any employer, school or client claim (F-03); the scope of the Utthana permission (F-04); name clearance (F-19); terms and privacy policy; whether the design languages published under MIT should stay so.

## 2. Models compared

| Model | Fit with the facts | Enforceable value | Trust cost | Upkeep for one person | Verdict |
|---|---|---|---|---|---|
| Open client, private paid service | Matches MIT history | High: server work | Low | Medium | **Chosen (ADR-01)** |
| Open core with paid local modules | Possible for new modules | Low: a local check can be removed | Medium | Higher: two builds | Rejected |
| Dual license | Needs business buyers who dislike MIT; there are none | Low | Medium | Medium | Rejected |
| Make future client code source-available | Legal for new code only | Low | High: "open source" claim ends | Medium | Rejected for now; never describe it as open source if it is ever done |
| Donations only | Already in place through GitHub Sponsors | None | None | None | Keep beside Pro |

## 3. What people could pay for

The full 29-row matrix is [feature-entitlements.csv](data/feature-entitlements.csv). Classes:

- **A** free and local. **B** paid local convenience, explicitly bypassable. **C** paid server capability. **D** paid and metered. **E** account and staff functions. **F** future or unproven.

| Class | Features |
|---|---|
| A | FT-01 to FT-21: everything Pathfinder does today, including own-key AI, outreach, export, stats and themes. Also the extension's save action (FT-26) |
| B | **None, on purpose.** A local gate on MIT code is one edit away from gone, and it would take something away from current users |
| C | FT-23 Cloud Watch: the server watches job boards and sends alerts |
| D | FT-24 Included AI |
| E | FT-25 account, FT-27 admin |
| F | FT-22 server feed inside the app, FT-28 sync, FT-29 team plan |

The brief suggested weighing gates on company counts, scheduled refresh and advanced reporting. All three run on the user's machine with the user's connection, so the recommendation is to gate none of them.

### Why Cloud Watch comes first

| | Cloud Watch | Included AI |
|---|---|---|
| Can a local copy do it? | No. The computer is off | Yes, with an API key |
| Sensitive data needed | The titles, places and words the person chooses to share | The resume |
| Cost per customer | Close to zero, shared | C$0.73 typical, C$5.74 at full quota |
| Main risk | Job source terms (BL-05) | Privacy duties, easy to copy |
| Build effort | Larger | Smaller |

**What Cloud Watch is, and is not.** When the computer comes back on, the free app reads every job that is still open. So the paid value is not "more jobs". It is **hearing about a job within about an hour while away**, and being able to apply early. An earlier draft also sold jobs that opened and closed in the meantime. That was dropped: nobody can apply to a closed job.

If BL-05 finds that the sources forbid it, the order flips and Included AI goes first. The first milestones are the same either way.

### Shared catalog or per-user reading

A shared catalog sends each source one request per interval instead of one per user, so it is kinder to sources and cheaper. Limits for the server reader: documented public job board APIs only, starting with Greenhouse, Ashby and Lever; one named user agent with a contact page; at most one request a second per provider; stop on 429; delete closed postings after 30 days; link to the employer's own page; remove an employer on request. Third-party listings repeat claims that these APIs are public and may be reused (S-26). The primary terms were **not** read in this research, so BL-05 is a hard gate.

## 4. Plans and prices to test

All prices are guesses to test, not findings.

| | Free | Pro monthly | Pro 90-day pass |
|---|---|---|---|
| Price hypothesis | C$0 | **C$14 a month** | **C$36 once, does not renew** |
| Everything in the app today | yes | yes | yes |
| Account needed | no | yes | yes |
| Cloud Watch alerts | no | yes, 5 watches | yes, 5 watches |
| Included AI (from M8) | own key or Ollama | 300 fit, 30 tailor, 60 drafts a month | same per 30 days |

Why two ways to pay for one tier:

- A job search ends. Competitors already sell short periods: Teal sells 7, 30 and 90 days at US$13, US$29 and US$79, and Huntr sells 1, 3 and 6 months at US$40, US$90 and US$160 (S-22). The pass works out at C$12 a month, the lowest price that still covers heavy AI use ([09](09-cloud-cost-and-unit-economics.md)). C$14 is roughly a third of Teal's monthly price, which suits an unknown product with one main paid benefit.
- A pass that ends by itself needs no cancellation and avoids the renewal notices some provinces require for longer terms (S-23, S-25).
- Annual plans are rejected for launch: few people plan a year of job hunting, and refunds would follow.

| Option | Outcome |
|---|---|
| Free plus one Pro tier | **Chosen (ADR-09)** |
| Three tiers | Rejected until two groups of customers clearly want different things |
| Usage credits | Rejected: hard to explain, creates stored value to refund |
| Free trial | 7 days, no card, one per account, from M7. No automatic conversion |
| Grandfathering | Nothing is removed from anyone, so nothing to grandfather. Beta testers get a 12-month grant. One exception could arise: a theme whose owner refuses commercial use (F-04) |

### Validation before building (M0 gate)

There is no evidence yet that anyone will pay, and local telemetry cannot provide it (F-12). Publish one honest page that says Pro is planned, what it would do and what it would cost, with an email waitlist and a "would you pay this?" question. Do not take money or show a fake checkout. Continue past M1 only if, within six weeks, **at least 40 people join and at least 10 agree to a short call or a paid beta**. The numbers are judgment calls; decide them before publishing (D-02).

## 5. Lifecycle rules

| Event | Rule |
|---|---|
| Cancel | Works at any time in the portal; access runs to the end of the paid period |
| Lapse or downgrade | Alerts stop, Included AI stops. Every posting, note and draft stays. Watches above the free limit (zero) are paused, kept 90 days, then deleted after a notice |
| Refund | Monthly: full refund within 14 days on request. Pass: full within 14 days, then pro rata by unused month. A refund of one charge does not by itself end access; ending access is a separate decision with a reason |
| Price change | New customers first; 30 days of notice for existing ones |
| Old app versions | Keep working locally for good. Only cloud calls can be too old, and they answer `426 upgrade_required` with a link |
| Service shutdown | 90 days of notice, unused time refunded, local app keeps working, export stays open |

Billing configuration (Stripe prices) and feature definitions (plan table in the API) are separate, so a price can change without a release and a feature can move without touching Stripe.
