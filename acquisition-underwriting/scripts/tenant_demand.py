#!/usr/bin/env python3
"""Rule 17 (v4.65): Tenant Demand & Marketing History module for vacant-building deals.

Runs in the same step as the lease comps on every UNDERWRITE/FULL where the building is vacant
at intake or being sold by its owner-occupant (the HBU-mode trigger). Produces:
  1. a marketing timeline with months on the lease market, sale-ask and lease-rent history and
     dual-broker detection. The marketing history resets ONLY at a lease_signed or a sale_closed (a
     reset sorts after same-day listings). A lease listing open across a sale_closed (or ending after
     it) carries into the new history, clipped to start at the sale date; a lease_signed ends every
     listing it closed. Months on the market and months through close are the
     TOTAL time the space was actually listed since the last reset: the union of the lease listing
     windows, an open listing running to as_of (to assumed_close for the through-close figure) and an
     ended listing counting only start to `end`. Gaps between listings do not count and do not reset.
     When every listing since the reset has ended before as_of the space is off the lease market.
     The 3-month inquiry flag, the rent series and dual-offering detection use the same post-reset
     listings. Dual offering = two different parties (names and terms compared ignoring case and
     spacing) with overlapping listing windows OR different terms;
  2. the Lease-Up Block evidence override (v4.40): Base downtime = MAX(9, months marketed through close / 2),
     rounded half-up to 0.1 month (=ROUND(MAX(9,B5/2),1) in the workbook, the same figure as md/json).
     With no listing after the last lease_signed, that lease is the current state: the override does
     not govern (the history is the listings that lease closed, open ones counted to the signing
     date; none at all = "no lease listing"). Every lease_signed is reported (lease_signed_dates) and
     an earlier one is flagged;
  3. a building-fit score for each catalog tenant profile (tenant_profiles.json) -> likelihood band;
  4. the research queries to run for the top profiles, and slots for the evidence found;
  5. the required sensitivities (credit loss per Rollover Block (d), lease-up override) for the engine;
  6. a standalone Tenant_Demand workbook (--xlsx) and a memo block (--md).

Usage: python3 tenant_demand.py deal_demand.json [--xlsx <out.xlsx>] [--md out.md] [--json out.json]

--xlsx writes a NEW standalone workbook holding only the Tenant_Demand tab. It never opens the live
model: openpyxl drops cached formula values on save, which breaks uw_tieout / memo_tieout. It
refuses an existing file that holds any other sheet. Move the tab into the model in Excel
(right-click the tab > Move or Copy).

Every marketing event needs `date`, `type` and a non-empty `party`; `end`, `price`, `rent`, `terms` and
`source` are optional. Event types: sale, lease, sale_or_lease, lease_signed, sale_closed (anything else
is an input error). On the same date a lease_signed sorts after the listings and a sale_closed after the
lease_signed.
Dates are strict ISO (YYYY-MM-DD); first listing <= as_of <= assumed_close, no marketing event
after as_of, and a listing's start <= end <= as_of. Sale-ask change uses only asks dated strictly
after the last sale_closed (the current owner). Evidence counts only with a non-empty item and
source. Building sf, clear_ft, docks, drive_ins, office_sf, land_ac, yard_ac and year_built, and every
event price and rent, must be finite numbers (no bool, string, NaN or inf); sf > 0, the counts and sizes
>= 0, office_sf <= sf and yard_ac <= land_ac when both are given (land_ac includes any separately conveyed yard parcel). An --md/--json path with a spreadsheet
extension, or any output path equal to an input file, is refused before anything is written. Workbook
text that starts like a formula (= + - @) is stored as a literal string; md table cells are escaped. Files are read and written as UTF-8 and stdout/stderr are UTF-8. Any input or output error
exits 2 and leaves no partial output: every output is written to a temporary file (--xlsx first),
existing destinations are moved to backups, and on any failure the backups are restored and the new
files removed. Building sf, clear_ft, docks, drive_ins, office_sf and zoning are required; an absent
residential_adjacent, open_zoning_case, year_built or yard_ac is a [DATA-GAP] scored conservatively.
"""
import json, sys, argparse, datetime as dt, os, re, math
from decimal import Decimal, ROUND_HALF_UP

