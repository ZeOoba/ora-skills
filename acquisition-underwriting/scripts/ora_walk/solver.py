"""ORA Walk-Price Solver — deterministic inversion of the STAGE 1 floors.

For one building it solves, in closed form, the highest price that still clears each floor:
  * Basis leg  — all-in - credited land <= (1 - vintage floor) x (construction-adjusted RCT LOW x SF),
                 credited land = MIN(market land value, 60% x all-in)  (v4.53, land at market)
  * Yield leg  — stabilized NOI (net of reserves) / all-in >= 8%
  * IRR leg    — 10-yr unlevered IRR >= max(10%, UST + 550 bps) + stacked risk add-ons (v4.53):
                 +100 majority-vacant, +100 single-tenant/>50% rent (v4.82 path: tiered +100/+50/+0),
                 +50 tertiary market or satellite,
                 +50 environmental-heavy use without a clean Phase II, +100 new operating competency
                 (unlevered cash flows do not depend on price, so NPV(r_floor) = 0 solves exactly)
where all-in = price x 1.02 + CapEx + lease-up carry. The walk is the lowest leg; that leg binds.

NOI INPUT BASIS: both NOI inputs must already be net of the vacancy line, credit loss and 4% EGI
management; the solver deducts only reserves. The vacancy line each year is MAX(5% structural,
expected modeled downtime as % of GPR): the 5% is a floor, never added on top. So `stabilized_noi`
nets 5% (or modeled downtime if higher), and `in_place_noi` nets Year-1 MAX(5%, downtime on space
vacant at close + expected downtime on in-place leases expiring in Year 1). When lease_expiry_month is
supplied, `stabilized_noi` nets exactly the 5% floor: the solver adds the modeled downtime itself.
Feeding OM NOI at 100% occupancy overstates every leg. NOI grows at market Base 2.5%.

v4.54 lease-up timing and rollover (SKILL.md Lease-Up and Rollover Blocks), all optional:
  * cash_rent_start_month: partial-year rent in the lease-up years instead of the linear ramp.
  * lease_expiry_month (+ gpr, required): expected-value rollover of ONE whole-building lease, branch by
    branch (_calendar): at each expiry it renews with probability p (next expiry at e + lease_term_months)
    or goes dark for the downtime and re-leases at market (next expiry at e + vacant downtime + term; the
    free-rent months sit inside the term, Gabriel ruling 2026-11-14, and inside the vacancy line). A dark
    month loses the new lease's market rent plus recoveries. The yearly vacancy line is MAX(5% of gross
    revenue, expected downtime revenue) on a GROSS revenue basis (gpr = base rent + recoveries):
    operating expenses stay paid, management and credit loss move with EGI. market_rent_ratio
    (+ base_rent) resets base rent at each rollover: a renewal captures 50% of the gap to market, a new
    lease 100%. rollover_cost is the expected re-leasing TI + LC per expiry, deducted from cash flow
    (never NOI) in the year of the expiry month, weighted by the probability the expiring lease exists.
  * Missing or loose pieces are flagged LOOSER THAN DOCTRINE, not assumed away: no modeled rollover
    (unless no_lease_expiry_in_hold is asserted), rollover cost below the TI floor, no repeat term, no
    market-rent reset, renewal_prob / downtime overrides that raise a leg against the SF-band defaults
    (measured by re-solving at the defaults), cash rent before the
    Lease-Up Block's month 12.
  A multi-tenant rent roll is outside this model: confirm against the full model's suite-level block.

Reports the per-property refi governor at the walk (LESSER of 65% LTV and 1.25x DSCR, lender quote when one exists, else 10-yr UST + 200 bps,
25-yr amortization, 1% cost), the 65%-LTV DSCR floor test, and levered IRR (reported only).
Amendment H portfolios: per-building walks summed, the largest premium that keeps blended YoC >= 8%
and portfolio IRR >= its highest floor, and per-building floor flags at the allocated price.

Pure functions, standard library only. Floors are flags, never kills (Ruling 5). Inputs that would
make a walk LOOSER than doctrine raise ValueError rather than pass silently.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict, replace
from datetime import date
from typing import Optional

from . import doctrine as D
from . import rct_table


@dataclass
class Deal:
    name: str
    sf: float
    stabilized_noi: float                 # after vacancy/credit/mgmt, BEFORE reserves; stabilization-year $
    market: Optional[str] = None
    in_place_noi: Optional[float] = None  # Year-1 NOI on the same basis (lease-up deals; needs stabilization_year >= 2);
                                          # with cash_rent_start_month it is NOI BEFORE any lease-up rent (the
                                          # occupied-at-close income), since the new rent is added month by month
    stabilization_year: int = 1           # 1 = stabilized at close
    vacant_sf_at_close: Optional[float] = None   # drives the majority-vacant IRR premium
    majority_vacant: Optional[bool] = None       # explicit override; can only ADD the premium
    year_built: Optional[int] = None
    renovation_spend: float = 0.0         # $ total; with renovation_year drives effective vintage (R% rule)
    renovation_year: Optional[int] = None
    effective_vintage: Optional[int] = None      # asserted; can only TIGHTEN (capped at the R%-computed vintage)
    construction_type: Optional[str] = None      # tilt-up|precast|cmu|brick|hybrid|pemb; None = unknown (strictest)
    adders: tuple = ()                    # names from doctrine.ADDERS; only features the subject carries
    # Land at market (v4.53): from >= 3 executed land comps (same zoning class and submarket, <= 36 months,
    # $/SF of land), never assessor land fields. None = no grid -> credit $0, [DATA-GAP: land].
    market_land_value: Optional[float] = None
    land_comp_count: Optional[int] = None
    land_flood_cleared: bool = False      # Ruling 4: no land credit until a FEMA/flood determination clears it
    capex: float = 0.0
    lease_up_carry: float = 0.0
    ask_price: Optional[float] = None
    exit_cap: Optional[float] = None      # override; flagged if below the market cap
    sale_cost_pct: float = 0.0            # doctrine silent; supply if known
    reserves_psf: Optional[float] = None  # None -> D.default_reserves_psf (v4.88: USD 0.50/SF when built before 1970)
    noi_growth: float = D.MARKET_RENT_GROWTH
    # --- v4.54: lease-up timing and expected-value rollover (SKILL.md Lease-Up and Rollover Blocks) ---
    cash_rent_start_month: Optional[int] = None   # first month of cash rent after close (1 = month 1); replaces the
                                                  # linear ramp with partial-year rent in the lease-up years
    lease_expiry_month: Optional[int] = None      # last month of the whole-building lease (months from close); one
                                                  # lease = the whole building, so a multi-tenant rent roll belongs in
                                                  # the full model's suite-level Rollover Block
    gpr: Optional[float] = None                   # stabilization-year gross potential revenue (base rent + recoveries,
                                                  # before vacancy); required with lease_expiry_month
    lease_term_months: Optional[int] = None       # term of each renewal / new lease; rollovers repeat every term
    market_rent_ratio: Optional[float] = None     # market base rent / in-place base rent at the first expiry
    base_rent: Optional[float] = None             # stabilization-year base rent inside gpr; required with market_rent_ratio
    renewal_prob: Optional[float] = None          # None -> Rollover Block (a) default for the SF band
    rollover_downtime_months: Optional[int] = None  # non-renewal downtime incl. free rent; None -> (b) default + 2 mo free
    rollover_cost: float = 0.0                    # EXPECTED re-leasing TI + LC $ per expiry (renewal/new weighted),
                                                  # in first-expiry dollars; later expiries grow at expense growth
    no_lease_expiry_in_hold: bool = False         # assert that no lease expires inside the hold (silences the flag)
    # Risk-tiered IRR add-ons (v4.53). None = not established -> flagged, add-on not applied.
    single_tenant: Optional[bool] = None  # single tenant, or any tenant > 50% of in-place rent
    satellite: Optional[bool] = None      # satellite of an established cluster (+50 bps, tertiary)
    environmental_heavy_use: Optional[bool] = None  # IOS, automotive, legacy manufacturing, dry cleaner, UST
    clean_phase_ii: bool = False          # a clean Phase II in hand lifts the environmental add-on
    new_operating_competency: Optional[bool] = None  # MHC until ORA reaches management scale; never multifamily (v4.60, RE-4.60-5)
    # Single/two-tenant path (v4.82, D23; references/single-two-tenant-path.md). True only when the deal passes the
    # path's scope test; then add-on (b) is tiered +100/+50/+0 from the GOVERNING tenant's inputs (the tenant whose
    # tier is highest). False/absent -> flat +100 whenever single_tenant is True (the standard path).
    single_two_tenant_path: bool = False
    tenant_credit_score: Optional[int] = None     # row 6 credit sub-score 0-3; None = unknown (reads as 0)
    remaining_term_years: Optional[float] = None  # close to expiry, no unexercised options; termination right = earliest date
    tenant_guaranty: Optional[bool] = None        # full guaranty or >= 6 months' rent security; None = unknown (reads as no)
    # Review BLOCK fixes (v4.82): the scope inputs the solver can check, and the second tenant's tier inputs.
    path_tenant_count: Optional[int] = None       # 1 or 2 tenants holding 100% of in-place rent; None = unknown ->
                                                  # standard path (flat +100) with [DATA-GAP: single/two-tenant scope]
    tenant2_credit_score: Optional[int] = None    # second tenant (path_tenant_count=2 only); the higher tier governs
    tenant2_remaining_term_years: Optional[float] = None
    tenant2_guaranty: Optional[bool] = None
    # Refi rate (v4.79, D26): a written lender quote for THIS deal governs when one exists; else 10-yr UST + 200 bps.
    lender_quote_rate: Optional[float] = None     # decimal all-in fixed rate from the quote (e.g. 0.0685)
    lender_quote_source: Optional[str] = None     # lender + document + date; required with lender_quote_rate
    # v4.88: either one returns a pre-1970 reserve to the base (cite the bid or report; the permit, invoice or warranty)
    roof_replacement_cost: Optional[float] = None  # the roof's actual replacement cost, already inside capex
    roof_replaced_year: Optional[int] = None       # year the FULL roof was replaced; counts within 10 years

    def __post_init__(self):
        if self.reserves_psf is None:     # v4.88: the default follows the original year built and the roof
            self.reserves_psf = reserve_default(self)


@dataclass
class Result:
    name: str
    walk_price: float
    binding_leg: str
    legs: dict
    floors: dict
    refi: dict
    ask: dict
    flags: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


# ---------- primitives ----------

def vintage_floor(vintage: Optional[int]) -> float:
    """Linear ramp 65% at/below 1995 -> 60% at/above 2005. Unknown vintage -> strictest (65%)."""
    if vintage is None or vintage <= D.BASIS_RAMP_START:
        return D.BASIS_FLOOR_OLD
    if vintage >= D.BASIS_RAMP_END:
        return D.BASIS_FLOOR_NEW
    frac = (vintage - D.BASIS_RAMP_START) / (D.BASIS_RAMP_END - D.BASIS_RAMP_START)
    return D.BASIS_FLOOR_OLD - frac * (D.BASIS_FLOOR_OLD - D.BASIS_FLOOR_NEW)


def _check_tier_inputs(credit, term_years, guaranty, prefix: str = "tenant_") -> None:
    """Raise ValueError on a malformed tier input (codebase convention: bad inputs are rejected, never priced)."""
    if credit is not None and (isinstance(credit, bool) or not isinstance(credit, int) or not 0 <= credit <= 3):
        raise ValueError(f"{prefix}credit_score must be an integer 0-3 or null")
    if term_years is not None and (isinstance(term_years, bool) or not isinstance(term_years, (int, float))
                                   or not math.isfinite(term_years) or term_years < 0):
        raise ValueError(f"{'remaining_term_years' if prefix == 'tenant_' else prefix + 'remaining_term_years'} "
                         "must be a non-negative number or null")
    if guaranty is not None and not isinstance(guaranty, bool):
        raise ValueError(f"{prefix}guaranty must be true, false or null")


def single_tenant_tier_premium(credit: Optional[int], term_years: Optional[float],
                               guaranty: Optional[bool]) -> float:
    """Add-on (b) on the v4.82 single/two-tenant path (references/single-two-tenant-path.md section 4).
    First match wins, so every input combination has exactly one tier; unknowns (None) read conservatively.
    Malformed inputs (credit outside 0-3 or a bool, negative/non-finite term, non-bool guaranty) raise ValueError."""
    _check_tier_inputs(credit, term_years, guaranty)
    if term_years is None or term_years < 4:
        return D.SINGLE_TENANT_PREMIUM                    # row 1: term < 4 yrs or unknown, any credit
    if credit is None or credit <= 1:
        return D.SINGLE_TENANT_PREMIUM                    # row 2: credit 0-1 or unknown
    if credit >= 3:
        return D.SINGLE_TENANT_TIER_LOW                   # row 3: credit 3, term >= 4
    if term_years >= 7 and guaranty is True:
        return D.SINGLE_TENANT_TIER_LOW                   # row 4: credit 2, term >= 7, guaranty confirmed
    return D.SINGLE_TENANT_TIER_MID                       # rows 5-6: credit 2, term 4-7, or >= 7 without guaranty


def irr_addons(majority_vacant: bool = False, single_tenant: bool = False, tertiary: bool = False,
               environmental: bool = False, new_competency: bool = False,
               single_tenant_premium: Optional[float] = None, single_tenant_label: Optional[str] = None) -> list:
    """Risk-tiered add-ons (SKILL.md STAGE 1 IRR floor, v4.53). They stack. Returns [(label, decimal)].
    single_tenant_premium: the v4.82 path tier for add-on (b); None = flat SINGLE_TENANT_PREMIUM. A 0 tier is
    still listed (with its label) so the floor line names it."""
    out = []
    if majority_vacant:
        out.append((">50% SF vacant at close", D.MAJORITY_VACANT_PREMIUM))
    if single_tenant:
        if single_tenant_premium is None:
            out.append(("single tenant / tenant >50% of rent", D.SINGLE_TENANT_PREMIUM))
        else:
            out.append((single_tenant_label or "single/two-tenant tier (v4.82)", single_tenant_premium))
    if tertiary:
        out.append(("tertiary market", D.TERTIARY_MARKET_PREMIUM))
    if environmental:
        out.append(("environmental-heavy use, no clean Phase II", D.ENVIRONMENTAL_PREMIUM))
    if new_competency:
        out.append(("new operating competency", D.NEW_COMPETENCY_PREMIUM))
    return out


def irr_floor(ust: float, majority_vacant: bool, **addons) -> float:
    base = max(D.IRR_FLOOR_MIN, ust + D.IRR_FLOOR_UST_SPREAD)
    return base + sum(v for _, v in irr_addons(majority_vacant, **addons))


def credited_land(allin: float, market_land: float) -> float:
    """v4.53: credited land = MIN(market land value, 60% x all-in)."""
    return min(market_land, D.LAND_CREDIT_CAP * max(allin, 0.0))


def max_allin_basis(improvements_low: float, v_floor: float, market_land: float) -> float:
    """Largest all-in with all-in - MIN(L, 0.6 x all-in) <= (1 - floor) x improvements_low.

    The left side is strictly increasing in all-in, so the answer is unique: the fixed point of the
    iteration A <- (1 - floor) x B + MIN(L, 0.6 x A), which in closed form is
    MIN((1 - floor) x B + L, (1 - floor) x B / 0.4). The first term holds while the 60% cap does not
    bind (L <= 1.5 x (1 - floor) x B)."""
    allowed = (1 - v_floor) * improvements_low
    return min(allowed + market_land, allowed / (1 - D.LAND_CREDIT_CAP))


def annual_debt_constant(rate: float, years: int = D.REFI_AMORT_YEARS) -> float:
    i, n = rate / 12, years * 12
    if i == 0:
        return 1 / years
    return 12 * i / (1 - (1 + i) ** -n)


def loan_balance(loan: float, rate: float, years_paid: float, amort: int = D.REFI_AMORT_YEARS) -> float:
    i, n, k = rate / 12, amort * 12, round(years_paid * 12)
    if i == 0:
        return loan * (1 - k / n)
    pmt = loan * i / (1 - (1 + i) ** -n)
    return loan * (1 + i) ** k - pmt * ((1 + i) ** k - 1) / i


def npv(rate: float, flows: list) -> float:
    return sum(cf / (1 + rate) ** t for t, cf in enumerate(flows))


def irr(flows: list, lo: float = -0.99, hi: float = 1.0) -> Optional[float]:
    """Bisection IRR; None when no sign change in [lo, hi]."""
    f_lo, f_hi = npv(lo, flows), npv(hi, flows)
    if f_lo * f_hi > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        f_mid = npv(mid, flows)
        if f_lo * f_mid <= 0:
            hi = mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) / 2


def normalize_market(market: Optional[str]) -> Optional[str]:
    if market is None:
        return None
    if market in D.RCT_MARKETS or market in D.EXIT_CAPS:
        return market
    return D.MARKET_ALIASES.get(market.strip().lower(), market)


# ---------- validation ----------

def validate(deal: Deal) -> None:
    """Reject inputs that would price a deal looser than doctrine."""
    for f in ("sf", "stabilized_noi", "in_place_noi", "vacant_sf_at_close", "renovation_spend", "market_land_value",
              "capex", "lease_up_carry", "ask_price", "exit_cap", "sale_cost_pct", "reserves_psf", "noi_growth",
              "gpr", "market_rent_ratio", "base_rent", "renewal_prob", "rollover_cost"):
        v = getattr(deal, f)
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)):
            raise ValueError(f"{f} must be a finite number (got {v!r})")
    if deal.sf <= 0:
        raise ValueError("sf must be positive")
    if not 1 <= deal.stabilization_year < D.HOLD_YEARS:
        raise ValueError("stabilization_year must be 1-9 (refi must occur inside the 10-yr hold)")
    if deal.in_place_noi is None and isinstance(deal.stabilization_year, int) and deal.stabilization_year > 1:
        raise ValueError("stabilization_year >= 2 needs in_place_noi (otherwise the lease-up ramp starts at "
                         "full stabilized NOI)")
    if deal.in_place_noi is not None and deal.stabilization_year == 1:
        raise ValueError("in_place_noi given but stabilization_year=1 — set the lease-up year or drop in_place_noi")
    if not isinstance(deal.stabilization_year, int) or isinstance(deal.stabilization_year, bool):
        raise ValueError("stabilization_year must be an integer")
    for f in ("capex", "lease_up_carry", "market_land_value", "reserves_psf", "sale_cost_pct", "renovation_spend"):
        v = getattr(deal, f)
        if v is not None and v < 0:
            raise ValueError(f"{f} cannot be negative")
    if deal.land_comp_count is not None and (isinstance(deal.land_comp_count, bool)
                                             or not isinstance(deal.land_comp_count, int) or deal.land_comp_count < 0):
        raise ValueError("land_comp_count must be a non-negative integer")
    validate_roof(deal)
    for f in ("land_flood_cleared", "clean_phase_ii"):
        if not isinstance(getattr(deal, f), bool):
            raise ValueError(f"{f} must be true or false")
    for f in ("single_tenant", "satellite", "environmental_heavy_use", "new_operating_competency"):
        v = getattr(deal, f)
        if v is not None and not isinstance(v, bool):
            raise ValueError(f"{f} must be true, false or null")
    _validate_tier_inputs(deal)
    if deal.sale_cost_pct >= 1:
        raise ValueError("sale_cost_pct must be a decimal < 1")
    if deal.vacant_sf_at_close is not None and not 0 <= deal.vacant_sf_at_close <= deal.sf:
        raise ValueError("vacant_sf_at_close must be between 0 and sf")
    unknown_adders = set(deal.adders) - set(D.ADDERS)
    if unknown_adders:
        raise ValueError(f"unknown adders {sorted(unknown_adders)}; allowed: {sorted(D.ADDERS)}")
    if len(set(deal.adders)) != len(deal.adders) or D.NON_STACKING_ADDERS <= set(deal.adders):
        raise ValueError("adders may not repeat, and site_work and paving_lighting never stack")
    if deal.construction_type is not None and deal.construction_type.lower() not in {*D.CONSTRUCTION_MULT, "pemb"}:
        raise ValueError(f"unknown construction_type '{deal.construction_type}'")
    if deal.exit_cap is not None and not 0.03 <= deal.exit_cap <= 0.20:
        raise ValueError("exit_cap must be a decimal between 0.03 and 0.20")
    if not 0 <= deal.noi_growth <= 0.10:
        raise ValueError("noi_growth must be a decimal between 0 and 0.10")
    if deal.lender_quote_rate is not None:
        r = deal.lender_quote_rate
        if isinstance(r, bool) or not isinstance(r, (int, float)) or not math.isfinite(r) or not 0.01 <= r <= 0.20:
            raise ValueError("lender_quote_rate must be a decimal between 0.01 and 0.20")
        if not isinstance(deal.lender_quote_source, str) or not deal.lender_quote_source.strip():
            raise ValueError("lender_quote_rate needs lender_quote_source (lender, document, date)")
    elif deal.lender_quote_source is not None:
        raise ValueError("lender_quote_source given without lender_quote_rate")
    _validate_rollover(deal)
    this_year = date.today().year
    for f in ("effective_vintage", "renovation_year", "year_built"):
        v = getattr(deal, f)
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not 1800 <= v <= this_year):
            raise ValueError(f"{f} must be a past year")
    if deal.effective_vintage is not None and deal.year_built is not None and deal.effective_vintage < deal.year_built:
        raise ValueError("effective_vintage cannot precede year_built")
    if deal.renovation_spend > 0 and (deal.renovation_year is None or deal.year_built is None):
        raise ValueError("renovation_spend needs renovation_year and year_built")
    if deal.renovation_year is not None and deal.year_built is not None and deal.renovation_year < deal.year_built:
        raise ValueError("renovation_year cannot precede year_built")


def _validate_rollover(deal: Deal) -> None:
    """v4.54 lease-up timing and rollover inputs: reject anything the model would ignore or misprice."""
    for f in ("cash_rent_start_month", "lease_expiry_month", "rollover_downtime_months", "lease_term_months"):
        v = getattr(deal, f)
        if v is not None and (isinstance(v, bool) or not isinstance(v, int) or v < 1):
            raise ValueError(f"{f} must be a positive integer month")
    if not isinstance(deal.no_lease_expiry_in_hold, bool):
        raise ValueError("no_lease_expiry_in_hold must be true or false")
    s = deal.stabilization_year
    stab_start = 12 * (s - 1) + 1                  # first month of the stabilization year
    if deal.cash_rent_start_month is not None:
        if s == 1:
            raise ValueError("cash_rent_start_month needs a lease-up (stabilization_year >= 2); it would be ignored")
        if deal.cash_rent_start_month > stab_start:
            raise ValueError("cash_rent_start_month falls after the stabilization year begins")
        if deal.cash_rent_start_month <= stab_start - 12:
            raise ValueError("cash_rent_start_month leaves a full year of rent before the stabilization year — "
                             "stabilization_year is misstated")
    if deal.renewal_prob is not None and not 0 <= deal.renewal_prob <= 1:
        raise ValueError("renewal_prob must be a decimal between 0 and 1")
    if deal.rollover_cost < 0:
        raise ValueError("rollover_cost cannot be negative")
    rollover_only = ("gpr", "lease_term_months", "market_rent_ratio", "base_rent", "renewal_prob",
                     "rollover_downtime_months")
    if deal.lease_expiry_month is None:
        given = [f for f in rollover_only if getattr(deal, f) is not None] + (["rollover_cost"] if deal.rollover_cost else [])
        if given:
            raise ValueError(f"{', '.join(given)} given without lease_expiry_month — they would be ignored")
        return
    if deal.no_lease_expiry_in_hold and deal.lease_expiry_month <= 12 * (D.HOLD_YEARS + 1):
        raise ValueError("no_lease_expiry_in_hold contradicts a lease_expiry_month inside the hold or the exit year")
    if deal.lease_expiry_month < stab_start:
        raise ValueError("lease_expiry_month falls before the stabilization year: space vacant or rolling during "
                         "lease-up is the Lease-Up Block's, never both blocks on one lease")
    if deal.cash_rent_start_month is not None and deal.lease_expiry_month < deal.cash_rent_start_month:
        raise ValueError("lease_expiry_month precedes cash_rent_start_month")
    if deal.gpr is None:
        raise ValueError("lease_expiry_month needs gpr (gross potential revenue): downtime is priced on gross "
                         "revenue, with operating expenses still paid")
    if deal.gpr <= 0:
        raise ValueError("gpr must be positive")
    if deal.gpr * (1 - D.STRUCTURAL_VACANCY) * (1 - D.MGMT_FEE_EGI - D.CREDIT_LOSS_EGI) < deal.stabilized_noi:
        raise ValueError("gpr is below stabilized_noi grossed up for the 5% vacancy line, management and credit "
                         "loss (it would imply negative operating expenses) — gpr must be gross revenue")
    _, m = _renewal_defaults(deal)
    if deal.lease_term_months is not None and deal.lease_term_months <= max(12, m):
        raise ValueError("lease_term_months must exceed 12 months and the rollover downtime")
    if (deal.market_rent_ratio is None) != (deal.base_rent is None):
        raise ValueError("market_rent_ratio and base_rent go together")
    if deal.market_rent_ratio is not None:
        if not 0.25 <= deal.market_rent_ratio <= 2.0:
            raise ValueError("market_rent_ratio must be between 0.25 and 2.0")
        if not 0 < deal.base_rent <= deal.gpr:
            raise ValueError("base_rent must be positive and no more than gpr")


# ---------- deal model ----------

def _construction_mult(deal: Deal, flags: list) -> tuple[float, float]:
    """Returns (multiplier for basis/walk, multiplier for R% denominator)."""
    t = (deal.construction_type or "").lower()
    if t in D.CONSTRUCTION_MULT:
        m = D.CONSTRUCTION_MULT[t]
        return m, m
    tilt = next(m for bound, m in D.PEMB_TILT if deal.sf < bound)
    if t == "pemb":
        if deal.sf > D.MAX_SF_PER_BUILDING:
            flags.append("[EST: outside band] PEMB tilt above 50,000 SF")
        return tilt, tilt
    flags.append("[DATA-GAP: construction type] strictest PEMB multiplier applied (R% at x1.00)")
    return min(tilt, D.UNKNOWN_MULT_CAP), 1.00


def _effective_vintage(deal: Deal, point_psf_r: float, flags: list) -> Optional[float]:
    """R% rule (SKILL.md STAGE 1 renovation effective-vintage rule), continuous (no rounding). An asserted effective_vintage can only tighten:
    it is capped at the vintage the documented renovation spend supports."""
    computed = deal.year_built
    if deal.renovation_spend > 0:
        r = deal.renovation_spend / deal.sf / point_psf_r
        yb, ry = deal.year_built, deal.renovation_year
        if r >= D.RENO_FULL_RESET:
            computed = ry
        elif r >= D.RENO_NO_SHIFT:
            computed = yb + (r - D.RENO_NO_SHIFT) / (D.RENO_FULL_RESET - D.RENO_NO_SHIFT) * (ry - yb)
    if deal.effective_vintage is not None:
        if computed is None or deal.effective_vintage > computed:
            flags.append(f"Asserted effective vintage {deal.effective_vintage} not supported by documented "
                         f"renovation spend (R%) — capped at {computed if computed is not None else 'unknown'}")
            return computed
        return deal.effective_vintage
    return computed


def _exit_cap(deal: Deal, market: Optional[str], flags: list) -> float:
    market_cap = D.EXIT_CAPS.get(market or "")
    if deal.exit_cap is not None:
        ref = market_cap if market_cap is not None else D.DEFAULT_EXIT_CAP
        if deal.exit_cap < ref:
            flags.append(f"Exit cap override {deal.exit_cap:.2%} is BELOW the doctrine cap {ref:.2%} "
                         f"({market or 'default'}) — looser than doctrine")
        elif deal.exit_cap > ref:
            flags.append(f"Exit cap override {deal.exit_cap:.2%} is above the doctrine cap {ref:.2%} — "
                         f"refi and DSCR floor tested at the doctrine cap (stricter)")
        return deal.exit_cap
    if market_cap is None:
        flags.append(f"Exit cap: no market match for '{deal.market}' — default {D.DEFAULT_EXIT_CAP:.2%} used")
        return D.DEFAULT_EXIT_CAP
    return market_cap


def _renewal_defaults(deal: Deal) -> tuple[float, int]:
    """Rollover Block (a)/(b) defaults by SF band; downtime gets the Lease-Up Block's 2 months free on top."""
    p = deal.renewal_prob
    m = deal.rollover_downtime_months
    if p is None:
        p = next(v for bound, v in D.RENEWAL_PROB_BY_SF if deal.sf < bound)
    if m is None:
        m = next(v for bound, v in D.ROLLOVER_DOWNTIME_BY_SF if deal.sf < bound) + D.LEASE_UP_FREE_MONTHS
    return p, m


