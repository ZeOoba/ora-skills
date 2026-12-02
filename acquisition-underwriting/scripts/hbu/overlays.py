"""Overlay line builders: what a lease schedule cannot express. Each returns an ora_walk overlay dict (see
ora_walk/components.py OVERLAY_KEYS): annual lines for years 1..11 that ora_walk prices through every leg.

Only the lines are built here. ora_walk applies the vacancy floor per use (MAX(5% x GPR, modeled downtime), the suites as one group and each overlay on its own),
credit loss, management on EGI, building-cost allocation (an operating conversion occupies building SF), the Lens
Downside on non-core overlays, the exit cap test and the Basis / Yield all-in. Every input is sourced and every
departure from an HBU default is a cited override (config.py); nothing here is a default that loosens a walk.
"""
from __future__ import annotations

from ora_walk import doctrine as D

YEARS = D.HOLD_YEARS + 1          # year 11 sets the exit NOI
STAB_EPS = 0.01
STORAGE_REF_YEAR = 3              # the default ramp stabilizes in Year 3 (config.STORAGE_RAMP_MIN_YEAR)                   # one occupancy point: "stabilized" (Gabriel go 2026-12-02)
MONTHS = 12 * YEARS


def _yr(m: int) -> int:
    return (m - 1) // 12


def yard_overlay(name: str, y: dict, source: str) -> dict:
    """Outdoor-storage ground lease on separable land (non-core). Dark through `start_month - 1`, then `free_months`
    free, then rent at `rate_psf` grown at `rate_growth` from close (market rent at lease start, as the component
    schedule prices a new lease), less `vacancy` (the yard's own expected vacancy and turnover). Owner cost
    `opex_psf` x SF grows at `opex_growth` from Year 1 and runs every year (dark land is still carried).
    `capex` (paving, fencing, lighting) is day-1 capital (config adds it to the deal's capex, at close).
    Re-leases after the first lease carry no free rent or downtime of their own: the yard's `vacancy` ([EST] 10%
    default) is the whole turnover allowance, so cite a higher one where re-leasing is slow."""
    gpr, col, opex, capital = [0.0] * YEARS, [0.0] * YEARS, [0.0] * YEARS, [0.0] * YEARS
    mo = y["sf"] * y["rate_psf"] / 12
    for m in range(1, MONTHS + 1):
        mkt = mo * (1 + y["rate_growth"]) ** ((m - 1) / 12)
        gpr[_yr(m)] += mkt
        if m >= y["start_month"] + y["free_months"]:
            col[_yr(m)] += mkt * (1 - y["vacancy"])
    for t in range(YEARS):
        opex[t] = y["opex_psf"] * y["sf"] * (1 + y["opex_growth"]) ** t
    # leasing commission on every yard lease inside the hold: lc_pct of the lease's rent (net of the yard's
    # vacancy), booked in the lease's first year; the first lease's LC also joins the Basis / Yield all-in
    lc_first, start = 0.0, y["start_month"]
    while start <= MONTHS:
        cons = sum(mo * (1 + y["rate_growth"]) ** ((m - 1) / 12) * (1 - y["vacancy"])
                   for m in range(start + y["free_months"], start + y["lease_term_m"]))
        capital[_yr(start)] += y["lc_pct"] * cons
        if start == y["start_month"]:
            lc_first = y["lc_pct"] * cons
        start += y["lease_term_m"]
    pay = y["start_month"] + y["free_months"]
    first_full = min(max(1, (pay - 2) // 12 + 2 if pay > 1 else 1), D.HOLD_YEARS - 1)
    return {"name": name, "kind": "yard", "core": False, "gpr": gpr, "collected": col, "opex": opex,
            "capital": capital, "allin_capital": lc_first, "exit_cap": y["exit_cap"],
            "first_full_year": first_full, "source": source}


def land_sale_overlay(name: str, ls: dict, source: str) -> dict:
    """Excess-land sale (non-core): net proceeds sf x price_psf x (1 - cost_pct) in `year`. Cash only: never NOI,
    never in the exit value. The Lens Downside cuts the proceeds 20%."""
    proceeds = [0.0] * YEARS
    proceeds[ls["year"] - 1] = ls["sf"] * ls["price_psf"] * (1 - ls["cost_pct"])
    return {"name": name, "kind": "land_sale", "core": False, "proceeds": proceeds, "source": source}


def storage_overlay(name: str, s: dict, sf: float, source: str) -> dict:
    """Self-storage conversion of the whole building (operating overlay, vacant at close, NON-core per Gabriel's
    ruling 2026-12-01: the Lens Downside applies and the cap is never below the market's industrial cap). Potential = NRSF x rate
    (grown at `rate_growth`) x (1 + other income); collected = potential x economic occupancy (the last listed value
    holds). Operating cost = MAX(expense_ratio x collected, min_opex grown at `opex_growth`): payroll, utilities,
    marketing and the like ONLY. Property tax, insurance, R&M, reserves and the 4% management fee are ora_walk
    building lines and are charged on top, so an operator expense ratio that already includes them double-counts
    (conservative, never looser): restate it net of them. The conversion is day-1 capital (deal capex, at close); its first full year is the first year at the stabilized (last listed) occupancy."""
    occ = s["occupancy"]
    gpr, col, opex, capital = [0.0] * YEARS, [0.0] * YEARS, [0.0] * YEARS, [0.0] * YEARS
    for t in range(YEARS):
        o = occ[min(t, len(occ) - 1)]
        pot = s["nrsf"] * s["rate_psf"] * (1 + s["rate_growth"]) ** t * (1 + s["other_income_pct"])
        gpr[t] = pot
        col[t] = pot * o
        opex[t] = s["min_opex"] * (1 + s["opex_growth"]) ** t   # the floor; ora_walk applies opex_ratio per case
    # the conversion is day-1 capital: config.component_deal adds it to the deal's capex (at close, in every leg's
    # all-in), so it is not booked here a second time
    # stabilized = the first year within STAB_EPS of the final occupancy, so a slow creep cannot push the Yield leg
    # out to a later, rent-grown year
    stab = next(i for i in range(len(occ)) if occ[i] >= occ[-1] - STAB_EPS) + 1
    return {"name": name, "kind": "operating", "core": False, "sf": float(sf), "vacant_at_close": True,
            "gpr": gpr, "collected": col, "opex": opex, "opex_ratio": s["expense_ratio"], "capital": capital,
            "allin_capital": 0.0, "exit_cap": s["exit_cap"],
            "first_full_year": min(stab, D.HOLD_YEARS - 1), "ref_first_full_year": STORAGE_REF_YEAR,
            "source": source}