HERE = os.path.dirname(os.path.abspath(__file__))
BANDS = [(75, "HIGH"), (60, "MEDIUM-HIGH"), (45, "MEDIUM"), (30, "MEDIUM-LOW"), (15, "LOW"), (-999, "VERY LOW")]
CREDIT_LOSS_THIN = 0.020   # Rollover & Credit Block (d): >50% rent from tenants <3 yrs or without guarantor
LEASE_LISTING = ("lease", "sale_or_lease")
SALE_ASK = ("sale", "sale_or_lease")
EVENT_TYPES = ("sale", "lease", "sale_or_lease", "lease_signed", "sale_closed")
RESETS = ("lease_signed", "sale_closed")
REQUIRED_BUILDING = ("sf", "clear_ft", "docks", "drive_ins", "office_sf", "zoning")
SHEET = "Tenant_Demand"
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ZONE = re.compile(r"^([A-Z]+)(?:[\s\-_/]*(\d+))?$")   # letters, then digits or nothing


def d(s, label="date"):
    """Strict ISO date (YYYY-MM-DD); anything else is an input error."""
    if not isinstance(s, str) or not _ISO.match(s.strip()):
        raise ValueError(f"{label}: {s!r} is not an ISO date (YYYY-MM-DD)")
    try:
        return dt.date.fromisoformat(s.strip())
    except ValueError:
        raise ValueError(f"{label}: {s!r} is not a valid calendar date")


def months(a, b): return round((b - a).days / 30.4375, 1)
def norm_party(p): return " ".join(str(p).split()).casefold()


def band(score):
    for lo, name in BANDS:
        if score >= lo: return name


def _zparts(z):
    m = _ZONE.match(str(z).strip().upper())
    return (m.group(1), m.group(2) or "") if m else None


def zone_matches(bzone, czone):
    """Delimiter-aware district match. A catalog entry without digits (M) covers that district
    family in any spelling (M, M1, M-1, M 1); a catalog entry with digits (M1) needs the same digits.
    Letters must match exactly and be followed by digits or nothing, so MH, MU, MU-2, IN, M-U, M-H and
    I-N never match M or I. A code that does not parse (e.g. M-1A, M-1 (PUD)) never matches."""
    b, c = _zparts(bzone), _zparts(czone)
    if not b or not c or b[0] != c[0]: return False
    return b[1] == c[1] if c[1] else True


def valid_evidence(x):
    """Evidence counts only with a non-empty item AND a non-empty source."""
    return all(isinstance(x.get(k), str) and x[k].strip() for k in ("item", "source"))


def dual_offering(windows, terms):
    """Dual lease offering: two DIFFERENT parties (keys are normalized names) with any listing windows that
    overlap, or whose terms differ (terms compared ignoring case and spacing). windows[party] is a list of
    (start, end) pairs. Returns the set of reasons that fired ({"overlapping listings", "different terms"})."""
    why, ks = set(), list(windows)
    for i, x in enumerate(ks):
        for y in ks[i + 1:]:
            if any(a0 <= b1 and b0 <= a1 for a0, a1 in windows[x] for b0, b1 in windows[y]): why.add("overlapping listings")
            if terms[x] != terms[y]: why.add("different terms")
    return why


NUMERIC_BUILDING = ("sf", "clear_ft", "docks", "drive_ins", "office_sf", "land_ac", "yard_ac", "year_built")


def finite_number(v, label):
    """A real, finite int or float (not a bool, not a string, not NaN/inf); anything else is an input error."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"{label}: {v!r} is not a finite number")
    return v


def half_up(x, places=1):
    """Round half-up on the 2-decimal value, so a binary float such as 14.45 rounds to 14.5 like Excel's ROUND."""
    q = Decimal(1).scaleb(-places)
    return float(Decimal(str(round(x, 2))).quantize(q, rounding=ROUND_HALF_UP))


