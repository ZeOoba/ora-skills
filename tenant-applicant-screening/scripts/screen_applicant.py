#!/usr/bin/env python3
"""Completeness check and credit metrics for one commercial lease applicant.

Usage: screen_applicant.py input.json    (JSON result on stdout)
Exit 0 = ready for judgment; 1 = incomplete; 2 = unreadable input or a personal identifier in it.

Every fact is {"value": number, "source": "document"}. The script never approves or declines:
ORA has no ratified credit cutoffs, so it reports the measures and what is missing.
"""
import json
import re
import sys

FACTS = ("monthly_base_rent", "monthly_recoveries", "term_months", "deposit", "tenant_improvements",
         "leasing_commission", "free_rent_months", "annual_revenue", "annual_net_income", "cash",
         "years_in_business")
DOCUMENTS = ("signed_application", "financial_statements", "bank_statements", "entity_good_standing",
             "landlord_reference", "credit_report_authorization")
# An SSN however it is spaced (a ZIP+4, 5-4 with one hyphen, is allowed), or a personal-identifier label.
IDENTIFIER = re.compile(
    r"(?<!\d)(?!\d{5}-\d{4}(?!\d))\d{3}[-\s.]*\d{2}[-\s.]*\d{4}(?!\d)|\bSSN\b|\bDOB\b|date of birth"
    r"|driver['\u2019]?s?['\u2019]? licen[cs]e|licen[cs]e (no\b|number|#)", re.I)


def screen(data):
    docs = data.get("documents") or {}
    extra = set(data) - set(FACTS) - {"documents"} | set(docs) - set(DOCUMENTS)
    for k in FACTS:
        f = data.get(k)
        if isinstance(f, dict):
            extra |= set(f) - {"value", "source"}
        for x in f.values() if isinstance(f, dict) else [f]:
            if isinstance(x, str) and IDENTIFIER.search(x):
                raise ValueError(f"{k}: remove the personal identifier")
    if any(isinstance(x, str) and IDENTIFIER.search(x) for x in docs.values()):
        raise ValueError("documents: remove the personal identifier")
    if extra:
        raise ValueError(f"only the listed fields are allowed (no names or personal identifiers); "
                         f"remove: {', '.join(sorted(extra))}")
    v, missing = {}, []
    for k in FACTS:
        f = data.get(k)
        x = f.get("value") if isinstance(f, dict) and str(f.get("source") or "").strip() else None
        ok = isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and abs(x) != float("inf")
        if ok and (x >= 0 or k == "annual_net_income"):
            v[k] = x
        else:
            v[k] = None
            missing.append(k)

    def calc(fn, *keys):
        if any(v[k] is None for k in keys):
            return None
        try:
            return round(fn(*(v[k] for k in keys)), 2)
        except ZeroDivisionError:
            return None

    rent = ("monthly_base_rent", "monthly_recoveries")
    cost = ("tenant_improvements", "leasing_commission", "free_rent_months", "monthly_base_rent")
    metrics = {
        "monthly_occupancy_cost": calc(lambda r, c: r + c, *rent),
        "occupancy_cost_pct_of_revenue": calc(lambda r, c, s: (r + c) * 1200 / s, *rent, "annual_revenue"),
        "net_margin_pct": calc(lambda n, s: n * 100 / s, "annual_net_income", "annual_revenue"),
        "cash_months_of_occupancy_cost": calc(lambda r, c, k: k / (r + c), *rent, "cash"),
        "deposit_months_of_base_rent": calc(lambda d, r: d / r, "deposit", "monthly_base_rent"),
        "base_rent_over_term_flat": calc(lambda r, t: r * t, "monthly_base_rent", "term_months"),
        "upfront_landlord_cost": calc(lambda t, l, f, r: t + l + f * r, *cost),
        "uncovered_at_signing": calc(lambda t, l, f, r, d: t + l + f * r - d, *cost, "deposit"),
    }
    missing_docs = [d for d in DOCUMENTS if docs.get(d) is not True]
    return {"status": "INCOMPLETE" if missing or missing_docs else "READY FOR JUDGMENT",
            "missing_facts": missing, "missing_documents": missing_docs, "metrics": metrics,
            "years_in_business": v["years_in_business"]}


def main(argv):
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        with open(argv[1], encoding="utf-8") as f:
            result = screen(json.load(f))
    except (OSError, ValueError, TypeError, AttributeError, ArithmeticError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 1 if result["status"] == "INCOMPLETE" else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
