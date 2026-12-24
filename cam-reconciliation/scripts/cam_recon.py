#!/usr/bin/env python3
"""Annual CAM / operating-expense reconciliation math for one property.

Usage: cam_recon.py input.json    (JSON result on stdout)
Exit 0 = every tenant computed; 1 = at least one tenant refused; 2 = bad property input, which
includes a lease outside the year, a tenant with no SF (gross leases too) and overlapping leases.

Mirrors the rules in ora-pm server/lib/cam.ts: the lease-stated share governs, else premises SF
over building rentable SF; a base-year lease pays only its share of the increase; the annual cap is
applied last. A missing, conflicting or unrecognised term is refused, never assumed to be zero.

Stricter than cam.ts on purpose: a cap that ends during the year is refused (cam.ts applies it to
the whole year and warns), and a lease labelled with one structure but carrying another's terms is
refused (cam.ts picks one). pool_adjustments (one tenant's exclusion or gross-up) has no cam.ts
equivalent; it is printed in the result and cannot take a category below zero.
"""
import json
import re
import sys
from calendar import isleap
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CATEGORIES = ("taxes", "insurance", "maintenance", "utilities", "management", "capital", "other")
STRUCTURES = ("NNN", "BASE_YEAR", "EXPENSE_STOP", "GROSS")
BASE_RATIO_LIMIT = 3      # a base amount further than 3x from the pool is a likely unit error
SHARE_TOLERANCE = Decimal("0.005")
PROPERTY_KEYS = {"property", "year", "denominator_sf", "expenses", "tenants"}
EXPENSE_KEYS = {"category", "amount", "recoverable", "source", "lease_basis"}
TENANT_KEYS = {"name", "suite", "structure", "sf", "stated_share_pct", "start", "end", "categories",
               "base_year", "base_year_amount", "base_year_categories", "stop_psf", "annual_cap",
               "cap_through", "pool_adjustments", "estimates_billed", "estimates_source", "lease_source"}
BASE_KEYS = ("base_year", "base_year_amount", "base_year_categories")


class TermsError(ValueError):
    """A fact a person must supply or correct."""


def known(row, allowed, where):
    if not isinstance(row, dict):
        raise TermsError(f"{where}: must be an object")
    extra = sorted(set(row) - allowed)
    if extra:
        raise TermsError(f"{where}: unrecognised field(s) {', '.join(map(str, extra))}")


def num(row, key, where):
    v = row.get(key)
    if v is None or isinstance(v, bool):
        raise TermsError(f"{where}: {key} is missing")
    try:
        d = Decimal(str(v))
    except InvalidOperation:
        raise TermsError(f"{where}: {key} is not a number") from None
    if not d.is_finite() or d < 0:
        raise TermsError(f"{where}: {key} must be zero or more")
    return d


def text(row, key, where):
    v = row.get(key)
    if not isinstance(v, str) or not v.strip():
        raise TermsError(f"{where}: {key} is missing")
    return v.strip()


def day(row, key, where):
    try:
        return date.fromisoformat(text(row, key, where))
    except ValueError:
        raise TermsError(f"{where}: {key} is not a valid YYYY-MM-DD date") from None


def cents(d):
    return d.quantize(Decimal("0.01"), ROUND_HALF_UP)


def categories(row, key, where):
    if key not in row:
        raise TermsError(f"{where}: {key} is missing (use null for every recoverable category)")
    v = row[key]
    if v is None:
        return frozenset(CATEGORIES)
    if not isinstance(v, list) or not v or not set(v) <= set(CATEGORIES):
        raise TermsError(f"{where}: {key} must be null or a list from {', '.join(CATEGORIES)}")
    return frozenset(v)


def pools(expenses):
    if not isinstance(expenses, list) or not expenses:
        raise TermsError("expenses are missing")
    out = {c: Decimal(0) for c in CATEGORIES}
    for i, e in enumerate(expenses, 1):
        where = f"expense {i}"
        known(e, EXPENSE_KEYS, where)
        if e.get("category") not in CATEGORIES:
            raise TermsError(f"{where}: unknown category")
        text(e, "source", where)
        if not isinstance(e.get("recoverable"), bool):
            raise TermsError(f"{where}: recoverable must be true or false")
        try:
            amount = Decimal(str(e.get("amount")))      # credits may be negative
        except InvalidOperation:
            raise TermsError(f"{where}: amount is not a number") from None
        if not amount.is_finite():
            raise TermsError(f"{where}: amount is not a number")
        if e["recoverable"]:
            if e["category"] == "capital":
                text(e, "lease_basis", where)
            out[e["category"]] += amount
    return out