def validate_building(b):
    miss = [k for k in REQUIRED_BUILDING if b.get(k) is None]
    if miss: raise ValueError("building is missing required field(s): " + ", ".join(miss))
    for k in NUMERIC_BUILDING:
        if b.get(k) is not None: finite_number(b[k], f"building {k}")
    if not b["sf"] > 0: raise ValueError(f"building sf must be > 0, got {b['sf']!r}")
    for k in ("clear_ft", "docks", "drive_ins", "office_sf", "land_ac", "yard_ac"):
        if b.get(k) is not None and b[k] < 0: raise ValueError(f"building {k} must be >= 0, got {b[k]!r}")
    if b["office_sf"] > b["sf"]: raise ValueError(f"building office_sf {b['office_sf']!r} exceeds sf {b['sf']!r}")
    if b.get("yard_ac") is not None and b.get("land_ac") is not None and b["yard_ac"] > b["land_ac"]:
        raise ValueError(f"building yard_ac {b['yard_ac']!r} exceeds land_ac {b['land_ac']!r}")


def fit(b, p):
    """0-100 building-fit score with reasons. Components: size 20, clear 20, doors 15, yard 0-30, office 10, zoning 10;
    minus adjacency. An absent residential_adjacent, open_zoning_case, year_built or yard_ac is a [DATA-GAP] scored
    conservatively (penalty applied, or no yard)."""
    s, why, con = 0.0, [], []
    lo, hi = p["sf"]
    if lo <= b["sf"] <= hi: s += 20; why.append(f"size {b['sf']:,} SF in range")
    else:
        gap = (lo - b["sf"]) / lo if b["sf"] < lo else (b["sf"] - hi) / hi
        s += max(0, 20 * (1 - 2 * gap)); con.append(f"size outside {lo:,}-{hi:,} SF")
    if b["clear_ft"] >= p["min_clear"]: s += 20; why.append(f"{b['clear_ft']}' clear meets {p['min_clear']}'")
    else:
        s += max(0, 20 - 4 * (p["min_clear"] - b["clear_ft"])); con.append(f"{b['clear_ft']}' clear vs {p['min_clear']}' needed")
    doors = b["docks"] + b["drive_ins"]
    spd = b["sf"] / max(doors, 1)
    a, z = p["sf_per_door"]
    if a <= spd <= z: s += 15; why.append(f"1 door per {spd:,.0f} SF fits")
    else: s += 5; con.append(f"1 door per {spd:,.0f} SF vs {a:,}-{z:,} needed")
    need = p["yard_ac_per_10k"] * b["sf"] / 10000
    yard = b.get("yard_ac")
    if yard is None:
        yard = 0.0; con.append("[DATA-GAP] yard_ac not stated; scored as no yard")
    if need > 0:
        r = min(yard / need, 1.0); s += p["yard_weight"] * r
        (why if r >= 0.8 else con).append(f"yard {yard:.1f} AC vs {need:.1f} AC typical need")
    op = b["office_sf"] / b["sf"]
    if p["office_pct"][0] <= op <= p["office_pct"][1]: s += 10; why.append(f"office {op:.0%} fits")
    else: s += 4; con.append(f"office {op:.0%} vs {p['office_pct'][0]:.0%}-{p['office_pct'][1]:.0%}")
    if any(zone_matches(b["zoning"], zz) for zz in p["zones"]): s += 10; why.append(f"zoning {b['zoning']} typical")
    else: con.append(f"zoning {b['zoning']} not typical")
    ra = b.get("residential_adjacent")
    if ra is None: s -= p["res_penalty"]; con.append("[DATA-GAP] residential_adjacent not stated; adjacency penalty applied")
    elif ra: s -= p["res_penalty"]; con.append("residential adjacency / truck route")
    oz = b.get("open_zoning_case")
    if oz is None: s -= 5; con.append("[DATA-GAP] open_zoning_case not stated; penalty applied")
    elif oz: s -= 5; con.append("open zoning case")
    if p.get("min_year"):
        yb = b.get("year_built")
        if yb is None:
            s -= 10; con.append(f"[DATA-GAP] year_built not stated; this user prefers post-{p['min_year']} product, penalty applied")
        elif yb < p["min_year"]:
            s -= 10; con.append(f"built {yb}; this user prefers post-{p['min_year']} product")
    max_raw = 75 + p["yard_weight"]
    score = round(100 * s / max_raw)
    if b["clear_ft"] <= p["min_clear"] - 8:   # hard gate: building physically wrong for the user
        score = min(score, 14); con.append("HARD GATE: clear height shortfall of 8 ft or more")
    return max(score, 0), why, con


