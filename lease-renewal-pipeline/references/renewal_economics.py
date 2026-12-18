#!/usr/bin/env python3
"""renewal_economics.py -- compare lease renewal scenarios on net effective rent,
present value, year-1 NOI and refinance loan capacity.

Usage:
  python renewal_economics.py --sf 25000 --leakage 8000 scenarios.json [--md]

scenarios.json: a list of objects
  {"name": "Tenant ask", "rent": 11.00, "esc": 0.03, "term_months": 89,
   "free_months": 5, "commission": 0.02}
  rent         starting annual base rent per SF (NNN)
  esc          annual escalation (0.03 = 3%), steps every 12 paid months
  term_months  total months INCLUDING free months (broker RFP convention:
               "7 years 5 months with 5 months abated")
  free_months  abated months, taken first; tenant still pays opex
  commission   fraction of aggregate paid base rent, paid in month 1

Loan sizing (ORA defaults; override by flag): lesser of LTV x (NOI / cap) and
NOI / DSCR / annual debt constant. Year-1 NOI = starting rent x SF - leakage
(unrecovered landlord costs, e.g. building insurance on a lease without
insurance recovery). Refi rate follows the lender quote when one exists, else 10-yr UST + 200 bps; pass
the current figure with --rate.
"""
import argparse, json, sys

def debt_constant(rate, amort_years):
    i = rate / 12
    n = amort_years * 12
    return i / (1 - (1 + i) ** -n) * 12

def evaluate(s, sf, leakage, cap, ltv, rate, amort, dscr, discount):
    total, free = int(s['term_months']), int(s.get('free_months', 0))
    paid = total - free
    if paid <= 0:
        raise ValueError(f"{s['name']}: free_months must be less than term_months")
    rent, esc, comm = float(s['rent']), float(s.get('esc', 0)), float(s.get('commission', 0))
    monthly = [0.0] * free + [rent * (1 + esc) ** (m // 12) * sf / 12 for m in range(paid)]
    gross = sum(monthly)
    commission = gross * comm
    cfs = monthly[:]
    cfs[0] -= commission
    pv = sum(cf / (1 + discount) ** ((k + 1) / 12) for k, cf in enumerate(cfs))
    ner = (gross - commission) / (total / 12) / sf
    noi = rent * sf - leakage
    loan = min(ltv * noi / cap, noi / dscr / debt_constant(rate, amort))
    last = rent * (1 + esc) ** ((paid - 1) // 12)
    return {'name': s['name'], 'months': total, 'ner': ner, 'pv': pv, 'gross': gross,
            'commission': commission, 'free_cost': sum(rent * sf / 12 for _ in range(free)),
            'noi_y1': noi, 'loan': loan, 'last_rent': last}

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('scenarios')
    ap.add_argument('--sf', type=float, required=True)
    ap.add_argument('--leakage', type=float, default=0.0)
    ap.add_argument('--cap', type=float, default=0.0725)
    ap.add_argument('--ltv', type=float, default=0.65)
    ap.add_argument('--rate', type=float, default=0.07)
    ap.add_argument('--amort', type=int, default=25)
    ap.add_argument('--dscr', type=float, default=1.25)
    ap.add_argument('--discount', type=float, default=0.08)
    ap.add_argument('--md', action='store_true', help='print a markdown table')
    a = ap.parse_args(argv)
    rows = [evaluate(s, a.sf, a.leakage, a.cap, a.ltv, a.rate, a.amort, a.dscr, a.discount)
            for s in json.load(open(a.scenarios, encoding='utf-8'))]
    if a.md:
        print('| Scenario | Months | NER/SF | PV | Yr-1 NOI | Loan | Final-yr rent |')
        print('|---|---|---|---|---|---|---|')
        for r in rows:
            print(f"| {r['name']} | {r['months']} | {r['ner']:.2f} | {r['pv']:,.0f} | "
                  f"{r['noi_y1']:,.0f} | {r['loan']/1e6:.2f}M | {r['last_rent']:.2f} |")
    else:
        json.dump(rows, sys.stdout, indent=2)
        print()

if __name__ == '__main__':
    main()
