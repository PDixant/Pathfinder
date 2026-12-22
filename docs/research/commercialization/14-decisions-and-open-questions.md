# 14. Decisions and open questions

## 1. Decisions that need the founder

In the order they block work.

| ID | Decision | Recommended | Why | If you choose otherwise | Needed by |
|---|---|---|---|---|---|
| D-01 | Keep the app MIT and sell a separate service? | **Yes** | Granted rights cannot be taken back; local gates do not hold | Closing future code costs trust and protects little | M0 |
| D-02 | What demand is enough to continue? | **40 on the waitlist and 10 who agree to a call or paid beta, in 6 weeks** | There is no evidence of willingness to pay today | Building first risks 300 or more hours | M0 |
| D-03 | First paid feature | **Cloud Watch alerts** | A local copy cannot do it, and it needs no resume | Included AI first is quicker but easier to copy and more sensitive | M0 |
| D-04 | Tiers and price to test | **Free, plus Pro at C$14 a month or C$36 for 90 days** | One thing to explain; a job search ends | Below C$12 heavy AI use eats the margin | M0 |
| D-05 | Who handles sales tax? | **Stripe Managed Payments** | About C$0.46 more per customer a month; removes foreign filings | Doing it alone means registrations and returns | M3 |
| D-06 | What may leave the computer? | **Only what a chosen cloud feature needs; no resumes stored; no sync** | It is the product's promise and lowers legal risk | Sync adds months and duties | M1 |
| D-07 | Vendors | **Render, Cloudflare, WorkOS AuthKit after a spike** | Reuses Python, few parts, easy to leave | A single server is cheaper and becomes a chore | M1 |
| D-08 | Where to sell first | **Canada except Quebec, and the United States; in English** | Fewest rules to start with | Quebec and Europe add language, privacy and consumer duties | M3 |
| D-09 | Business form, province, accountant | **Talk to an accountant before M7; sole proprietor is the simple start** | Affects tax and liability | A corporation costs more and shields more | M7 |
| D-10 | Budget | **C$0 until M3, then a ceiling of C$120 a month until 50 customers, plus C$3,000 one-time for legal, tax and signing** | Matches the cost model | A lower legal budget means a longer beta without payments | M0 |
| D-11 | Refund rule | **14 days in full, then pro rata for the pass** | Simple and fair; fewer disputes | Stricter terms may clash with provincial law | M3 |
| D-12 | Extension | **After payments; saves to the desktop app without a cloud account** | Growth, not income; keeps local data local | Earlier work delays the first payment | M7 |
| D-13 | Offer recruiter lookup through our server? | **No** | It would make Pathfinder a supplier of other people's contact details | Needs a separate privacy review | none |
| D-14 | Should this research stay public? | **Do not merge it to `main` until you decide; a private repository is the better home** | Anyone can read prices, risks and plans here. After a merge it would also be downloaded to every user's computer, because `docs/` is part of the app's update | Closing the pull request later does not erase what was published | now |

## 2. Architecture decision records

Status of all: **proposed**, 2026-12-22.