@dataclass
class _Calendar:
    """Expected lease state by month 1..last (index 0 unused). excess[j] = sum over live branches of
    weight x (rent level - 1), dark branches at the market level; dark[j] = probability the space is dark;
    events = (expiry month, probability the lease expiring that month exists)."""
    excess: list
    dark: list
    events: list


def _calendar(deal: Deal, last_month: int) -> _Calendar:
    """Doctrine cash-flow method, branch by branch: at each expiry the lease renews with probability p
    (rent captures RENEWAL_CAPTURE of the gap to market, next expiry at e + term) or goes dark for the
    downtime and re-leases at market (next expiry at e + vacant downtime + term: free rent sits inside the term,
    Gabriel ruling 2026-11-14). Branches expiring in the same month
    merge exactly (revenue is linear in probability and rent level). Without lease_term_months the lease after
    the first expiry never expires."""
    excess, dark, events = [0.0] * (last_month + 1), [0.0] * (last_month + 1), []
    if deal.lease_expiry_month is None:
        return _Calendar(excess, dark, events)
    p, m = _renewal_defaults(deal)
    mkt = 1.0 if deal.market_rent_ratio is None else deal.market_rent_ratio
    term = deal.lease_term_months

    def span(w, a, b, level, is_dark):
        for j in range(max(a, 1), min(b, last_month) + 1):
            excess[j] += w * (level - 1)
            if is_dark:
                dark[j] += w

    pending = {}

    def expire_at(e, w, level):
        if e > last_month or w <= 0:          # an expiry in the last month still books its cost that year
            return
        if e in pending:
            w0, l0 = pending[e]
            pending[e] = (w0 + w, (w0 * l0 + w * level) / (w0 + w))
        else:
            pending[e] = (w, level)

    span(1.0, 1, deal.lease_expiry_month, 1.0, False)
    expire_at(deal.lease_expiry_month, 1.0, 1.0)
    while pending:
        e = min(pending)
        w, level = pending.pop(e)
        events.append((e, w))
        renewed = level + (mkt - level) * D.RENEWAL_CAPTURE
        nxt = e + term if term else last_month
        span(w * p, e + 1, nxt, renewed, False)
        if term:
            expire_at(nxt, w * p, renewed)
        span(w * (1 - p), e + 1, e + m, mkt, True)
        # Gabriel ruling 2026-11-14: free rent sits inside the new lease's term, so the term runs from the end
        # of the vacant (b) downtime: m includes the free months (dark here, inside the vacancy line)
        nxt = e + max(m - D.LEASE_UP_FREE_MONTHS, 0) + term if term else last_month
        span(w * (1 - p), e + m + 1, nxt, mkt, False)
        if term:
            expire_at(nxt, w * (1 - p), mkt)
    return _Calendar(excess, dark, events)


