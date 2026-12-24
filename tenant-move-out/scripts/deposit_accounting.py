#!/usr/bin/env python3
"""Security deposit accounting for one move-out.

Usage: deposit_accounting.py input.json    (JSON result on stdout)
Exit 0 = ready for review; 1 = HOLD (something is missing or unsupported); 2 = unreadable input.

A charge counts only with a lease section and evidence, and a condition charge only when it is
recorded as beyond normal wear. Anything else is listed under holds and left out of the total.
deposit_held is the balance now held: include interest owed, net of earlier deductions.
"""
import json
import sys
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CONDITION = ("damage", "cleaning", "restoration")
TYPES = CONDITION + ("rent", "cam", "utilities", "other")
KEYS = {"deposit_held", "deposit_source", "possession_returned", "possession_source", "return_days",
        "return_days_source", "charges"}
CHARGE_KEYS = {"type", "description", "amount", "lease_section", "evidence", "beyond_normal_wear"}


def filled(v):
    return isinstance(v, str) and bool(v.strip())


def money(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        d = Decimal(str(v))
    except InvalidOperation:
        return None
    return d.quantize(Decimal("0.01"), ROUND_HALF_UP) if d.is_finite() and d >= 0 else None


def account(data):
    charges = data.get("charges")
    if not isinstance(charges, list):
        raise ValueError("charges is missing (use an empty list when there are none)")
    for row, allowed in [(data, KEYS)] + [(c, CHARGE_KEYS) for c in charges]:
        extra = sorted(set(row) - allowed)
        if extra:
            raise ValueError(f"unrecognised field(s): {', '.join(extra)}")
    holds, accepted, seen = [], [], set()
    deposit = money(data.get("deposit_held"))
    if deposit is None:
        holds.append("deposit held is missing or invalid")
    for key, label in (("deposit_source", "deposit amount"), ("possession_source", "possession date"),
                       ("return_days_source", "return deadline")):
        if not filled(data.get(key)):
            holds.append(f"no source for the {label}")
    for i, c in enumerate(charges, 1):
        amount, why = money(c.get("amount")), []
        if c.get("type") not in TYPES:
            why.append("unknown type")
        if amount is None:
            why.append("invalid amount")
        if not filled(c.get("lease_section")):
            why.append("no lease section")
        if not filled(c.get("evidence")):
            why.append("no evidence")
        wear = c.get("beyond_normal_wear")
        if wear is False or (c.get("type") in CONDITION and wear is not True):
            why.append("not recorded as beyond normal wear")
        same = (c.get("type"), str(c.get("description", "")).strip().lower(), amount)
        if same in seen:
            why.append("duplicate of an earlier charge")
        seen.add(same)
        if why:
            holds.append(f"charge {i} ({c.get('description', '?')}) excluded: {', '.join(why)}")
        else:
            accepted.append({**c, "amount": str(amount)})
    total = sum((Decimal(c["amount"]) for c in accepted), Decimal("0.00"))
    deadline = None
    try:
        returned = date.fromisoformat(data.get("possession_returned") or "")
        days = data.get("return_days")
        if isinstance(days, int) and not isinstance(days, bool) and days >= 0:
            deadline = (returned + timedelta(days=days)).isoformat()
        else:
            holds.append("return period in days is missing")
    except ValueError:
        holds.append("possession date is missing or invalid")
    zero = Decimal("0.00")
    return {
        "status": "HOLD" if holds else "READY FOR REVIEW", "holds": holds,
        "deposit_held": None if deposit is None else str(deposit),
        "accepted_charges": accepted, "total_charges": str(total),
        "refund_due": None if deposit is None else str(max(zero, deposit - total)),
        "balance_due": None if deposit is None else str(max(zero, total - deposit)),
        "return_deadline": deadline,
    }


def main(argv):
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        with open(argv[1], encoding="utf-8") as f:
            result = account(json.load(f))
    except (OSError, ValueError, TypeError, AttributeError, ArithmeticError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0 if result["status"] != "HOLD" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