def term_in_year(t, year, where):
    start, end = day(t, "start", where), day(t, "end", where)
    if end < start:
        raise TermsError(f"{where}: lease ends before it starts")
    first, last = max(start, date(year, 1, 1)), min(end, date(year, 12, 31))
    if last < first:
        raise TermsError(f"{where}: lease was not in effect in {year}")
    return first, last


def peak(spans):
    """Highest total on any one day. spans = [(first, last, amount)]."""
    return max((sum(a for f, l, a in spans if f <= d <= l) for d, _, _ in spans), default=Decimal(0))


def suite_key(suite):
    """'Suite 1', 'Ste. 1', '#1' and '1' are the same suite."""
    s = re.sub(r"\b(suite|ste|unit)(?![a-z])", "", suite.lower())
    s = re.sub(r"[&,/\u2013]", "-", re.sub(r"\s+", "", s))   # "1 & 2", "1/2" and "1-2" are one space
    # Keep a hyphen only between digits: "1-2" is not "12", but "1-A" is "1A".
    return re.sub(r"(?<!\d)-|-(?!\d)|[^a-z0-9-]", "", s)


def check_property(tenants, year, denominator):
    """Stop when two leases overlap on one suite or leased SF exceeds the building."""
    spans, suites = [], {}
    for t in tenants:
        known(t, TENANT_KEYS, f"{t.get('name', '?')} / {t.get('suite', '?')}" if isinstance(t, dict) else "tenant")
        where = f"{text(t, 'name', 'tenant')} / {text(t, 'suite', 'tenant')}"
        first, last = term_in_year(t, year, where)
        spans.append((first, last, num(t, "sf", where)))
        for f, l, other in suites.setdefault(suite_key(t["suite"]), []):
            if first <= l and f <= last:
                raise TermsError(f"{where} and {other} both hold the suite on the same days; correct the dates")
        suites[suite_key(t["suite"])].append((first, last, where))
    if peak(spans) > denominator:
        raise TermsError(f"leased SF peaks at {peak(spans)}, above the {denominator} SF denominator")