def _rollover_delta_noi(deal: Deal, t: int, cal: _Calendar) -> float:
    """Change to year t NOI from rollover downtime and rent reset, against the stabilized NOI line (which
    nets the 5% structural vacancy). Gross-revenue basis: operating expenses do not fall when the space is
    dark; management fee and credit loss move with EGI. Vacancy line = MAX(5% x gross revenue, expected
    downtime revenue); a dark month loses the new lease's market rent plus recoveries."""
    if not cal.events:
        return 0.0
    g = (1 + deal.noi_growth) ** (t - deal.stabilization_year)
    gpr_t = deal.gpr * g
    base_t = (deal.base_rent or 0.0) * g
    mkt = 1.0 if deal.market_rent_ratio is None else deal.market_rent_ratio
    months = range(12 * (t - 1) + 1, 12 * t + 1)
    revenue = sum(gpr_t + cal.excess[j] * base_t for j in months) / 12
    downtime = sum(cal.dark[j] for j in months) * (gpr_t + (mkt - 1) * base_t) / 12
    vacancy_line = max(D.STRUCTURAL_VACANCY * revenue, downtime)
    d_egi = (revenue - gpr_t) - (vacancy_line - D.STRUCTURAL_VACANCY * gpr_t)
    return d_egi * (1 - D.MGMT_FEE_EGI - D.CREDIT_LOSS_EGI)


