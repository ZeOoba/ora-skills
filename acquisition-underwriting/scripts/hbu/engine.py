"""Price every HBU strategy through ora_walk and apply the HBU-only gates.

Per strategy: `ora_walk.components.solve_components` on the strategy's ComponentDeal gives the legs (Basis, Yield,
IRR) for the Base and the Lens Downside, the IRR floor with its derived add-ons, and the binding walk = the lower of
the Base walk (MIN of its legs) and the Downside walk (MIN of its legs). This module never re-solves or re-floors
anything; it adds:

  * the land-lever gate: a strategy with a yard or a land sale has no governing walk without a survey or site plan,
    the FEMA determination and (for a sale) 3+ land comps; its walk is reported as a sensitivity only;
  * the RCT gate: without the private RCT table ora_walk raises, and no strategy gets a walk (never a MIN of the
    other legs);
  * report-only lines: bear / bull walks (same floor and basis, inputs flexed), IRR and federal after-tax IRR at ask;
  * the recommendation: the highest governing walk among strategies whose evidence lets them replace the doctrine
    walk (zoning letter, rent support, land evidence); otherwise the doctrine strategy.
"""
from __future__ import annotations

from dataclasses import replace

from ora_walk import components as C
from ora_walk import doctrine as D
from ora_walk import rct_table
from ora_walk.solver import basis_context, irr, normalize_market

from .config import Deal

GOVERNING, SENSITIVITY, NO_WALK = "GOVERNING", "SENSITIVITY ONLY", "NO WALK"
RCT_UNAVAILABLE = "RCT TABLE UNAVAILABLE: no basis leg, so no walk (the other legs never stand in for it)"


def governing_deal(cd: C.ComponentDeal, res: dict) -> C.ComponentDeal:
    """The deal on the tax case ora_walk solved the walk on."""
    pt = cd.property_tax
    if pt is None or res.get("tax_case") is None:
        return cd
    return replace(cd, property_tax={**pt, "case": res["tax_case"]})


def flex(cd: C.ComponentDeal, s: dict) -> C.ComponentDeal:
    """Bear / bull inputs: rent +/- per SF on every suite, lease-up downtime +/- months on suites vacant at close,
    exit cap +/- on every component and overlay, day-1 capex x mult. Report only, never a walk that governs."""
    comps = []
    for c in cd.components:
        kw = {"rent_psf": max(0.01, c.rent_psf + s["rent_delta_psf"]), "exit_cap": c.exit_cap + s["exit_cap_delta"]}
        if c.lease_expiry_month is None:
            base = c.downtime_m if c.downtime_m is not None else D.LEASE_UP_DOWNTIME_MONTHS
            kw["downtime_m"] = max(0, base + int(s["downtime_delta_m"]))
        comps.append(replace(c, **kw))
    ovs = [{**o, "exit_cap": o["exit_cap"] + s["exit_cap_delta"]} if o.get("exit_cap") is not None else dict(o)
           for o in cd.overlays]
    return replace(cd, components=comps, overlays=ovs, capex=cd.capex * s["capex_mult"])


def sensitivity_walk(cd: C.ComponentDeal, res: dict, s: dict, market) -> float:
    """The strategy's lowest leg (Base and Downside) with flexed inputs, at the strategy's own floor and basis."""
    d2 = flex(governing_deal(cd, res), s)
    basis = basis_context(C._whole_view(cd), market, [])
    lb = C._legs(d2, False, res["irr_floor"], basis)
    ld = C._legs(d2, True, res["irr_floor"], basis)
    return min(min(lb.values()), min(ld.values()))


def aftertax_irr(deal: Deal, st: dict, cd: C.ComponentDeal, price: float):
    """Federal pass-through after-tax unlevered IRR at `price`, report only (the cost-seg-tax-layer skill owns the
    FULL-mode after-tax step). Building basis (price x (1 + closing + transfer) x (1 - land share) + day-1 capex)
    straight line over 39 years, mid-month in Year 1; every capital line over 15 years, half-year; ordinary rate on
    NOI less depreciation; a land sale's gain over its pro-rata land basis at the capital-gain rate; at exit,
    depreciation recaptured at the 1250 rate and the rest of the gain at the capital-gain rate."""
    at = deal.section("aftertax")
    m = C.model(cd, price)
    rows = m["rows"]
    acq = price * (1 + D.CLOSING_COST + cd.acquisition_tax_pct)
    land_basis = acq * at["land_share"]
    bldg = acq - land_basis + cd.capex
    sold = 0.0
    if st.get("land_sale"):
        ls = deal.cfg["land_sales"][st["land_sale"]]
        sold = land_basis * ls["sf"] / deal.cfg["site"]["parcel_sf"]
    cfs, cum = [m["cf_pre_tax"][0]], 0.0
    cap = rows["capital"]
    for t in range(D.HOLD_YEARS):
        dep = bldg / 39 * (11.5 / 12 if t == 0 else 1.0)
        dep += sum(cap[: t + 1]) / 15 - cap[t] / 30
        cum += dep
        tax = (rows["noi"][t] - dep) * at["ordinary_rate"]
        if rows["proceeds"][t]:
            tax += (rows["proceeds"][t] - sold) * at["cg_rate"]
        cfs.append(m["cf_pre_tax"][t + 1] - tax)
    adjusted = acq + cd.capex + sum(cap[: D.HOLD_YEARS]) - sold - cum
    gain = m["net_sale"] - adjusted
    recapture = max(0.0, min(gain, cum))
    cfs[-1] -= recapture * at["rate_1250"] + max(0.0, gain - recapture) * at["cg_rate"]
    return irr(cfs)


