# 05. Stripe, billing and business setup

Not tax or legal advice. No Stripe account was created and no charge was made. Items marked **confirm** go to an accountant or lawyer.

## 1. The main change to the brief: who is the seller?

The brief warned against assuming that Stripe is the merchant of record. That is right for ordinary Stripe. Stripe now also sells **Managed Payments**, where it does take that role.

| | Ordinary Stripe plus Stripe Tax | Stripe Managed Payments | Another merchant of record |
|---|---|---|---|
| Legal seller to the customer | You | Stripe | Them |
| Registering, collecting and paying sales tax abroad | You | Handled in more than 80 countries (S-05) | Handled |
| Canada-based businesses | yes | yes, listed as eligible (S-04) | varies |
| Fee on top of card fees | 0.5% (S-02, US page) | 3.5% (S-03) | not priced here |
| Disputes and payment support | You | Included | Included |
| Leaving | easy | same Stripe account | move customers |
| Limits | none | Digital, fully automated products; Stripe reviews eligibility and can refund within 60 days (S-04) | varies |

**Choice (ADR-08): Managed Payments from the first real charge.** On a C$14 plan it costs about C$0.46 a month more per customer than doing the tax work alone ([09](09-cloud-cost-and-unit-economics.md)). At launch the markets are Canada and the United States, where the case is US state sales tax and not having to watch it. It grows stronger if other countries are added, because many tax digital sales from the first one. One registration or one filing mistake would cost far more than the fee at this size. Look again when it costs more than about C$500 a month, which is roughly 1,100 customers.

Three things must be proved in a sandbox before M3 is done (BL-15): recurring plans, the one-time pass, and cancellation through the customer portal all work with Managed Payments, priced in CAD. If any fails, use ordinary Stripe with Stripe Tax and sell to Canada and the United States only at first.

**Confirm with an accountant:** how sales through Stripe as the seller count toward the C$30,000 small-supplier test, and what tax applies between Stripe and you.

## 2. Products and prices

| Plan key (ours) | Stripe object | Price hypothesis | Tax code to check |
|---|---|---|---|
| `pro_monthly` | recurring price | C$14 a month | `txcd_10103100`, software as a service with a download, personal use |
| `pro_pass_90` | one-time price | C$36 | same |
| `pro_monthly` after Included AI | same price | same | the AI service codes, for example `txcd_10105003` |

These codes are on Stripe's eligible list (S-04). Which one fits is a question for the accountant. The client sends a plan key; the server holds the only map from key to price id, and test and live have separate maps. Coupons are off at launch. Start with CAD only and add USD when foreign visitors are a clear share of the waitlist.

## 3. Checkout and portal

- Start checkout only for a signed-in account from the account website. The desktop app opens that page in the browser.
- One Stripe customer per account: a unique column plus an idempotency key made from the account id, so two clicks cannot make two customers.
- Refuse a second subscription while one is active; send the person to the portal.
- The return page says "Confirming your payment" and polls the server. It grants nothing.
- Use Stripe's hosted checkout and portal. Card details never touch Pathfinder. Card-industry duties still exist: expect the shortest self-assessment form (**confirm** which one in the Stripe dashboard).

## 4. Subscription states and access

Stripe documents these states and says access should be revoked at `unpaid`, because retries have already been made (S-07).

| Stripe state | Meaning | Access | What the person sees |
|---|---|---|---|
| `incomplete` | First payment not finished | no | "Finish your payment" |
| `incomplete_expired` | First payment never finished | no | Free plan |
| `trialing` | Trial set in Stripe | yes | Not used at launch; our trial is a grant |
| `active` | In good standing | yes | Renewal date |
| `active`, set to cancel | Ends at the period end | yes until then | "Ends on 14 March. Resume" |
| `past_due` | Latest payment failed, retries running | yes for 7 days, once per lapse | "Update your card by 21 March" |
| `unpaid` | Retries used up | no | Free plan, link to pay |
| `canceled` | Over; cannot be revived | no | Free plan, link to subscribe |
| `paused` | Paused in Stripe | no | "Paused" |

Pausing a subscription and pausing only the collection of payment are different. In the second case the status can stay `active`, so the portal's pause option stays off at launch.

```mermaid
stateDiagram-v2
  [*] --> incomplete
  incomplete --> active: paid
  incomplete --> incomplete_expired: not paid in time
  active --> past_due: renewal failed
  past_due --> active: paid
  past_due --> unpaid: retries used up
  past_due --> canceled: retries used up, if set that way
  unpaid --> active: paid
  active --> canceled: period end after cancel
  active --> paused: paused
  paused --> active: resumed
  canceled --> [*]
  incomplete_expired --> [*]
```

Set the dashboard so that failed retries end in `canceled`. That leaves one meaning for "over".

A pass is not a subscription. A paid pass creates a grant of the `pro` plan with a start and an end date, and its quotas renew every 30 days from the start. Buying another adds 90 days to the end. A pass and a subscription may overlap; the portal shows both and support refunds an accidental double.

## 5. Webhooks