def noi_path(deal: Deal, years: int = D.HOLD_YEARS + 1) -> list:
    """NOI net of reserves for years 1..years. Lease-up: linear ramp to stabilization, or partial-year rent
    from cash_rent_start_month when given. Stabilized years: market growth plus the rollover delta
    (_rollover_delta_noi; expiries are validated to fall on or after the stabilization year)."""
    s = max(1, deal.stabilization_year)
    start = deal.stabilized_noi if deal.in_place_noi is None else deal.in_place_noi
    cal = _calendar(deal, 12 * years)
    out = []
    for t in range(1, years + 1):
        if t >= s:
            gross = deal.stabilized_noi * (1 + deal.noi_growth) ** (t - s)
            gross += _rollover_delta_noi(deal, t, cal)
        elif deal.cash_rent_start_month is not None:
            lo = 12 * (t - 1) + 1
            cash = max(0, 12 * t - max(lo, deal.cash_rent_start_month) + 1) / 12
            gross = start + (deal.stabilized_noi - start) * cash
        else:
            gross = start + (deal.stabilized_noi - start) * (t - 1) / (s - 1)
        reserves = deal.reserves_psf * deal.sf * (1 + D.EXPENSE_GROWTH) ** (t - 1)
        out.append(gross - reserves)
    return out


def _rollover_cost_years(deal: Deal, years: int) -> list:
    """(year, expected cost) per expiry event: the cost lands in the year of the expiry month (renewal TI/LC is
    committed before the lease ends; booking it earlier is the conservative side), weighted by the probability
    that the expiring lease exists, in first-expiry dollars grown at expense growth."""
    events = _calendar(deal, 12 * years).events
    if not events:
        return []
    yr = lambda e: (e - 1) // 12 + 1
    y0 = yr(events[0][0])
    return [(yr(e), w * deal.rollover_cost * (1 + D.EXPENSE_GROWTH) ** (yr(e) - y0)) for e, w in events]


def cash_path(deal: Deal, years: int = D.HOLD_YEARS + 1) -> list:
    """Cash flow before debt: NOI less the expected re-leasing cost at each modeled expiry."""
    path = noi_path(deal, years)
    for y, cost in _rollover_cost_years(deal, years):
        if 1 <= y <= years:
            path[y - 1] -= cost
    return path


def _reversion(deal: Deal, cap: float) -> float:
    """Net sale proceeds at the end of the hold: the exit cap on year-11 NOI (year-11 downtime is capitalized,
    stricter than a one-time buyer credit), less the expected re-leasing cost of any year-11 expiry, which the
    hold's cash flows never carry (a buyer credit off the proceeds)."""
    noi = noi_path(deal)
    year11_cost = noi[D.HOLD_YEARS] - cash_path(deal)[D.HOLD_YEARS]
    return noi[D.HOLD_YEARS] / cap * (1 - deal.sale_cost_pct) - year11_cost


def _unlevered_pv(deal: Deal, rate: float, cap: float) -> float:
    flows = [0.0] + cash_path(deal)[: D.HOLD_YEARS]
    flows[-1] += _reversion(deal, cap)
    return npv(rate, flows)


def _price_from_allin(allin: float, deal: Deal) -> float:
    return (allin - deal.capex - deal.lease_up_carry) / (1 + D.CLOSING_COST)


def _allin(price: float, deal: Deal) -> float:
    return price * (1 + D.CLOSING_COST) + deal.capex + deal.lease_up_carry


def _refi(deal: Deal, price: float, ust: float, cap: float) -> dict:
    s = deal.stabilization_year
    path = noi_path(deal)
    stab_noi = path[s - 1]
    if deal.lender_quote_rate is not None:   # D26 (v4.79): lender quote governs when one exists
        rate, basis = deal.lender_quote_rate, f"lender quote ({deal.lender_quote_source})"
    else:
        rate, basis = ust + D.REFI_SPREAD, "10-yr UST + 200 bps (no lender quote)"
    k = annual_debt_constant(rate)
    value = max(0.0, stab_noi / cap)
    loan_ltv = D.PER_PROPERTY_LTV_CEILING * value
    loan_dscr = max(0.0, stab_noi / (D.DSCR_FLOOR * k))
    loan = min(loan_ltv, loan_dscr)
    dscr_at_65 = stab_noi / (loan_ltv * k) if loan_ltv > 0 else None
    net_proceeds = loan * (1 - D.REFI_FINANCING_COST)

    # Levered (reported only): all-cash close, refi at end of stabilization year, payoff at exit.
    flows = [-_allin(price, deal)] + cash_path(deal)[: D.HOLD_YEARS]
    flows[s] += net_proceeds
    for t in range(s + 1, D.HOLD_YEARS + 1):
        flows[t] -= loan * k
    flows[-1] += _reversion(deal, cap)
    flows[-1] -= loan_balance(loan, rate, D.HOLD_YEARS - s)
    return {
        "refi_rate": rate,
        "refi_rate_basis": basis,
        "debt_constant": k,
        "stabilized_value": value,
        "loan": loan,
        "net_refi_proceeds": net_proceeds,
        "binding_constraint": "n/a (no NOI)" if loan_ltv <= 0 else ("DSCR" if loan_dscr < loan_ltv else "LTV"),
        "dscr_at_65_ltv": dscr_at_65,
        "dscr_floor_pass": dscr_at_65 is not None and dscr_at_65 >= D.DSCR_FLOOR,
        "breakeven_exit_cap": D.PER_PROPERTY_LTV_CEILING * D.DSCR_FLOOR * k,
        "levered_irr_reported": irr(flows) if loan > 0 else None,
    }


