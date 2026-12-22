"""EXAMPLE ONLY. Reproduces the tables in ../09-cloud-cost-and-unit-economics.md. Standard library, no network.

    python docs/research/commercialization/evidence/cost_model.py

Every input is listed in ../data/cost-inputs.csv with its source and whether it was verified.
All results are estimates in CAD before income tax. Sales tax collected is never counted as revenue.
"""
import csv
from pathlib import Path

FX = 1.45  # CAD per USD, rounded up from the Bank of Canada's 1.4426 on 2026-12-18
PRICE = 14.0
OUT = Path(__file__).resolve().parent.parent / "data"

# USD per million tokens
HAIKU, SONNET = (0.10, 0.50), (2.00, 10.00)


def call(rate, tokens_in, tokens_out):
    return (tokens_in * rate[0] + tokens_out * rate[1]) / 1e6


FIT, DRAFT = call(HAIKU, 9_000, 1_000), call(HAIKU, 8_000, 1_500)
TAILOR, TAILOR_MAX = call(SONNET, 10_000, 2_000), call(SONNET, 20_000, 6_000)
AI_TYPICAL = 120 * FIT + 8 * TAILOR + 10 * DRAFT
AI_FULL = 300 * call(HAIKU, 15_000, 2_000) + 30 * TAILOR_MAX + 60 * call(HAIKU, 15_000, 4_000)

# USD a month: hosting and services by paying customers. 0 is the free beta: everything runs, nobody pays.
INFRA = {
    0: {"API instance": 7, "Postgres 256 MB + 5 GB": 7.5, "Worker": 7, "Staging (part time)": 4, "Errors, monitoring": 0},
    10: {"API instance": 7, "Postgres 256 MB + 5 GB": 7.5, "Worker": 7, "Staging (part time)": 4, "Errors, monitoring": 0},
    100: {"API instance": 7, "Postgres 1 GB + 10 GB": 22, "Worker": 25, "Staging (part time)": 6, "Errors, monitoring": 26},
    1000: {"API instances x2": 50, "Postgres 4 GB + 50 GB": 70, "Worker": 25, "Staging": 15, "Errors, monitoring": 26, "Workspace plan": 25},
    10000: {"API instances x2": 170, "Postgres, larger + 200 GB": 260, "Workers x2": 170, "Staging": 40, "Errors, monitoring": 150, "Workspace plan": 25},
}
# CAD a year: signing, domain, accounting, insurance
FIXED_YEAR = {
    0: {"Apple Developer (US$99)": 99 * FX, "Windows signing (about US$10 a month)": 120 * FX, "Domain": 20},
    10: {"Apple Developer (US$99)": 99 * FX, "Windows signing (about US$10 a month)": 120 * FX, "Domain": 20, "Bookkeeping and tax filing": 400},
    100: {"Apple Developer (US$99)": 99 * FX, "Windows signing (about US$10 a month)": 120 * FX, "Domain": 20, "Bookkeeping and tax filing": 800, "Insurance": 600},
    1000: {"Apple Developer (US$99)": 99 * FX, "Windows signing (about US$10 a month)": 120 * FX, "Domain": 20, "Bookkeeping and tax filing": 3000, "Insurance": 1500},
    10000: {"Apple Developer (US$99)": 99 * FX, "Windows signing (about US$10 a month)": 120 * FX, "Domain": 20, "Bookkeeping and tax filing": 12000, "Insurance": 5000},
}
BANK_YEAR = 180  # CAD, business account
EMAIL_USD, EMAILS = 0.001, 45  # per message (assumed); one or two digests on most days
INTL, TAX, REFUND, DISPUTE = 0.6, 0.10, 0.03, 0.003
PASS_PRICE, PASS_MONTHS = 36.0, 3
SUPPORT_MINUTES = 1.0  # a paying customer a month, all tickets averaged


def fees(price, mor=True, intl=INTL):
    """Stripe's cut of one monthly charge, in CAD. Percentages apply to the taxed total, so tax raises them."""
    total = price * (1 + TAX)
    pct = 0.029 + intl * (0.008 + 0.02) + 0.007 + (0.035 if mor else 0.005)
    return total * pct + 0.30 + DISPUTE * 15


def standing_cost(n):
    """Hosting and yearly costs that do not depend on use, CAD a month."""
    return sum(INFRA[n].values()) * FX, (sum(FIXED_YEAR[n].values()) + (BANK_YEAR if n else 0)) / 12


def month(n, price=PRICE, heavy=False, mor=True):
    infra, fixed = standing_cost(n)
    infra += n * EMAILS * EMAIL_USD * FX
    ai = n * (AI_FULL if heavy else AI_TYPICAL) * FX
    pay = n * fees(price, mor)
    refunds = n * price * REFUND
    gross = n * price
    return {"customers": n, "gross": gross, "hosting": infra, "fixed": fixed, "ai": ai, "payments": pay, "refunds": refunds,
            "total_cost": infra + fixed + ai + pay + refunds, "left_over": gross - infra - fixed - ai - pay - refunds,
            "support_hours": n * SUPPORT_MINUTES / 60}


def per_customer(price, heavy=False, refund=REFUND, months=1):
    """Left per customer a month after fees, refunds, AI and email. months > 1 is a prepaid pass."""
    return (price * (1 - refund) - fees(price)) / months - ((AI_FULL if heavy else AI_TYPICAL) + EMAILS * EMAIL_USD) * FX


def breakeven(price, tier, heavy=False):
    unit, standing = per_customer(price, heavy), sum(standing_cost(tier))
    return unit, standing, int(-(-standing // unit)) if unit > 0 else None


def main():
    print(f"AI cost per call, USD: fit {FIT:.4f}  draft {DRAFT:.4f}  tailor {TAILOR:.3f}  tailor at the cap {TAILOR_MAX:.3f}")
    print(f"AI per customer a month, CAD: typical {AI_TYPICAL * FX:.2f}, every quota used at maximum size {AI_FULL * FX:.2f}")
    for p in (9, 14, 19):
        print(f"Fees on C${p}: with Managed Payments {fees(p):.2f} ({fees(p) / p:.1%}), own Stripe Tax {fees(p, False):.2f} ({fees(p, False) / p:.1%})")
    rows = []
    for heavy in (False, True):
        for n in INFRA:
            r = {"scenario": "high" if heavy else "typical", **month(n, heavy=heavy)}
            rows.append({k: round(v, 2) if isinstance(v, float) else v for k, v in r.items()})
    with open(OUT / "cost-scenarios.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, rows[0].keys(), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print(r)
    for p in (9, 14, 19):
        for heavy in (False, True):
            u, s, b = breakeven(p, 10, heavy)
            print(f"Price C${p} {'high' if heavy else 'typical'} use: C${u:.2f} left per customer, C${s:.2f} standing cost, break-even {b}")
    for heavy in (False, True):
        print(f"90-day pass at C${PASS_PRICE:.0f}, {'high' if heavy else 'typical'}: C${per_customer(PASS_PRICE, heavy, months=PASS_MONTHS):.2f} left a month")
    print(f"With 10% refunds, C$14: C${per_customer(14, refund=0.10):.2f} left per customer")
    print("Salary check: customers for C$5,000 a month left over at C$14, typical use, 1,000-customer cost base:",
          int((5000 + sum(standing_cost(1000))) / per_customer(14)) + 1)


if __name__ == "__main__":
    main()