def run(D, cat):
    b = D["building"]; validate_building(b)
    asof, close = d(D.get("as_of"), "as_of"), d(D.get("assumed_close"), "assumed_close")
    if asof > close: raise ValueError(f"as_of {asof} is after assumed_close {close}")
    ev = []
    for i, e in enumerate(D["marketing"]):
        if e.get("type") not in EVENT_TYPES:
            raise ValueError(f"marketing event {i}: type {e.get('type')!r} is not one of {', '.join(EVENT_TYPES)}")
        if e.get("party") is None or not str(e["party"]).strip():
            raise ValueError(f"marketing event {i}: 'party' is required (use e.g. 'unknown buyer' when not known)")
        when = d(e.get("date"), f"marketing event {i} date")
        for k in ("price", "rent"):
            if e.get(k) is not None: finite_number(e[k], f"marketing event {i} {k}")
        end = None
        if e.get("end") is not None:
            end = d(e["end"], f"marketing event {i} end")
            if not when <= end <= asof:
                raise ValueError(f"marketing event {i}: need start {when} <= end {end} <= as_of {asof}")
        ev.append((when, i, e, end))
    # a reset sorts after that day's listings and asks, and a same-day sale_closed after a same-day lease_signed
    # (the sale supersedes the lease, so the override governs), whatever the JSON order
    ev.sort(key=lambda t: (t[0], {"lease_signed": 1, "sale_closed": 2}.get(t[2]["type"], 0), t[1]))
    for when, _, e, _ in ev:
        if when > asof: raise ValueError(f"marketing event dated {when} is after as_of {asof}")
    # Marketing history resets only at a lease_signed or a sale_closed. Segment k holds the lease listings
    # between reset k-1 and reset k; the last segment is the one after the last reset.
    segs, resets = [[]], []
    for when, _, e, end in ev:
        if e["type"] in LEASE_LISTING: segs[-1].append((when, e, end))
        elif e["type"] in RESETS:
            resets.append((when, e["type"]))
            # a sale does not end a lease listing: one still open (or ending after the sale) carries into the
            # new segment, clipped to start at the sale date. A lease_signed ends every listing it closed.
            carry = [(when, x, e_) for _, x, e_ in segs[-1] if e_ is None or e_ > when] if e["type"] == "sale_closed" else []
            segs.append(carry)
    signed_dates = [w for w, t in resets if t == "lease_signed"]
    signed_at, history = None, segs[-1]
    if not segs[-1] and resets and resets[-1][1] == "lease_signed":
        # no listing since the last lease_signed: that lease is the current state; its history is the segment it closed
        signed_at, history = resets[-1][0], segs[-2]
    signed = signed_at is not None
    no_listing_signed = signed and not history
    historic = [w for w in signed_dates if w != signed_at]
    cap = signed_at or None
    first_lease = min((w for w, _, _ in history), default=None)
    def listed(stop):   # union of the listing windows; an open listing runs to `stop`, an ended one to its end
        iv = sorted((w, min(e_ or stop, cap or stop)) for w, _, e_ in history)
        total, cur_s, cur_e = 0, None, None
        for a_, b_ in iv:
            if b_ < a_: continue
            if cur_e is None or a_ > cur_e:
                if cur_e is not None: total += (cur_e - cur_s).days
                cur_s, cur_e = a_, b_
            else: cur_e = max(cur_e, b_)
        if cur_e is not None: total += (cur_e - cur_s).days
        return round(total / 30.4375, 1)
    ends = [e_ for _, _, e_ in history]
    off_since = max(ends) if history and not signed and all(x is not None for x in ends) and max(ends) < asof else None
    mkt = dict(first_lease_listing=str(first_lease) if first_lease else None,
               months_on_lease_market=listed(asof) if history else 0.0,
               months_marketed_through_close=listed(close) if history else 0.0,
               off_lease_market_since=str(off_since) if off_since else None,
               marketing_reset=(f"{resets[-1][1]} {resets[-1][0]}" if resets else None),
               lease_signed=signed, lease_signed_dates=[str(x) for x in signed_dates])
    mkt["leaseup_override_months"] = half_up(max(9.0, mkt["months_marketed_through_close"] / 2), 1)
    mkt["leaseup_override_governs"] = not signed
    names, windows, terms, lease_terms = {}, {}, {}, {}
    for when, e, end in history:
        k = norm_party(e["party"]); names.setdefault(k, " ".join(str(e["party"]).split()))
        stop = end or asof
        windows.setdefault(k, []).append((when, stop))
        terms.setdefault(k, set()).add(norm_party(e.get("terms", "")))
        lease_terms[names[k]] = e.get("terms", "")
    dual = dual_offering(windows, terms)
    mkt["dual_lease_offering"] = bool(dual)
    mkt["dual_lease_basis"] = sorted(dual)
    # sale asks of the current owner only: strictly after the last recorded sale
    closed = [when for when, _, e, _ in ev if e["type"] == "sale_closed"]
    owner_since = max(closed) if closed else None
    asks = [(str(when), e["price"]) for when, _, e, _ in ev
            if e["type"] in SALE_ASK and e.get("price") and (owner_since is None or when > owner_since)]
    mkt["ask_history"] = asks
    mkt["ask_change"] = (asks[-1][1] / asks[0][1] - 1) if len(asks) > 1 else 0.0
    rents = [(str(when), e["rent"]) for when, e, _ in history if e.get("rent")]   # since the last reset only
    mkt["lease_rent_history"] = rents
    mkt["lease_rent_change"] = (rents[-1][1] / rents[0][1] - 1) if len(rents) > 1 else 0.0
    flags = []
    if dual:
        why = " and ".join(x for x in ("overlapping listings", "different terms") if x in dual)
        flags.append(f"Two parties offer the space for lease ({why}: " + "; ".join(f"{k}: {v}" for k, v in lease_terms.items()) + "). Confirm which listing is live (Rule 3 analog) and get the leasing broker's inquiry log.")
    if off_since:
        flags.append(f"Off the lease market since {off_since} (every current listing ended): marketed months stop there; confirm why the listing was pulled.")
    if not mkt["lease_signed"] and mkt["months_on_lease_market"] >= 3:
        flags.append(f"{mkt['months_on_lease_market']} months on the lease market with no lease: request the inquiry/tour log (sizes, uses, rents discussed, reasons prospects passed) before LOI.")
    if no_listing_signed:
        flags.append("A lease_signed is on record with no lease listing: confirm the lease and underwrite it; the v4.40 lease-up override does not govern Base.")
    elif mkt["lease_signed"]:
        flags.append("A lease was signed on or after the current lease listing: the v4.40 lease-up override does not govern Base; underwrite the signed lease.")
    for x in historic:
        if not history and resets and resets[-1][1] == "sale_closed":
            flags.append(f"Lease signed {x} superseded by recorded sale {resets[-1][0]}; no lease listing since the sale: "
                         "confirm the lease is no longer in force (the v4.40 override still governs, conservatively).")
        else:
            flags.append(f"Earlier lease signed {x}, before the current lease marketing: confirm it is no longer in force.")
    mkt["override_not_governing_reason"] = (None if not signed else
                                            "no lease listing; lease_signed on record" if no_listing_signed else
                                            "lease signed after listing")
    prof = []
    for p in cat["profiles"]:
        sc, why, con = fit(b, p)
        ev_items = [x for x in D.get("evidence", []) if x.get("profile") == p["id"] and valid_evidence(x)]
        prof.append(dict(id=p["id"], name=p["name"], score=sc, likelihood=band(sc), fits=why, constraints=con,
                         credit=p["credit"], credit_case=p["credit_case"], rent_driver=p["rent_driver"], evidence=ev_items,
                         queries=[q.format(metro=D.get("metro", "the metro"), quarter=D.get("quarter", "latest quarter")) for q in p["queries"]]))
    prof.sort(key=lambda x: -x["score"])
    top = [x for x in prof if x["likelihood"] in ("HIGH", "MEDIUM-HIGH", "MEDIUM")]
    missing_ev = [x["name"] for x in top if not x["evidence"]]
    if missing_ev:
        flags.append("No demand evidence yet for: " + "; ".join(missing_ev) + ". Run the listed queries and re-run.")
    thin = any(x["credit_case"] == "loss_2pct" and x["likelihood"] in ("HIGH", "MEDIUM-HIGH") for x in prof)
    sens = []
    if thin:
        sens.append(dict(case="Credit loss 2.0% (Rollover Block (d): likely tenant private, no guarantor)", credit=CREDIT_LOSS_THIN))
    if signed:
        sens.append(dict(case=f"Lease-up {mkt['leaseup_override_months']} mo (v4.40 override NOT governing: {mkt['override_not_governing_reason']})",
                         lease_up_dt=mkt["leaseup_override_months"], governs_base=False))
    elif mkt["leaseup_override_months"] > 9:
        sens.append(dict(case=f"Lease-up {mkt['leaseup_override_months']} mo (v4.40 evidence override: governs Base)",
                         lease_up_dt=mkt["leaseup_override_months"], governs_base=True))
    else:
        sens.append(dict(case="Lease-up 12 mo (marketing-history sensitivity)", lease_up_dt=12))
    if thin:
        sens.append(dict(case="Tenant-profile case", credit=CREDIT_LOSS_THIN, lease_up_dt=max(12, mkt["leaseup_override_months"])))
    return dict(building=b, marketing=mkt, timeline=[e for _, _, e, _ in ev], profiles=prof, flags=flags, sensitivities=sens,
                lease_terms=(lease_terms or {}), recommendation_lease_security="Require a guaranty or a 3-6 month deposit" if thin else "Standard security")