def _improvements_discount(allin: float, land: float, improvements: float) -> float:
    """v4.53 Basis discount: measured on the improvements only, after the land credit."""
    return 1 - (allin - credited_land(allin, land)) / improvements


def _market_land(deal: Deal, flags: list) -> float:
    """Market land value admitted to the basis test (v4.53 + Ruling 4). Anything short of a cleared,
    >= 3-comp market value credits $0 and says why."""
    if deal.market_land_value is None:
        flags.append("[DATA-GAP: land] no market land value — land credit $0 (needs >= 3 executed land comps, "
                     "same zoning class and submarket, <= 36 months; never assessor land fields)")
        return 0.0
    if deal.market_land_value == 0:
        return 0.0
    if deal.land_comp_count is None or deal.land_comp_count < D.LAND_COMP_MIN:
        flags.append(f"[DATA-GAP: land comps] market land value rests on {deal.land_comp_count or 0} executed "
                     f"comp(s), needs >= {D.LAND_COMP_MIN} — land credit $0")
        return 0.0
    if not deal.land_flood_cleared:
        flags.append("Ruling 4: no FEMA/flood determination clearing the land — land credit $0 "
                     "(report the verified-dry figure as an upside band)")
        return 0.0
    flags.append(f"Land at market [est]: ${deal.market_land_value:,.0f} from {deal.land_comp_count} executed land "
                 f"comps — credit capped at {D.LAND_CREDIT_CAP:.0%} of all-in; cite the grid and the flood determination")
    return float(deal.market_land_value)


def _validate_tier_inputs(deal) -> None:
    """v4.82 single/two-tenant path inputs. Tier inputs without the path flag are an error, never silently ignored."""
    path = getattr(deal, "single_two_tenant_path", False)
    credit = getattr(deal, "tenant_credit_score", None)
    term = getattr(deal, "remaining_term_years", None)
    guar = getattr(deal, "tenant_guaranty", None)
    count = getattr(deal, "path_tenant_count", None)
    t2 = (getattr(deal, "tenant2_credit_score", None), getattr(deal, "tenant2_remaining_term_years", None),
          getattr(deal, "tenant2_guaranty", None))
    if not isinstance(path, bool):
        raise ValueError("single_two_tenant_path must be true or false")
    _check_tier_inputs(credit, term, guar)
    _check_tier_inputs(*t2, prefix="tenant2_")
    if count is not None and (isinstance(count, bool) or not isinstance(count, int) or count not in (1, 2)):
        raise ValueError("path_tenant_count must be 1 or 2 (tenants holding 100% of in-place rent) or null")
    if not path and (credit is not None or term is not None or guar is not None):
        raise ValueError("tenant_credit_score / remaining_term_years / tenant_guaranty need "
                         "single_two_tenant_path=true (the v4.82 path scope test); the standard path ignores them")
    if not path and (count is not None or any(v is not None for v in t2)):
        raise ValueError("path_tenant_count / tenant2_* need single_two_tenant_path=true (the v4.82 path scope "
                         "test); the standard path ignores them")
    if any(v is not None for v in t2) and count != 2:
        raise ValueError("tenant2_* inputs need path_tenant_count=2")
    if path and getattr(deal, "single_tenant", None) is not True:
        raise ValueError("single_two_tenant_path=true needs single_tenant=true: the tier only replaces add-on (b) "
                         "where it fires (single tenant or one tenant > 50% of in-place rent)")


TERM_CONFLICT_TOLERANCE_YEARS = 0.25   # remaining_term_years vs lease_expiry_month / 12: the shorter always governs;
                                       # CHECK flag beyond this, or when the two sit in different term bands


def _term_band(years: float) -> int:
    """Section 4 term bands: 0 = under 4 yrs, 1 = 4 to under 7, 2 = 7 or more."""
    return 0 if years < 4 else (1 if years < 7 else 2)


def _path_scope_failure(deal) -> Optional[tuple]:
    """Scope tests 1-2 of references/single-two-tenant-path.md section 1 that the solver can see.
    Returns None when they pass, else (reason, is_data_gap). Tests 3-4 (no tenant under notice, not a Gate 6
    alternative asset) stay the caller's to confirm."""
    count = getattr(deal, "path_tenant_count", None)
    if count is None:
        return ("path_tenant_count unknown: tenancy test (one tenant, or two tenants together, hold 100% of "
                "in-place rent) not established", True)
    if deal.majority_vacant is True:
        return ("occupancy test failed: majority_vacant=true (fewer than 50% of SF leased and occupied at close)",
                False)
    vac = deal.vacant_sf_at_close
    if vac is None:
        return ("occupancy at close unknown: set vacant_sf_at_close (the path needs at least 50% of SF leased "
                "and occupied at close)", True)
    if vac >= deal.sf:
        return ("occupancy test failed: fully vacant at close", False)
    if vac / deal.sf > 0.5:
        return (f"occupancy test failed: {vac / deal.sf:.0%} of SF vacant at close (majority-vacant)", False)
    if count == 2 and all(getattr(deal, f, None) is None for f in
                          ("tenant2_credit_score", "tenant2_remaining_term_years", "tenant2_guaranty")):
        return ("two tenants but no second-tenant inputs (tenant2_credit_score, tenant2_remaining_term_years, "
                "tenant2_guaranty): the higher tenant's tier cannot be read", True)
    return None


def _fmt_tier_inputs(credit, term, guar) -> str:
    return (f"credit {credit if credit is not None else 'unknown'}, "
            f"term {f'{term:.1f} yrs' if term is not None else 'unknown'}, "
            f"guaranty {'yes' if guar else ('unknown' if guar is None else 'no')}")


def _path_tier(deal, flags: list) -> tuple:
    """(premium, label) for add-on (b) on the v4.82 path; (None, None) = standard path, flat +100."""
    fail = _path_scope_failure(deal)
    if fail is not None:
        reason, gap = fail
        head = "[DATA-GAP: single/two-tenant scope] " if gap else ""
        flags.append(f"{head}Tenancy path: standard ({reason}) — add-on (b) stays the flat "
                     f"+{D.SINGLE_TENANT_PREMIUM * 10000:.0f} bps, the v4.82 tier is not applied")
        return None, None
    count = deal.path_tenant_count
    tenants = [[deal.tenant_credit_score, deal.remaining_term_years, deal.tenant_guaranty]]
    if count == 2:
        tenants.append([deal.tenant2_credit_score, deal.tenant2_remaining_term_years, deal.tenant2_guaranty])
    if deal.lease_expiry_month is not None:
        le_years = deal.lease_expiry_month / 12
        if count == 1 and tenants[0][1] is not None:
            # Always the shorter term (review follow-up): a conflict inside the tolerance can still cross a tier line.
            stated = tenants[0][1]
            shorter = min(stated, le_years)
            if abs(stated - le_years) > TERM_CONFLICT_TOLERANCE_YEARS or _term_band(stated) != _term_band(le_years):
                why = (f"by more than {TERM_CONFLICT_TOLERANCE_YEARS} yr"
                       if abs(stated - le_years) > TERM_CONFLICT_TOLERANCE_YEARS
                       else "across a tier line (4 or 7 yrs)")
                flags.append(f"CHECK: remaining_term_years {stated:.2f} conflicts with lease_expiry_month "
                             f"{deal.lease_expiry_month} ({le_years:.2f} yrs) {why} — the tier uses the shorter, "
                             f"{shorter:.2f} yrs; reconcile against the lease")
            tenants[0][1] = shorter
        elif count == 2:
            # The cash flow rolls the whole building at lease_expiry_month, so no tenant's term can run past it.
            for i, t in enumerate(tenants):
                if t[1] is not None and t[1] > le_years:
                    flags.append(f"CHECK: tenant {i + 1} remaining term {t[1]:.2f} yrs capped at lease_expiry_month "
                                 f"{deal.lease_expiry_month} ({le_years:.2f} yrs), where the modeled cash flow rolls "
                                 "the whole building — confirm each tenant's term from its lease")
                    t[1] = le_years
    tiers = [single_tenant_tier_premium(*t) for t in tenants]
    gov = max(range(len(tiers)), key=lambda i: tiers[i])     # highest add-on governs; ties -> tenant 1
    prem = tiers[gov]
    for i, t in enumerate(tenants):
        gaps = [n for n, v in (("tenant credit", t[0]), ("remaining term", t[1]), ("guaranty", t[2])) if v is None]
        if t[2] is None and t[0] is not None and t[1] is not None and (t[0] != 2 or t[1] < 7):
            gaps.remove("guaranty")      # guaranty changes the tier only for credit 2 with term >= 7 yrs
        if gaps:
            who = "" if count == 1 else f" (tenant {i + 1})"
            flags.append(f"[DATA-GAP: {', '.join(gaps)}]{who} single/two-tenant tier read conservatively "
                         f"(unknown credit = 0, unknown term = under 4 yrs, unknown guaranty = none)")
    if count == 1:
        label = f"single/two-tenant tier v4.82 ({_fmt_tier_inputs(*tenants[0])})"
    else:
        other = 1 - gov
        label = (f"single/two-tenant tier v4.82 (governing tenant {gov + 1} of 2: {_fmt_tier_inputs(*tenants[gov])}; "
                 f"tenant {other + 1}: +{tiers[other] * 10000:.0f} bps)")
    flags.append(f"Add-on (b) on the v4.82 single/two-tenant path: +{prem * 10000:.0f} bps — {label}; "
                 "Tenancy path: single/two-tenant (v4.82). Occupancy (at least 50% of SF leased and occupied at "
                 "close) checked from vacant_sf_at_close; the caller confirms the rest of the scope test: one "
                 "tenant, or two tenants together, hold 100% of in-place rent; no in-place tenant under notice; "
                 "not a Gate 6 automotive, retail-only or office-only asset")
    return prem, label


