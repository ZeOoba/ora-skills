"""ORA acquisition doctrine constants — READ-ONLY mirror of acquisition-underwriting SKILL.md.

Source of record: ora-skills/acquisition-underwriting/SKILL.md (v4.55, 2026-11-16: Milwaukee exit cap row and
the Amendment H per-building premium test; v4.54, 2026-11-14: the vetted rollover model replaces the v4.52 pro-rata one; v4.53 land at market in the basis test and risk-tiered IRR add-ons; Rollover
Block, renewal-economics, management and credit-loss values mirrored; governor constants unchanged since v4.45) and
the private RCT v03 table (ratified 2026-07-14), loaded by rct_table.py from rct-table.local.json.
If these values and SKILL.md disagree, SKILL.md wins and this file is the bug.
Governor constants (DSCR 1.25 / LTV 65 per-property / LTV 40 aggregate) change only by
Gabriel's in-turn ratification (Hard Invariant 4) — never edit them to make a deal work.
"""
from datetime import date

DOCTRINE_VERSION = "acquisition-underwriting v4.55 / RCT v03 (replacement-cost.v3.1)"

# --- Governors (Hard Invariant 4) ---
DSCR_FLOOR = 1.25                 # the 1.25x floor DSCR is tested at a 65%-LTV loan on stabilized NOI (v4.44/v4.45)
PER_PROPERTY_LTV_CEILING = 0.65   # refi sized to LESSER of 65% LTV and 1.25x DSCR
AGGREGATE_LTV_CEILING = 0.40      # portfolio-level; checked at STAGE 2.3, all-cash basis (not here)

# --- STAGE 1 floors (SKILL.md STAGE 1 — FLOORS) ---
YOC_FLOOR = 0.08
IRR_FLOOR_MIN = 0.10              # 10-yr unlevered IRR >= max(10%, UST + 550 bps)
IRR_FLOOR_UST_SPREAD = 0.055
MAJORITY_VACANT_PREMIUM = 0.01    # +100 bps when >50% of SF vacant at close (v4.40)
# Risk-tiered IRR add-ons (v4.53, RE-4.53-2). They stack on MAX(10%, UST + 550 bps).
SINGLE_TENANT_PREMIUM = 0.01      # single tenant, or any tenant > 50% of in-place rent
SINGLE_TENANT_TIER_MID = 0.005    # v4.82 single/two-tenant path: credit 2 with term 4-7 yrs, or >= 7 yrs without guaranty
SINGLE_TENANT_TIER_LOW = 0.0      # v4.82 path: credit 3 (term >= 4 yrs), or credit 2 + term >= 7 yrs + guaranty
TERTIARY_MARKET_PREMIUM = 0.005   # entry clusters in TERTIARY_MARKETS, and any satellite
ENVIRONMENTAL_PREMIUM = 0.005     # IOS / automotive / legacy mfg / dry cleaner / UST use until a clean Phase II
NEW_COMPETENCY_PREMIUM = 0.01     # new operating competency (MHC only; multifamily carries no add-on since v4.60, RE-4.60-5) until management scale
TERTIARY_MARKETS = frozenset({"Grand Rapids MI", "Richmond VA", "Des Moines IA"})
# Land at market in the basis test (v4.53, RE-4.53-1):
#   all-in - credited land <= (1 - vintage floor) x (construction-adjusted RCT LOW x SF)
#   credited land = MIN(market land value, 60% x all-in); market land from >= 3 executed land comps.
LAND_CREDIT_CAP = 0.60
LAND_COMP_MIN = 3
BASIS_FLOOR_OLD = 0.65            # discount-to-replacement floor at/below 1995
BASIS_FLOOR_NEW = 0.60            # at/above 2005; linear -0.5%/yr between
BASIS_RAMP_START, BASIS_RAMP_END = 1995, 2005
RCT_LOW_FACTOR = 0.90             # LOW = 0.90 x (POINT x construction multiplier + adders)
RENO_NO_SHIFT, RENO_FULL_RESET = 0.05, 0.25   # renovation effective-vintage rule (R%)
DENOM_SENSITIVE_BAND = 0.05       # within ±5 discount-pts of the floor (SKILL.md STAGE 1 DENOMINATOR-SENSITIVE flag)