def md(R):
    m = R["marketing"]
    L = ["### Rule 17 tenant demand and marketing history", "",
         f"- On the lease market since {m['first_lease_listing']}: **{m['months_on_lease_market']} months**, lease signed: {'yes' if m['lease_signed'] else 'no'}; through the assumed close {m['months_marketed_through_close']} months.",
         f"- Lease-Up Block evidence override (v4.40): Base downtime = MAX(9, {m['months_marketed_through_close']}/2) = **{m['leaseup_override_months']} months**"
         + ("." if m["leaseup_override_governs"] else f" (NOT governing: {m['override_not_governing_reason']})."),
         f"- Sale-ask change since current owner's first ask: {m['ask_change']:+.1%}." if m["ask_history"] else "- No sale-ask history for the current owner.",
         f"- Lease-rent change since the first listing after the last reset: {m['lease_rent_change']:+.1%}." if m["lease_rent_history"] else "- No lease-rent history.", "",
         "| Date | Party | Type | Terms | Source |", "|---|---|---|---|---|"]
    L += ["| " + " | ".join(md_cell(x) for x in (e["date"], e["party"], e["type"], e.get("terms", ""), e.get("source", ""))) + " |"
          for e in R["timeline"]]
    L += ["", "| Profile | Score | Likelihood | Fits | Constraints | Credit | Evidence |", "|---|---|---|---|---|---|---|"]
    for p in R["profiles"]:
        evs = "; ".join(f"{x['item']} ({x['source']})" for x in p["evidence"]) or "none yet"
        L.append("| " + " | ".join(md_cell(x) for x in (p["name"], p["score"], p["likelihood"], "; ".join(p["fits"]),
                                                          "; ".join(p["constraints"]), p["credit"], evs)) + " |")
    L += ["", "Required sensitivities:"] + [f"- {s['case']}" for s in R["sensitivities"]]
    L += ["", f"Lease security: {R['recommendation_lease_security']}."]
    if R["flags"]: L += ["", "Flags:"] + [f"- {f}" for f in R["flags"]]
    return "\n".join(L)