def _irr_addons(deal: Deal, market: Optional[str], flags: list) -> dict:
    """v4.53 risk-tiered add-ons other than majority-vacant (that one is derived in _is_majority_vacant)."""
    # Gabriel ruling 2026-11-14: every add-on input that is not stated is flagged, never a silent "no".
    # No vacancy exemption: a vacant building leasing to one tenant is exactly the single-tenant risk.
    if deal.single_tenant is None:
        flags.append("[DATA-GAP: tenant concentration] single-tenant / >50%-of-rent IRR add-on (+100 bps) not "
                     "tested — set single_tenant (for a vacant building: the expected lease-up tenancy)")
    if deal.satellite is None and market not in D.TERTIARY_MARKETS:
        flags.append("[DATA-GAP: satellite] tertiary/satellite IRR add-on (+50 bps) not tested — set satellite")
    if deal.environmental_heavy_use is None:
        flags.append("[DATA-GAP: environmental use] environmental-heavy-use IRR add-on (+50 bps) not tested — "
                     "set environmental_heavy_use")
    if deal.new_operating_competency is None:
        flags.append("[DATA-GAP: operating competency] new-competency IRR add-on (+100 bps) not tested — "
                     "set new_operating_competency (MHC only; multifamily = false, RE-4.60-5)")
    if (market not in D.EXIT_CAPS or market in D.NON_CANONICAL_EXIT_ROWS) and not deal.satellite:
        flags.append("Off-cluster market: any IRR premium is per-deal judgment (SKILL.md STAGE 1) — state it")
    st_prem, st_label = None, None
    if getattr(deal, "single_two_tenant_path", False) and deal.single_tenant:
        st_prem, st_label = _path_tier(deal, flags)
    return {"single_tenant": bool(deal.single_tenant),
            "single_tenant_premium": st_prem, "single_tenant_label": st_label,
            "tertiary": market in D.TERTIARY_MARKETS or bool(deal.satellite),
            "environmental": bool(deal.environmental_heavy_use) and not deal.clean_phase_ii,
            "new_competency": bool(deal.new_operating_competency)}


def _is_majority_vacant(deal: Deal, flags: list) -> bool:
    derived = None
    if deal.vacant_sf_at_close is not None:
        derived = deal.vacant_sf_at_close / deal.sf > 0.5
    if deal.majority_vacant is False and derived:
        flags.append("majority_vacant=False overridden: vacant_sf_at_close > 50% of SF")
    lease_up = deal.in_place_noi is not None or deal.stabilization_year > 1 or deal.lease_up_carry > 0
    # Only an explicit True (premium applied) silences this; an unverified False does not.
    if derived is None and deal.majority_vacant is not True and lease_up:
        flags.append("[DATA-GAP: vacancy at close] lease-up deal without vacant_sf_at_close — "
                     "majority-vacant +100 bps IRR premium NOT applied; supply it")
    mv = bool(derived) or bool(deal.majority_vacant)
    # SKILL.md Lease-Up Assumption Block (UNDERWRITING CONVENTIONS): a vacant deal must carry its lease-up (downtime, TI, LC)
    # in all-in and in the Year-1 NOI line. Modeling it as stabilized at close prices it looser.
    if mv and deal.stabilization_year == 1:
        flags.append("LOOSER THAN DOCTRINE: majority-vacant at close but modeled as stabilized at close — "
                     "Lease-Up Block (SKILL.md UNDERWRITING CONVENTIONS) not applied; set in_place_noi, stabilization_year >= 2 "
                     "and lease_up_carry")
    if deal.vacant_sf_at_close is not None and deal.vacant_sf_at_close >= deal.sf and deal.lease_up_carry == 0:
        flags.append("LOOSER THAN DOCTRINE: 100% vacant with no lease_up_carry — Lease-Up Block downtime, "
                     "TI and LC (SKILL.md Lease-Up Assumption Block) missing from all-in")
    _lease_up_hardening(deal, flags)
    return mv


def _lease_up_hardening(deal: Deal, flags: list) -> None:
    """Two plausibility checks on lease-up inputs; flags only (a leasing-broker quote can supersede
    the Lease-Up Block defaults, so neither is a hard error)."""
    vac = deal.vacant_sf_at_close
    if vac is None:
        return
    # (1) Token carry: the Block's TI default alone is $8.00/SF on the vacant space; downtime and LC
    # come on top. 100% vacant with zero carry is already flagged above, so it is not repeated.
    ti_floor = D.LEASE_UP_TI_PSF * vac
    fully_vacant_no_carry = vac >= deal.sf and deal.lease_up_carry == 0
    if vac > 0 and deal.lease_up_carry < ti_floor and not fully_vacant_no_carry:
        head = "LOOSER THAN DOCTRINE" if vac >= deal.sf else "CHECK"
        flags.append(f"{head}: lease_up_carry ${deal.lease_up_carry:,.0f} is below the Lease-Up Block TI "
                     f"default alone (${D.LEASE_UP_TI_PSF:.2f}/SF x {vac:,.0f} vacant SF = ${ti_floor:,.0f}); "
                     "downtime and LC come on top — supply a leasing-broker quote or raise the carry")
    # (2) Year-1 NOI above the occupied share of stabilized NOI (SF pro-rata): vacant space would be
    # earning at close, or stabilized NOI is understated. Stabilized NOI already nets the 5% structural
    # vacancy floor, so vacancy up to 5% is priced in: the share is grossed up by 1/(1 - 5%) and capped
    # at stabilized NOI (Year-1 above stabilized still flags). Year-1 NOI is in_place_noi, or stabilized_noi
    # when the deal is modeled as stabilized at close. Either way it loosens the IRR leg.
    year1 = deal.in_place_noi if deal.in_place_noi is not None else deal.stabilized_noi
    source = "in_place_noi" if deal.in_place_noi is not None else "Year-1 NOI (modeled stabilized at close)"
    vac_share = vac / deal.sf
    if vac_share <= D.STRUCTURAL_VACANCY:
        occupied_share = deal.stabilized_noi
    else:
        occupied_share = (1 - vac_share) / (1 - D.STRUCTURAL_VACANCY) * deal.stabilized_noi
    if year1 > occupied_share:
        flags.append(f"CHECK: {source} ${year1:,.0f} exceeds the occupied share of "
                     f"stabilized NOI (${occupied_share:,.0f}; SF pro-rata, vacancy up to 5% structural already priced in) — vacant space earning at "
                     "close or stabilized NOI understated; Year-1 NOI loosens the IRR leg")


def _rollover_flags(deal: Deal, flags: list) -> None:
    """The Rollover Block rolls every lease at each expiry inside the hold; anything this model is not told
    is flagged rather than assumed away."""
    earliest = 1 + D.LEASE_UP_DOWNTIME_MONTHS + D.LEASE_UP_FREE_MONTHS
    if deal.cash_rent_start_month is not None and deal.cash_rent_start_month < earliest:
        flags.append(f"LOOSER THAN DOCTRINE: cash_rent_start_month {deal.cash_rent_start_month} is earlier than the "
                     f"Lease-Up Block default (month {earliest}: {D.LEASE_UP_DOWNTIME_MONTHS} months downtime + "
                     f"{D.LEASE_UP_FREE_MONTHS} free) — cite the signed lease or a leasing-broker opinion")
    if deal.lease_expiry_month is None:
        if not deal.no_lease_expiry_in_hold:
            flags.append("LOOSER THAN DOCTRINE: no modeled rollover. Whole-building lease: set lease_expiry_month, "
                         "gpr, rollover_cost, lease_term_months and market_rent_ratio/base_rent (Rollover Block). "
                         "Multi-tenant rent roll: this walk is not doctrine-complete, confirm it against the full "
                         "model's suite-level block. Set no_lease_expiry_in_hold only if no lease expires inside "
                         "the 10-yr hold")
        return
    modeled_end = 12 * (D.HOLD_YEARS + 1)           # month 132, the last month of year 11 (sets the exit NOI)
    if deal.lease_expiry_month > modeled_end:
        if not deal.no_lease_expiry_in_hold:
            flags.append(f"CHECK: lease_expiry_month {deal.lease_expiry_month} is past the exit year, so no rollover "
                         "is modeled — this stands in for no_lease_expiry_in_hold: confirm it is the only lease "
                         "(a multi-tenant rent roll needs the full model's suite-level block)")
        return                                      # nothing rolls inside the modeled 11 years
    p_override, _ = _renewal_defaults(deal)
    p_band = next(v for bound, v in D.RENEWAL_PROB_BY_SF if deal.sf < bound)
    p = min(p_override, p_band)                     # a renewal_prob override can never shrink the floor
    # every expiry through year 11 costs something: hold years in cash flow, year 11 off the sale proceeds
    years = [y for y, _ in _rollover_cost_years(deal, D.HOLD_YEARS + 1)]
    ti_floor = (deal.sf * (p * D.RENEWAL_TI_PSF + (1 - p) * D.LEASE_UP_TI_PSF)
                * (1 + D.EXPENSE_GROWTH) ** ((years[0] if years else 1) - 1))   # in first-expiry dollars
    if years and deal.rollover_cost < ti_floor:
        flags.append(f"LOOSER THAN DOCTRINE: rollover_cost ${deal.rollover_cost:,.0f} per expiry is below the TI "
                     f"floor ${ti_floor:,.0f} (renewal-weighted at the stricter of the band and override renewal "
                     f"probability, {p:.0%}: ${D.RENEWAL_TI_PSF:.2f}/SF renewal TI, ${D.LEASE_UP_TI_PSF:.2f}/SF new-lease "
                     f"TI, grown to the first expiry year); LC comes on top")
    if deal.lease_term_months is not None and deal.lease_expiry_month + 13 <= modeled_end and \
            deal.lease_expiry_month + deal.lease_term_months > modeled_end:
        flags.append(f"CHECK: lease_term_months {deal.lease_term_months} puts every second expiry past month 132, "
                     "so no repeat rollover is modeled — cite the lease or a leasing-broker opinion for the term")
    if deal.market_rent_ratio is not None and deal.market_rent_ratio > 1:
        flags.append(f"CHECK: market_rent_ratio {deal.market_rent_ratio:.2f} puts market rent above in-place — the "
                     "reset raises every leg after the first rollover; cite the market-rent comp source")
    # the next lease runs more than 12 months, so a second expiry can only land if e + 13 <= month 132
    if deal.lease_term_months is None and deal.lease_expiry_month + 13 <= modeled_end:
        flags.append("LOOSER THAN DOCTRINE: no lease_term_months — the renewal / new lease after the first "
                     "expiry is never rolled again; set its term if it could expire inside the hold or exit year")
    if deal.market_rent_ratio is None and deal.lease_expiry_month < modeled_end:   # a reset starts the month after
        flags.append("LOOSER THAN DOCTRINE: no market-rent reset at rollover — set market_rent_ratio and "
                     "base_rent (1.0 when in-place rent is at market)")
    if deal.base_rent is not None and deal.gpr <= deal.base_rent:
        flags.append("CHECK: gpr equals base_rent — on a NNN or modified-gross lease gpr must include expense "
                     "recoveries, or every dark month is priced light")