# --- Gates (flags) ---
SINGLE_PRICE_MIN, SINGLE_PRICE_MAX = 500_000, 10_000_000
PORTFOLIO_PRICE_MAX = 15_000_000
PORTFOLIO_MIN_BLDGS, PORTFOLIO_MAX_BLDGS = 2, 5
MAX_SF_PER_BUILDING = 50_000

# --- Underwriting conventions (SKILL.md UNDERWRITING CONVENTIONS) ---
CLOSING_COST = 0.02               # of price
RESERVES_PSF = 0.15               # $/SF/yr non-recoverable, grows with expenses
RESERVES_PSF_PRE_1970 = 0.50      # v4.88 STAGE 2.10 item 3: built before 1970 (0.15 base + 0.35 roof and envelope)
RESERVE_VINTAGE_CUTOFF = 1970     # original year built, never the renovation-shifted effective vintage
NEW_ROOF_MAX_AGE_YEARS = 10       # a documented full roof replacement this recent drops the roof share (Gabriel, 2026-12-21)


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def built_before_1970(year_built, effective_vintage=None):
    """ORIGINAL year built. With the year missing, an effective vintage before 1970 proves it, because the effective
    vintage can never precede the year built."""
    y = year_built if year_built is not None else effective_vintage
    return _is_num(y) and y < RESERVE_VINTAGE_CUTOFF


def roof_share_out(roof_replacement_cost=None, roof_replaced_year=None, as_of_year=None):
    """True when the roof share leaves the pre-1970 reserve: its replacement cost is in Year 1-2 capex, or the full
    roof was replaced within NEW_ROOF_MAX_AGE_YEARS (documented by a permit, invoice or warranty)."""
    if _is_num(roof_replacement_cost) and roof_replacement_cost > 0:
        return True
    as_of = as_of_year if as_of_year is not None else date.today().year
    return _is_num(roof_replaced_year) and 0 <= as_of - roof_replaced_year <= NEW_ROOF_MAX_AGE_YEARS


def default_reserves_psf(year_built, roof_out=False, effective_vintage=None):
    """Reserve default (v4.88). Unknown year = the base; the solvers flag the gap."""
    if built_before_1970(year_built, effective_vintage) and roof_out is not True:
        return RESERVES_PSF_PRE_1970
    return RESERVES_PSF


EXPENSE_GROWTH = 0.03
MARKET_RENT_GROWTH = 0.025        # Base case (SKILL.md Suite-Level Rollover & Credit Block (e)); 3% is the in-model contractual MINIMUM, not growth
HOLD_YEARS = 10
STRUCTURAL_VACANCY = 0.05         # vacancy line floor already netted into stabilized NOI (MAX(5%, downtime))
LEASE_UP_FREE_MONTHS = 2          # Lease-Up Block free rent, added to non-renewal downtime in the rollover (v4.52)
# Rollover Block (a)/(b) (v4.33) [EST]: (SF upper bound, value)
RENEWAL_PROB_BY_SF = ((5_000, 0.65), (10_000, 0.70), (25_000, 0.72), (float("inf"), 0.75))
ROLLOVER_DOWNTIME_BY_SF = ((10_000, 5), (25_000, 9), (float("inf"), 12))
RENEWAL_CAPTURE = 0.50            # Renewal economics (v4.33): a renewal captures 50% of the gap to market; a new lease 100%
RENEWAL_TI_PSF = 1.50             # Renewal economics (v4.33): renewal TI [EST]; new-lease TI is LEASE_UP_TI_PSF
LEASE_UP_DOWNTIME_MONTHS = 9      # Lease-Up Assumption Block standing downtime [EST] (free rent on top)
MGMT_FEE_EGI = 0.04               # management fee, % of EGI (NOI input basis)
CREDIT_LOSS_EGI = 0.0125          # Rollover Block (d) base credit loss, % of EGI (2.0% weak-credit case is per-deal)
LEASE_UP_TI_PSF = 8.00            # Lease-Up Assumption Block standing TI default, [EST] until a broker quote
REFI_SPREAD = 0.02                # refi rate = lender quote when one exists, else 10-yr UST + 200 bps (v4.37; quote rule v4.79, D26)
REFI_AMORT_YEARS = 25
REFI_FINANCING_COST = 0.01