def xlsx(R, path, save_to=None):
    """Write a standalone workbook holding only the Tenant_Demand tab. Never the live model: refuses an
    existing file with any other sheet (or one that cannot be read as a workbook). Move the tab into the
    model in Excel. save_to (CLI use) writes to a temporary path that is moved onto `path` later."""
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    if os.path.exists(path):
        try:
            wb0 = load_workbook(path, read_only=True); names = list(wb0.sheetnames); wb0.close()
        except Exception as e:
            raise ValueError(f"refusing to overwrite {path}: not a readable workbook ({e})")
        others = [n for n in names if n != SHEET]
        if others:
            raise ValueError(f"refusing to write {path}: it holds other sheets ({', '.join(others)}). --xlsx writes a "
                             "standalone Tenant_Demand workbook only; never point it at the live model.")
    wb = Workbook(); ws = wb.active; ws.title = SHEET
    H = Font(bold=True, color="FFFFFF", name="DM Sans", size=9); F = PatternFill("solid", fgColor="1B2A4A"); B = Font(name="DM Sans", size=9)
    ws["A1"] = "Tenant demand and marketing history (Rule 17, v4.65)"; ws["A1"].font = Font(bold=True, size=12, color="1B2A4A", name="EB Garamond")
    def put(r, c, v):   # text that starts like a formula (= + - @) is stored as a literal string
        x = ws.cell(row=r, column=c, value=v)
        if isinstance(v, str) and v[:1] in ("=", "+", "-", "@"): x.data_type = "s"
        return x
    def hdr(r, cols):
        for j, c in enumerate(cols):
            x = ws.cell(row=r, column=1 + j, value=c); x.font = H; x.fill = F
    m = R["marketing"]; r = 3
    close_row = r + 2   # "Months marketed through assumed close" is the third row of the block
    for lab, v in (("First lease listing", m["first_lease_listing"]), ("Months on lease market (as of)", m["months_on_lease_market"]),
                   ("Months marketed through assumed close", m["months_marketed_through_close"]),
                   ("Lease-Up Base downtime per v4.40 override", f"=ROUND(MAX(9,B{close_row}/2),1)"),
                   ("v4.40 override governs Base", "yes" if m["leaseup_override_governs"] else f"no ({m['override_not_governing_reason']})"),
                   ("Lease signed", "yes" if m["lease_signed"] else "no"),
                   ("Dual lease offering", "yes" if m["dual_lease_offering"] else "no")):
        put(r, 1, lab).font = B
        (ws.cell(row=r, column=2, value=v) if lab.startswith("Lease-Up Base downtime") else put(r, 2, v)).font = B; r += 1
    r += 1; hdr(r, ["Date", "Party", "Type", "Terms", "Price", "Source"]); r += 1
    for e in R["timeline"]:
        for j, k in enumerate(("date", "party", "type", "terms", "price", "source")):
            put(r, 1 + j, e.get(k)).font = B
        r += 1
    r += 1; hdr(r, ["Profile", "Score", "Likelihood", "Fits", "Constraints", "Credit", "Rent driver", "Evidence", "Research queries"]); r += 1
    for p in R["profiles"]:
        vals = [p["name"], p["score"], p["likelihood"], "; ".join(p["fits"]), "; ".join(p["constraints"]), p["credit"], p["rent_driver"],
                "; ".join(f"{x['item']} ({x['source']})" for x in p["evidence"]) or "none yet", " | ".join(p["queries"])]
        for j, v in enumerate(vals): put(r, 1 + j, v).font = B
        r += 1
    r += 1; hdr(r, ["Required sensitivity", "Parameters"]); r += 1
    for s in R["sensitivities"]:
        put(r, 1, s["case"]).font = B
        put(r, 2, json.dumps({k: v for k, v in s.items() if k != "case"})).font = B; r += 1
    r += 1
    for f in R["flags"]:
        put(r, 1, "FLAG: " + f).font = B; r += 1
    for col, w in zip("ABCDEFGHI", (46, 30, 16, 50, 50, 22, 32, 50, 60)): ws.column_dimensions[col].width = w
    for row in ws.iter_rows():
        for c in row: c.alignment = Alignment(wrap_text=True, vertical="top")
    wb.save(save_to or path)