def _override_flag(deal: Deal, ust: float, legs: dict, portfolio_mode: bool, flags: list) -> None:
    """A renewal_prob or rollover_downtime_months override is LOOSER exactly when it raises any leg against the
    Rollover Block (a)/(b) defaults: the direction depends on whether market rent is above in-place, so it is
    measured, not assumed. Every leg counts, binding or not (the ask is floor-tested against each)."""
    if deal.lease_expiry_month is None or (deal.renewal_prob is None and deal.rollover_downtime_months is None):
        return
    try:
        ref = solve(replace(deal, renewal_prob=None, rollover_downtime_months=None), ust, portfolio_mode).legs
    except ValueError as e:
        flags.append(f"LOOSER THAN DOCTRINE: renewal_prob / rollover_downtime_months overrides are what make these "
                     f"inputs valid (at the Rollover Block (a)/(b) defaults: {e}) — cite the tenant or leasing evidence")
        return
    up = [f"{k} +${legs[k] - ref[k]:,.0f}" for k in legs if legs[k] > ref[k] + 0.5]
    if up:
        flags.append(f"LOOSER THAN DOCTRINE: renewal_prob / rollover_downtime_months overrides raise legs above "
                     f"the Rollover Block (a)/(b) defaults ({', '.join(up)}) — cite the tenant or leasing evidence")


def solve(deal: Deal, ust: float, portfolio_mode: bool = False) -> Result:
    """Walk price for one building. `ust` = 10-yr Treasury, FRED DGS10 trailing 30-day average."""
    validate(deal)
    if not 0 < ust < 0.20:
        raise ValueError("ust must be a decimal, e.g. 0.0452")
    flags: list = []
    market = normalize_market(deal.market)
    cap = _exit_cap(deal, market, flags)
    b = basis_context(deal, market, flags)
    point, mult, adders_psf, low_psf, vintage, v_floor, replacement, replacement_point, land = (
        b["point"], b["mult"], b["adders_psf"], b["low_psf"], b["vintage"], b["v_floor"], b["replacement"],
        b["replacement_point"], b["land"])
    return _solve_rest(deal, ust, portfolio_mode, flags, market, cap, point, mult, adders_psf, low_psf, vintage,
                       v_floor, replacement, replacement_point, land)


def basis_context(deal, market: Optional[str], flags: list) -> dict:
    """Basis-leg inputs shared by the whole-building solver and component mode (components.py): RCT point,
    construction multiplier, adders, effective vintage, vintage floor, improvements replacement (LOW and POINT)
    and the admitted market land value. `deal` needs sf, market, year_built, renovation_*, effective_vintage,
    construction_type, adders and the land fields."""
    # Private RCT table (rct_table.py): raises RctTableUnavailable, so no walk is produced without it.
    rct_point = rct_table.points(rct_table.current())
    point = rct_point.get(market or "")
    point_r = point  # R% denominator: largest POINT when the market is unknown (smallest vintage shift)
    if point is None:
        flags.append(f"RCT: no row for market '{deal.market}' — cheapest-market fallback (strictest floor)")
        point, point_r = min(rct_point.values()), max(rct_point.values())
    if market in D.DENOMINATOR_SENSITIVE:
        flags.append("DENOMINATOR-SENSITIVE market — local insurance comp or GC quote REQUIRED pre-LOI")
    mult, mult_r = _construction_mult(deal, flags)
    adders_psf = sum(D.ADDERS[a] for a in deal.adders)
    low_psf = D.RCT_LOW_FACTOR * (point * mult + adders_psf)
    vintage = _effective_vintage(deal, point_r * mult_r + adders_psf, flags)
    if vintage is None:
        flags.append("[DATA-GAP: vintage] strictest 65% basis floor applied")
    v_floor = vintage_floor(vintage)
    # v4.53: the replacement denominator is the improvements only; land is credited at market against
    # all-in, capped at 60% of all-in (RE-4.53-1).
    replacement = low_psf * deal.sf
    replacement_point = (point * mult + adders_psf) * deal.sf
    land = _market_land(deal, flags)
    return {"point": point, "mult": mult, "adders_psf": adders_psf, "low_psf": low_psf, "vintage": vintage,
            "v_floor": v_floor, "replacement": replacement, "replacement_point": replacement_point, "land": land}


def reserve_default(deal) -> float:
    return D.default_reserves_psf(deal.year_built, D.roof_share_out(deal.roof_replacement_cost, deal.roof_replaced_year),
                                  deal.effective_vintage)


def validate_roof(deal) -> None:
    """v4.88 roof inputs, shared with component mode."""
    c, y = deal.roof_replacement_cost, deal.roof_replaced_year
    if c is not None and (isinstance(c, bool) or not isinstance(c, (int, float)) or not 0 < c <= deal.capex):
        raise ValueError("roof_replacement_cost must be the roof's cost, above 0 and already inside capex")
    if y is not None:
        if isinstance(y, bool) or not isinstance(y, int) or not 1800 <= y <= date.today().year:
            raise ValueError("roof_replaced_year must be a past year")
        if deal.year_built is not None and y < deal.year_built:
            raise ValueError("roof_replaced_year cannot precede year_built")


def reserve_flags(deal) -> list:
    """v4.88 reserve checks, shared with component mode (both deal classes carry the same fields)."""
    out, ref = [], reserve_default(deal)
    old = D.built_before_1970(deal.year_built, deal.effective_vintage)
    roof_out = D.roof_share_out(deal.roof_replacement_cost, deal.roof_replaced_year)
    if deal.reserves_psf < ref:
        out.append(f"Reserves ${deal.reserves_psf:.2f}/SF below ORA convention ${ref:.2f}/SF — LOOSER THAN DOCTRINE")
    if deal.year_built is None and not old and deal.reserves_psf < D.RESERVES_PSF_PRE_1970:
        out.append(f"[DATA-GAP: year built] reserves USD {deal.reserves_psf:.2f}/SF; a building built before "
                   f"{D.RESERVE_VINTAGE_CUTOFF} takes USD {D.RESERVES_PSF_PRE_1970:.2f}/SF")
    if not old:
        return out
    full = deal.reserves_psf >= D.RESERVES_PSF_PRE_1970
    if roof_out and full:
        out.append(f"CHECK: the roof is new or funded in capex, but the USD {deal.reserves_psf:.2f}/SF reserve still "
                   "carries its share: double count")
    elif roof_out:
        out.append("CHECK: roof share left the pre-1970 reserve: cite the roof bid or report behind the capex figure, "
                   "or the permit, invoice or warranty for the full replacement")
    elif full:
        out.append(f"Reserve USD {deal.reserves_psf:.2f}/SF: built before {D.RESERVE_VINTAGE_CUTOFF} (v4.88)")
    if deal.roof_replaced_year is not None and not roof_out:
        out.append(f"Roof replaced {deal.roof_replaced_year}: over {D.NEW_ROOF_MAX_AGE_YEARS} years ago, so the roof "
                   "share stays in the reserve")
    if full and getattr(deal, "capital_reserve", 0) > 0:
        out.append("CHECK: capital_reserve and the pre-1970 reserve are both deducted: confirm capital_reserve "
                   "excludes roof and envelope")
    return out