| ID | Decision | Main reason | Rejected | Look again when |
|---|---|---|---|---|
| ADR-01 | Client stays MIT; service private | License history | Open core with paid modules, dual license | A buyer asks for other terms |
| ADR-02 | Enforce only on the server; no local license checks | Users control the client | Signed leases, obfuscation, device fingerprints | A paid feature must run offline |
| ADR-03 | One Python service, two processes | One developer; reuse of readers | Microservices, hosted only | Triggers in [06](06-target-architecture-and-repository.md) |
| ADR-04 | Render and Cloudflare | Fixed cost, little upkeep | Cloudflare only, one server, Supabase | Canadian residency, or hosting over C$400 a month |
| ADR-05 | Postgres for data and queue | One thing to back up | Redis, managed queue, Kafka | Queue wait over 5 minutes |
| ADR-06 | WorkOS AuthKit behind an adapter, after a spike | Free with MFA at this size | Own passwords; Clerk, Auth0 and Supabase kept as fallbacks | Spike fails, or consumer limits appear |
| ADR-07 | Own entitlements; Stripe holds billing facts | Grants, passes, quotas, outages | Stripe Entitlements alone | Many plans |
| ADR-08 | Stripe Managed Payments | Foreign sales tax | Stripe Tax, another merchant of record | Fee over C$500 a month, or BL-15 fails |
| ADR-09 | One paid tier, two ways to pay | Clear, fits a job search | Three tiers, credits, annual | 200 customers |
| ADR-10 | Cloud Watch alerts first, Included AI second; no server feed inside the app | Real server value, less data; merging a feed would unsettle saved jobs and mostly repeat the free scan | AI first; desktop feed | BL-05 fails |
| ADR-11 | Resumes and tracker stay local; relay keeps nothing | Trust and duty | Cloud resume storage | Never without fresh consent |
| ADR-12 | No sync at launch; free local backup file instead | Cost and risk | Sync in the MVP | 20% of Pro customers ask |
| ADR-13 | Extension uses native messaging | Keeps the local server closed | Local web address, cloud only | Store rules change |
| ADR-14 | OpenTofu from production onward | Rebuild without guesswork | Code from day one, or never | none |
| ADR-15 | Two repositories | Leak risk | One, or many | A second team |
| ADR-16 | Keep PyInstaller and Inno Setup; add signing | Already works | Electron, Tauri, Nuitka | Startup or size complaints |

## 3. Where this plan disagrees with the brief

| The brief suggested | This plan says | Because |
|---|---|---|
| Do not assume Stripe is merchant of record; evaluate alternatives | Use Stripe's own merchant-of-record product | It exists and accepts Canadian businesses |
| Subscription product | Also sell a 90-day pass that ends | Customers leave when they succeed |
| Early milestones start with contracts and identity | Start with demand, rights and update safety | Those can end the project or harm users |
| Consider signed offline entitlement leases | Skip | No paid feature works offline |
| Consider paid local conveniences | None | They would anger current users and not hold |
| Extension shares identity from the start | No account needed at first | Its data is local |
| Terraform across all environments | After the first manual setup | A dozen resources |
| Admin portal with metrics | Six functions; money views stay in Stripe | Less to secure |
| Optional sync | Not until asked for | Highest cost, least evidence |
| Four staff roles | One role at launch | One person |
| `extension/` and shared contract folders at the top of the repository | Under `ui/` and `docs/` | v1.10.0 would refuse the update (F-21) |

## 4. Open questions

| ID | Question | How to settle | Blocks |
|---|---|---|---|
| Q-01 | Do Greenhouse, Ashby and Lever permit a paid central reader? | Read the current terms; ask in writing if unclear | M4 |
| Q-02 | Does Managed Payments support this plan, the pass, the portal and CAD together? | Sandbox (BL-15) | M3 |
| Q-03 | Does AuthKit accept a public desktop client with a loopback address on any port? | One-day spike (BL-11) | M1 |
| Q-04 | Can the package start be made import-safe without weakening update maintenance? | Prototype in BL-16 | M4 |
| Q-05 | What does the AI provider keep, and for how long? | Read its commercial terms | M8 |
| Q-06 | Is the open company list licensed for this use? | Read the source repository | M4 |
| Q-07 | Can an individual in Canada get Artifact Signing? | Apply | M6 |
| Q-08 | Which provincial renewal and privacy rules apply on launch day? | Counsel | M7 |
| Q-09 | How do Managed Payments sales count toward the small-supplier limit? | Accountant | M7 |
| Q-10 | How many people use Pathfinder each week? | Voluntary survey | M0 |
| Q-11 | How many requests, how long and how much memory does an hourly read of 400 boards need? | Measure in BL-16 | M5 |
| Q-12 | Is "Pathfinder" free to use for this kind of software? | Search, then counsel | M0 |

## 5. Assumptions

Canada-based solo founder, about 10 to 12 hours a week; no staff; English only; software job seekers first; 60% of customers outside Canada; 25% monthly churn; C$1.45 per US dollar. Each changes the plan's timing or money, not its shape.