SPREADSHEET_EXT = (".xls", ".xlsx", ".xlsm", ".xlsb", ".xlt", ".xltx", ".xltm", ".xla", ".xlam", ".xlw", ".ods", ".ots", ".fods", ".csv")


def guard_outputs(outputs, inputs):
    """Refuse, before anything is written, an --md/--json destination that names an alternate data stream
    (a ':' after the drive), has a spreadsheet extension as typed (trailing dots and spaces ignored, as Windows
    does) or once resolved (an 8.3 short name such as TEMPLA~1.XLT resolves to Template.xltx), or resolves to an
    input file."""
    ins = {os.path.normcase(os.path.realpath(p)) for p in inputs if p}
    for flag, dst in outputs:
        if not dst: continue
        if ":" in os.path.splitdrive(dst)[1]:
            raise ValueError(f"{flag} {dst}: refusing a path with ':' (alternate data stream)")
        real = os.path.realpath(dst)
        if any(os.path.splitext(p.rstrip(". "))[1].lower() in SPREADSHEET_EXT for p in (dst, real)):
            raise ValueError(f"{flag} {dst}: refusing to write a text report over a spreadsheet path")
        if os.path.normcase(os.path.realpath(dst)) in ins:
            raise ValueError(f"{flag} {dst}: refusing to overwrite an input file")