def run_strategy(deal: Deal, st: dict) -> dict:
    tag = st["tag"]
    cd = deal.component_deal(tag)
    out = {"tag": tag, "name": st["name"], "label": st.get("label") or tag, "doctrine": bool(st.get("doctrine")),
           "land_lever": bool(st.get("yard") or st.get("land_sale"))}
    try:
        res = C.solve_components(cd, deal.ust)
    except rct_table.RctTableUnavailable as e:
        out.update(status=NO_WALK, reason=f"{RCT_UNAVAILABLE} ({e})", governing=None, binding=None,
                   legs_base=None, legs_downside=None, base_walk=None, downside_walk=None, irr_floor=None,
                   irr_floor_addons=None, flags=[], bear=None, bull=None, irr_at_ask=None, aftertax_irr_at_ask=None,
                   eligible=False, replace_gap=RCT_UNAVAILABLE)
        return out
    gdeal = governing_deal(cd, res)
    gate = deal.land_gate(st)
    binding = res["binding_walk"]
    out.update(irr_floor=res["irr_floor"], irr_floor_addons=res["irr_floor_addons"], legs_base=res["legs_base"],
               legs_downside=res["legs_downside"], base_walk=res["base_walk"], downside_walk=res["downside_walk"],
               binding=binding, binding_case=res["binding_case"], tax_case=res["tax_case"],
               majority_vacant=res["majority_vacant"], flags=res["flags"],
               status=SENSITIVITY if gate else GOVERNING, reason=gate or "",
               governing=None if gate else binding)
    sens = deal.section("sensitivity")
    market = normalize_market(cd.market)
    out["bear"] = sensitivity_walk(cd, res, sens["bear"], market)
    out["bull"] = sensitivity_walk(cd, res, sens["bull"], market)
    out["irr_at_ask"] = irr(C.model(gdeal, deal.ask)["cf_floor_test"])
    out["aftertax_irr_at_ask"] = aftertax_irr(deal, st, gdeal, deal.ask)
    gap = deal.replace_gate(st)
    out["replace_gap"] = gap or ""
    out["eligible"] = gap is None and out["governing"] is not None
    return out


def run(deal: Deal) -> dict:
    rows = [run_strategy(deal, st) for st in deal.strategies]
    by = {r["tag"]: r for r in rows}
    doc = by[deal.doctrine_tag]
    rec = doc["tag"] if doc["governing"] is not None else None
    best = doc["governing"]
    for r in rows:
        if r["eligible"] and not r["doctrine"] and best is not None and r["governing"] > best + 0.5:
            rec, best = r["tag"], r["governing"]
    bridge = []
    if rec is not None:
        path = [t for t in (deal.section("summary").get("bridge_path") or []) if t in by]
        # a bridge step is a strategy that may replace the doctrine walk (governing AND evidenced), never a
        # sensitivity or an unevidenced strategy
        steps = [doc["tag"]] + [t for t in path if by[t]["eligible"] and t not in (doc["tag"], rec)]
        if rec != doc["tag"]:
            steps.append(rec)
        bridge = steps
    excluded = [r["tag"] for r in rows if not r["eligible"] and not r["doctrine"]]
    return {"deal_id": deal.cfg["deal"]["id"], "title": deal.cfg["deal"]["title"], "ask": deal.ask, "ust": deal.ust,
            "ust_source": deal.cfg["deal"]["ust_source"], "market": deal.market, "doctrine_tag": doc["tag"],
            "recommended": rec, "bridge": bridge, "bridge_excluded": excluded, "strategies": rows,
            "doctrine_version": C.D.DOCTRINE_VERSION,
            "complete": all(r["status"] != NO_WALK for r in rows)}