def _solve_rest(deal, ust, portfolio_mode, flags, market, cap, point, mult, adders_psf, low_psf, vintage, v_floor,
                replacement, replacement_point, land) -> Result:
    mv = _is_majority_vacant(deal, flags)
    addons = _irr_addons(deal, market, flags)
    r_floor = irr_floor(ust, mv, **addons)
    flags.extend(reserve_flags(deal))
    if deal.lease_up_carry > 0 or deal.stabilization_year > 1:
        flags.append("CHECK: lease-up timing: the metro months-to-lease is not in this solver, and the longer of it and "
                     f"{D.LEASE_UP_DOWNTIME_MONTHS} months governs (v4.88); size the carry and the "
                     "first rent month on the same months")
    if deal.noi_growth > D.MARKET_RENT_GROWTH:
        flags.append(f"NOI growth {deal.noi_growth:.2%} above market Base {D.MARKET_RENT_GROWTH:.2%} — looser than doctrine")

    _rollover_flags(deal, flags)
    stab_noi_net = noi_path(deal)[deal.stabilization_year - 1]
    legs = {
        "basis": _price_from_allin(max_allin_basis(replacement, v_floor, land), deal),
        "yield": _price_from_allin(stab_noi_net / D.YOC_FLOOR, deal),
        "irr": _price_from_allin(_unlevered_pv(deal, r_floor, cap), deal),
    }
    bad = [k for k, v in legs.items() if not math.isfinite(v)]
    if bad:  # a NaN leg would silently drop out of min() and loosen the walk (backstop behind validate)
        raise ValueError(f"non-finite walk leg(s) {bad}: check the deal inputs")
    binding = min(legs, key=legs.get)
    walk = legs[binding]
    _override_flag(deal, ust, legs, portfolio_mode, flags)
    if walk <= 0:
        flags.append("No positive walk price — floors cannot be cleared at any price")

    ask = {}
    if deal.ask_price:
        ask = {
            "ask_price": deal.ask_price,
            "gap_to_ask": deal.ask_price - walk,
            "gap_pct_of_ask": (deal.ask_price - walk) / deal.ask_price,
            "ask_yoc": stab_noi_net / _allin(deal.ask_price, deal),
            "ask_discount_to_replacement": _improvements_discount(_allin(deal.ask_price, deal), land, replacement),
            "ask_land_credit": credited_land(_allin(deal.ask_price, deal), land),
            "floors_flagged_at_ask": [k for k, v in legs.items() if deal.ask_price > v],
        }
        if not portfolio_mode and not D.SINGLE_PRICE_MIN <= deal.ask_price <= D.SINGLE_PRICE_MAX:
            flags.append("GATE: ask outside $500K–$10M single-asset band")
    if deal.sf >= D.MAX_SF_PER_BUILDING:
        flags.append("GATE: building >= 50,000 SF")
    # SKILL.md STAGE 1 DENOMINATOR-SENSITIVE flag: within ±5 discount-pts of the floor at LOW or POINT, or the
    # floor verdict flips between LOW and POINT -> local replacement verification REQUIRED pre-LOI.
    for label, price in (("walk", walk), ("ask", deal.ask_price)):
        if not price or price <= 0:
            continue
        d_low = _improvements_discount(_allin(price, deal), land, replacement)
        d_point = _improvements_discount(_allin(price, deal), land, replacement_point)
        near = min(abs(d_low - v_floor), abs(d_point - v_floor)) <= D.DENOM_SENSITIVE_BAND
        # Kept because doctrine states it. With LOW = 0.90 x POINT the two discounts differ by
        # 0.111 x (1 - d_point), about 3.3 pts near a 60-65% floor, so any flip is already "near".
        flips = (d_low >= v_floor) != (d_point >= v_floor)
        if near or flips:
            flags.append(f"DENOMINATOR-SENSITIVE at {label}: discount {d_low:.1%} (LOW) / {d_point:.1%} (POINT) "
                         f"vs floor {v_floor:.1%} — local insurance comp or GC quote REQUIRED pre-LOI")

    # DSCR at 65% LTV = cap / (0.65 k): a higher cap raises it, so the refi block never uses a cap above
    # the doctrine cap (an override above it would turn a DSCR floor breach into a pass).
    doctrine_cap = D.EXIT_CAPS.get(market or "", D.DEFAULT_EXIT_CAP)
    refi = _refi(deal, max(walk, 0.0), ust, min(cap, doctrine_cap))
    if not refi["dscr_floor_pass"]:
        flags.append("FLOOR-FLAGGED: DSCR at 65% LTV < 1.25x (DSCR binds the refi)")
    return Result(
        name=deal.name, walk_price=walk, binding_leg=binding, legs=legs,
        floors={
            "market": market, "vintage_used": vintage, "basis_floor_pct": v_floor,
            "construction_multiplier": mult, "adders_psf": adders_psf, "rct_point_psf": point,
            "rct_low_psf_adjusted": low_psf,
            "replacement_total": replacement, "market_land_value": land,
            "land_comp_count": deal.land_comp_count,
            "land_credit_at_walk": credited_land(_allin(max(walk, 0.0), deal), land),
            "land_credit_at_basis_leg": credited_land(max_allin_basis(replacement, v_floor, land), land),
            "yoc_floor": D.YOC_FLOOR, "irr_floor": r_floor,
            "irr_floor_base": max(D.IRR_FLOOR_MIN, ust + D.IRR_FLOOR_UST_SPREAD),
            "irr_floor_addons": [[k, v] for k, v in irr_addons(mv, **addons)],
            "majority_vacant": mv, "ust": ust, "exit_cap": cap, "noi_growth": deal.noi_growth,
            "stabilized_noi_net": stab_noi_net, "doctrine": D.DOCTRINE_VERSION,
        },
        refi=refi, ask=ask, flags=flags,
    )


def solve_portfolio(deals: list, ust: float, portfolio_ask: Optional[float] = None) -> dict:
    """Amendment H: 2-5 buildings, <= $15M. Base price = sum of walks. A candidate premium is the
    largest price at which blended YoC >= 8% AND portfolio unlevered IRR >= the highest building floor
    still clear (v4.41). v4.55 (RE-4.55-2): the premium is admissible only if every building, at its
    allocated price (walk + pro-rata premium share), still clears its own floors; otherwise it is
    rejected and the portfolio walk is the sum of walks. Each building's walk already sits on its
    binding leg, so any positive share breaches it: in practice the walk is always the sum of walks."""
    results = [solve(d, ust, portfolio_mode=True) for d in deals]
    base = sum(r.walk_price for r in results)
    hi_floor = max(r.floors["irr_floor"] for r in results)
    fixed = sum(d.capex + d.lease_up_carry for d in deals)
    noi = sum(r.floors["stabilized_noi_net"] for r in results)
    pv = sum(_unlevered_pv(d, hi_floor, r.floors["exit_cap"]) for d, r in zip(deals, results))
    cap_yield = (noi / D.YOC_FLOOR - fixed) / (1 + D.CLOSING_COST)
    cap_irr = (pv - fixed) / (1 + D.CLOSING_COST)
    candidate_walk = max(base, min(cap_yield, cap_irr))
    premium = candidate_walk - base

    flags = [f"{r.name}: {f}" for r in results for f in r.flags]
    # SKILL.md STAGE 1 Portfolios allocation priority: (1) stabilized NOI share when every building has credible positive NOI and none is
    # vacant; otherwise (2) replacement-cost-weighted GBA (SF x construction-adjusted POINT). An unknown
    # type uses (2) at the strictest multiplier, so (3) raw GBA never applies here.
    # "a vacant building in a leased portfolio is always allocated by (2)": majority-vacant, or no
    # in-place income at close, counts as vacant here.
    use_noi = all(r.floors["stabilized_noi_net"] > 0 and not r.floors["majority_vacant"]
                  and not (d.in_place_noi is not None and d.in_place_noi <= 0)
                  for d, r in zip(deals, results))
    if use_noi:
        method = "(1) stabilized NOI share"
        weights = [r.floors["stabilized_noi_net"] for r in results]
    else:
        method = "(2) replacement-cost-weighted GBA"
        weights = [d.sf * (r.floors["rct_point_psf"] * r.floors["construction_multiplier"] + r.floors["adders_psf"])
                   for d, r in zip(deals, results)]
    total_w = sum(weights)
    allocation = []
    for r, w in zip(results, weights):
        share = premium * w / total_w
        price = r.walk_price + share
        breached = [k for k, v in r.legs.items() if price > v + 1e-6]
        allocation.append({"name": r.name, "walk": r.walk_price, "premium_share": share,
                           "allocated_price": price, "floors_breached": breached})
    premium_admissible = not any(al["floors_breached"] for al in allocation)
    walk = candidate_walk if premium_admissible else base
    if premium_admissible:
        if base <= 0 and premium > 0:
            flags.append("Sum of walks <= 0: premium is most of the price; each building tested at its allocated share")
    else:
        # v4.55 (RE-4.55-2): the breaches below are the premium test, not floor results at the walk. At the
        # returned walk (sum of walks) every building sits at its own walk, so none is FLOOR-FLAGGED by this test.
        for al in allocation:
            if al["floors_breached"]:
                flags.append(f"PREMIUM-TEST: {al['name']} would breach {', '.join(al['floors_breached'])} at walk + "
                             f"premium share ${al['allocated_price']:,.0f} (premium rejected)")
        flags.append(f"PREMIUM REJECTED (v4.55, RE-4.55-2): a building breaches its own floor at its allocated "
                     f"price, so the portfolio walk is the sum of walks ${base:,.0f}, not ${candidate_walk:,.0f}")
        if base <= 0:
            flags.append("Sum of walks <= 0: no positive portfolio walk at ORA's floors")
    if not D.PORTFOLIO_MIN_BLDGS <= len(deals) <= D.PORTFOLIO_MAX_BLDGS:
        flags.append("GATE: Amendment H scope is 2–5 buildings")
    if walk > D.PORTFOLIO_PRICE_MAX:
        flags.append("GATE: portfolio walk > $15M")
    out = {
        "buildings": [r.to_dict() for r in results],
        "sum_of_walks": base,
        "portfolio_irr_floor": hi_floor,
        "max_price_blended_yoc": cap_yield,
        "max_price_portfolio_irr": cap_irr,
        "max_premium_over_sum": premium,
        "premium_admissible": premium_admissible,
        "rejected_premium": 0.0 if premium_admissible else premium,
        "portfolio_walk_price": walk,
        "allocation_method": method,
        "allocation": allocation,
        "flags": flags,
    }
    if portfolio_ask is not None:
        out["portfolio_ask"] = portfolio_ask
        out["gap_to_ask"] = portfolio_ask - walk
        if portfolio_ask > D.PORTFOLIO_PRICE_MAX:
            flags.append("GATE: portfolio ask > $15M")
    return out