def md_cell(v):
    """A markdown table cell: pipes and backslashes escaped and line breaks flattened (as flyer_tieout.md_cell)."""
    return str(v).replace("\\", "\\\\").replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def write_all(outs):
    """All-or-nothing output. outs = [(dst, writer(tmp_path))]. Every output goes to a temporary sibling file;
    then each existing destination is moved to a backup and the new file moved in. On any failure the new
    files and temporaries are removed and every backup is restored; the exception propagates."""
    outs = [(dst, w) for dst, w in outs if dst]
    tag = f".partial-{os.getpid()}"
    tmps, backups, placed = [], [], []
    try:
        for dst, _ in outs:
            if os.path.isdir(dst): raise ValueError(f"output path {dst} is a directory")
            if os.path.exists(dst) and not os.access(dst, os.W_OK): raise ValueError(f"output path {dst} is not writable")
        for dst, writer in outs:
            tmp = dst + tag + os.path.splitext(dst)[1]
            tmps.append(tmp); writer(tmp)
        for dst, _ in outs:
            if os.path.exists(dst):
                bak = dst + tag + ".bak"; os.replace(dst, bak); backups.append((bak, dst))
        for (dst, _), tmp in zip(outs, tmps):
            os.replace(tmp, dst); placed.append(dst)
    except BaseException:
        for dst in placed:
            if os.path.exists(dst): os.remove(dst)
        for bak, dst in backups:
            if os.path.exists(bak): os.replace(bak, dst)
        for tmp in tmps:
            if os.path.exists(tmp): os.remove(tmp)
        raise
    for bak, _ in backups:
        if os.path.exists(bak): os.remove(bak)


def _utf8_stdio():
    for st in (sys.stdout, sys.stderr):
        try: st.reconfigure(encoding="utf-8", errors="replace")
        except Exception: pass


def main(argv=None):
    _utf8_stdio()
    ap = argparse.ArgumentParser(); ap.add_argument("demand"); ap.add_argument("--catalog", default=os.path.join(HERE, "tenant_profiles.json"))
    ap.add_argument("--xlsx", metavar="OUT_XLSX", help="standalone Tenant_Demand workbook to write (never the live model)")
    ap.add_argument("--md"); ap.add_argument("--json"); a = ap.parse_args(argv)
    try:
        guard_outputs([("--md", a.md), ("--json", a.json)], [a.demand, a.catalog])
        if a.xlsx and os.path.normcase(os.path.realpath(a.xlsx)) in {os.path.normcase(os.path.realpath(x)) for x in (a.demand, a.catalog)}:
            raise ValueError(f"--xlsx {a.xlsx}: refusing to overwrite an input file")
        with open(a.demand, encoding="utf-8") as fh: D = json.load(fh)
        with open(a.catalog, encoding="utf-8") as fh: C = json.load(fh)
        R = run(D, C)
        t = md(R); print(t)
        def w_md(tmp):
            with open(tmp, "w", encoding="utf-8") as fh: fh.write(t)
        def w_json(tmp):
            with open(tmp, "w", encoding="utf-8") as fh: json.dump(R, fh, indent=1, default=str)
        write_all([(a.xlsx, lambda tmp: xlsx(R, a.xlsx, save_to=tmp)), (a.md, w_md), (a.json, w_json)])
    except Exception as e:   # fail closed: bad input or an unwritten output halts, and leaves no partial output
        print(f"ERROR (exit 2, fail closed): {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