# --- Construction-Type Multiplier (SKILL.md Construction-Type Multiplier Schedule), point values only ---
CONSTRUCTION_MULT = {
    "tilt-up": 1.00, "precast": 1.00, "cmu": 0.97, "brick": 1.10, "hybrid": 0.93,
}
PEMB_TILT = ((20_000, 0.88), (40_000, 0.90), (float("inf"), 0.92))  # SF upper bound, mult
UNKNOWN_MULT_CAP = 0.90           # unknown type: PEMB value for the SF, capped at 0.90

# Adder schedule (SKILL.md RCT v03 adder schedule), $/SF added to POINT after the multiplier. Site-work pair never stacks.
ADDERS = {"office_buildout": 15.0, "climate_control": 12.0, "cranes": 18.0, "esfr": 4.0,
          "site_work": 8.0, "paving_lighting": 8.0}
NON_STACKING_ADDERS = {"site_work", "paving_lighting"}

EXIT_CAPS = {
    "Columbus OH": 0.075, "Cincinnati OH": 0.075, "Indianapolis IN": 0.075,
    "Kansas City MO": 0.0775, "Madison WI": 0.0725, "Mid-Atlantic": 0.0725,
    "Grand Rapids MI": 0.08, "Richmond VA": 0.0775, "Des Moines IA": 0.0775,
    "Louisville KY": 0.0775, "Chicago-Cook IL": 0.08,
    "Milwaukee WI": 0.0875,  # v4.55 (RE-4.55-1): non-canonical market row; the cluster freeze still flags Gate 3
}
DEFAULT_EXIT_CAP = 0.0775  # flag when used
# Exit-cap rows for markets outside the canonical clusters: the row sets the exit cap only, so the
# solver's off-cluster flag still fires for them (v4.55: Milwaukee under the cluster freeze).
NON_CANONICAL_EXIT_ROWS = frozenset({"Milwaukee WI"})

# RCT v03 POINT $/SF is NOT in source: this repo is public and the table is governor-level data. It is
# loaded at solve time from the private rct-table.local.json (rct_table.py, tools/RCT_TABLE.md), which
# fails closed. RCT_MARKETS is the ratified market list (names only).
from .rct_table import RCT_MARKETS, RCT_VERSION  # noqa: E402,F401
# Always DENOMINATOR-SENSITIVE (SKILL.md RCT v03 standing-flag markets): proxies + Chicago; Indianapolis keeps its standing flag.
DENOMINATOR_SENSITIVE = {"Madison WI", "Grand Rapids MI", "Richmond VA", "Des Moines IA",
                         "Chicago-Cook IL", "Indianapolis IN"}
# Unknown market: cheapest POINT in the loaded table (strictest floor); R% uses the largest. See solver.

MARKET_ALIASES = {
    "columbus": "Columbus OH", "cincinnati": "Cincinnati OH", "indianapolis": "Indianapolis IN",
    "kansas city": "Kansas City MO", "kc": "Kansas City MO", "madison": "Madison WI",
    "maryland": "Mid-Atlantic", "maryland/dc": "Mid-Atlantic", "baltimore": "Mid-Atlantic",
    "mid-atlantic": "Mid-Atlantic", "grand rapids": "Grand Rapids MI", "richmond": "Richmond VA",
    "des moines": "Des Moines IA", "louisville": "Louisville KY", "chicago": "Chicago-Cook IL",
    "cook county": "Chicago-Cook IL", "chicago–greater cook county il": "Chicago-Cook IL",
    "chicago-greater cook county il": "Chicago-Cook IL",
    "milwaukee": "Milwaukee WI", "waukesha": "Milwaukee WI",
}