def tenant_result(t, year, denominator, pool):
    where = f"{t['name']} / {t['suite']}"
    structure = t.get("structure")
    if structure not in STRUCTURES:
        raise TermsError(f"{where}: structure must be one of {', '.join(STRUCTURES)}")
    text(t, "lease_source", where)
    text(t, "estimates_source", where)
    billed = num(t, "estimates_billed", where)
    for keys, owner in ((BASE_KEYS, "BASE_YEAR"), (("stop_psf",), "EXPENSE_STOP")):
        present = [k for k in keys if t.get(k) is not None]
        if structure != owner and present:
            raise TermsError(f"{where}: {', '.join(present)} given but structure is {structure}; check the lease")
    if "annual_cap" not in t:
        raise TermsError(f"{where}: annual_cap is missing (use null when the lease has none)")
    if t["annual_cap"] is None and t.get("cap_through") is not None:
        raise TermsError(f"{where}: cap_through given without an annual_cap")
    first, last = term_in_year(t, year, where)
    days, in_year = (last - first).days + 1, 366 if isleap(year) else 365
    fraction = Decimal(days) / in_year
    warnings = []
    out = {"name": t.get("name"), "suite": t.get("suite"), "structure": structure, "days": days,
           "estimates_billed": str(cents(billed)), "warnings": warnings}

    if structure == "GROSS":
        owed, share, cats = Decimal(0), Decimal(0), frozenset()
        out["formula"] = "gross lease: no recovery"
    else:
        sf = num(t, "sf", where)
        by_sf = sf / denominator
        if t.get("stated_share_pct") is not None:
            annual = num(t, "stated_share_pct", where) / 100
            if annual <= Decimal("0.01"):
                warnings.append("stated share is 1% or less; confirm it is a percent, not a fraction")
            if abs(annual - by_sf) > SHARE_TOLERANCE:
                warnings.append(f"stated share {annual:.2%} differs from SF share {by_sf:.2%}; stated share used")
        else:
            annual = by_sf
        if not 0 < annual <= 1:
            raise TermsError(f"{where}: share must be above 0 and at most 100%")
        share = annual * fraction
        cats = categories(t, "categories", where)
        total = sum(pool[c] for c in cats)
        adjusted = {}
        for a in t.get("pool_adjustments") or []:
            known(a, {"category", "amount", "lease_section"}, f"{where} adjustment")
            text(a, "lease_section", f"{where} adjustment")
            if a.get("category") not in cats:
                raise TermsError(f"{where}: adjustment category is not one this lease recovers")
            sign = -1 if str(a.get("amount")).startswith("-") else 1
            change = sign * num({"amount": str(a.get("amount")).lstrip("-")}, "amount", f"{where} adjustment")
            adjusted[a["category"]] = adjusted.get(a["category"], Decimal(0)) + change
        for c, change in adjusted.items():
            if change < 0 and pool[c] + change < 0:
                raise TermsError(f"{where}: adjustments take {c} below zero; check the amount")
            if change > abs(pool[c]):
                warnings.append(f"adjustment more than doubles {c}; confirm the amount")
        if adjusted:
            total += sum(adjusted.values())
            out["pool_adjustments"] = {c: str(cents(v)) for c, v in adjusted.items()}
        out.update(share_pct=f"{annual:.4%}", pool=str(cents(total)))
        if structure == "NNN":
            owed = share * total
            out["formula"] = "share x pool x days in effect / days in year"
        elif structure == "BASE_YEAR":
            base = num(t, "base_year_amount", where)
            base_year = t.get("base_year")
            if not isinstance(base_year, int) or base_year > year:
                raise TermsError(f"{where}: base_year is missing or after {year}")
            if categories(t, "base_year_categories", where) != cats:
                raise TermsError(f"{where}: base-year amount covers different categories from the lease's")
            if total > 0 and (base * BASE_RATIO_LIMIT < total or base > total * BASE_RATIO_LIMIT):
                raise TermsError(f"{where}: base-year amount is more than {BASE_RATIO_LIMIT}x from this "
                                 "year's pool; it must be the whole pool in dollars, not per SF")
            owed = share * max(Decimal(0), total - base)
            out["formula"] = f"share x (pool - {base_year} pool {cents(base)}) x days / days in year"
        else:
            stop = num(t, "stop_psf", where) * sf * fraction
            gross = share * total
            if gross > 0 and stop > 2 * gross:
                raise TermsError(f"{where}: expense stop is more than twice the tenant's share; check its unit")
            owed = max(Decimal(0), gross - stop)
            out["formula"] = "share x pool - stop per SF x SF, each x days / days in year"

    owed = cents(owed)
    if t["annual_cap"] is not None:
        annual_cap = num(t, "annual_cap", where)
        if annual_cap == 0:
            raise TermsError(f"{where}: annual_cap is 0; use null for no cap or GROSS for no recovery")
        cap = cents(annual_cap * fraction)
        through = day(t, "cap_through", where) if t.get("cap_through") else None
        if through and date(year, 1, 1) <= through < last:
            raise TermsError(f"{where}: the cap ends during {year}; the lease must say how it applies")
        if (through is None or through >= last) and owed > cap:
            owed = cap
            out["cap_applied"] = str(cap)
    out.update(owed=str(owed), true_up=str(cents(owed - billed)))
    return out, (Decimal(0) if structure == "GROSS" else annual), cats, first, last


def reconcile(data):
    known(data, PROPERTY_KEYS, "property")
    year = data.get("year")
    if not isinstance(year, int) or isinstance(year, bool) or not 2000 <= year <= 2100:
        raise TermsError("year is missing or invalid")
    denominator = num(data, "denominator_sf", "property")
    if denominator == 0:
        raise TermsError("property: denominator_sf must be above zero")
    pool = pools(data.get("expenses"))
    if not isinstance(data.get("tenants"), list) or not data["tenants"]:
        raise TermsError("tenants are missing")
    check_property(data["tenants"], year, denominator)
    done, refused = [], []
    spans = {c: [] for c in CATEGORIES}
    for t in data["tenants"]:
        try:
            out, annual, cats, first, last = tenant_result(t, year, denominator, pool)
        except TermsError as e:
            refused.append({"name": t.get("name"), "suite": t.get("suite"), "refused_because": str(e)})
            continue
        done.append(out)
        for c in cats:
            spans[c].append((first, last, annual))
    return {
        "property": data.get("property"), "year": year,
        "pool_by_category": {c: str(cents(v)) for c, v in pool.items() if v},
        "tenants": done, "refused": refused,
        "property_warnings": [f"{c}: tenant shares reach {peak(s):.2%} on one day, more than 100% of the cost"
                              for c, s in spans.items() if pool[c] > 0 and peak(s) > Decimal("1.0001")],
        "total_owed": str(sum((Decimal(t["owed"]) for t in done), Decimal(0))),
        "total_true_up": str(sum((Decimal(t["true_up"]) for t in done), Decimal(0))),
    }


def main(argv):
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        with open(argv[1], encoding="utf-8") as f:
            result = reconcile(json.load(f))
    except (OSError, ValueError, TypeError, AttributeError, ArithmeticError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 1 if result["refused"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