| Event | Why |
|---|---|
| `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `checkout.session.async_payment_failed` | Passes, first purchase, slow payment methods |
| `customer.subscription.created`, `.updated`, `.deleted`, `.paused`, `.resumed` | Any change of state |
| `invoice.paid`, `invoice.payment_failed`, `invoice.payment_action_required` | Renewals, failures, bank checks |
| `charge.refunded`, `charge.dispute.created`, `charge.dispute.closed` | Refund and dispute review |
| `customer.updated`, `customer.deleted` | Keep the mapping honest |

The names follow Stripe's documentation (S-06, S-08); compare them with the pinned API version when coding.

Handling: read the raw body; verify the signature and its age; in one transaction insert the event id (unique) and queue a job; answer 200. The job refetches the subscription or payment from Stripe and writes the projection. Because state is refetched, order and repeats do not matter (checks A06 to A08). Failures retry eight times with growing gaps over about 24 hours, then wait in a dead-letter list on the admin page. Hourly reconciliation covers recent changes and a nightly pass covers everyone. Event bodies are not kept, only id, type, customer id and time. Pin the API version in code and on the endpoint. Test and live keys never share an environment.

## 6. Lifecycle tests (test mode and test clocks)

| Case | Expected |
|---|---|
| Buy monthly; buy a pass; buy a pass while subscribed | Pro at once; end date right; both shown |
| Close the browser before returning | Pro anyway |
| Bank check needed, then completed or abandoned | Pro, or no change |
| Renewal fails, then the card is fixed on day 3 | Access never stops |
| Renewal fails for good | Access ends after day 7, app keeps all local data |
| Cancel, then resume before the end | No gap |
| Cancel, end, subscribe again | New subscription, same account and customer |
| Refund one month | Money back; access follows the recorded decision |
| Dispute opened | Access stays until review; no automatic punishment |
| Two checkouts at once | One customer, one subscription |
| Delete the account while subscribed | Canceled first, then deleted |
| Change plan twice quickly, events reversed | Final state matches Stripe |
| Webhook endpoint down for three hours | Reconciliation repairs it |

## 7. Canadian setup

| Topic | What was found | To do |
|---|---|---|
| GST/HST registration | Not required while total taxable sales stay at or under $30,000 over four calendar quarters; going over ends that status (S-09). Associates' and worldwide sales count (S-10) | Track the rolling total monthly from the first dollar |
| Crossing it in one quarter | Registration applies from the sale that crossed it, per a secondary source | **Confirm**; alert at $20,000 |
| Quebec and other provinces | Quebec runs its own sales tax; British Columbia, Saskatchewan and Manitoba have provincial taxes with their own rules (general knowledge) | **Confirm** if Managed Payments is not used |
| Other countries | Many tax digital sales to consumers from the first sale (general knowledge) | The main reason for Managed Payments |
| Subscriptions, British Columbia | Notice 30 to 60 days before renewal applies to longer terms, and renewals can be canceled without penalty (S-23) | Monthly plan and a pass that does not renew |
| Subscriptions, Ontario | A guide says one month of written notice before some automatic renewals, with a new act pending (S-25); a law firm notes that breaking renewal rules can void the renewal (S-24) | **Confirm** how this applies to monthly plans |
| Subscriptions, Quebec | A bill on online subscription renewal and cancellation was tabled in December 2025 (S-25) | **Confirm** its status; cancel in one step for everyone |
| Email | Canada's anti-spam law needs consent, identity and an unsubscribe link for marketing (general knowledge) | Keep the waitlist consent record; separate receipts from marketing |
| Privacy | See [08](08-data-privacy-and-reliability.md) | Policy reviewed before M7 |

Business form (sole proprietor or corporation), province, bank account and bookkeeping are founder choices (D-09). Fees and tax rules for them were not researched.

## 8. Founder checklist

Costs are planning guesses unless a source is given.

**Before the private beta (free)**

| Item | Owner | Cost |
|---|---|---|
| Ownership check, name search, theme permission | Founder, counsel if unclear | C$0 to C$1,000 |
| Domain and a support address | Founder | about C$20 a year |
| Plain privacy notice for beta testers | Founder | C$0 |
| Read job source terms | Founder | C$0 |
| Stripe sandbox | Founder | C$0 |

**Before the first payment**

| Item | Owner | Cost |
|---|---|---|
| Choose the business form and register | Founder, accountant | C$60 to C$500 |
| Business bank account | Founder | C$0 to C$20 a month |
| Stripe account and Managed Payments approval | Founder | C$0 to open |
| Terms, privacy policy, refund and cancel text reviewed | Counsel | C$1,000 to C$4,000 once |
| Tax treatment confirmed in writing | Accountant | C$200 to C$600 once |
| Bookkeeping: monthly Stripe export, exchange rates, fees | Founder | C$0 to C$40 a month |
| Support and incident plan | Founder | C$0 |

**As sales grow**

| Trigger | Action |
|---|---|
| $20,000 in rolling sales | Prepare to register for GST/HST |
| About 100 customers | Liability insurance quote |
| About 1,100 customers | Compare Managed Payments with doing tax yourself |
| First business customer | Invoices with their tax number, data agreement |
| First employee or contractor with access | Staff roles, written access policy |

## 9. Wording that must be true

- Price, currency, tax note and billing period next to every buy button.
- "Renews every month until you cancel" for the plan; "One payment. Ends after 90 days. Does not renew" for the pass.
- Cancel is as easy as buying, with no survey in the way.
- Receipts name who charged the card. With Managed Payments that will be Stripe's name, so say it before checkout.
