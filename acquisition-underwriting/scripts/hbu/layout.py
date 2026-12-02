"""Demising-layout gate and to-scale SVG plan (standard library only). Nothing is priced while any breach stands.

Each option in deal.json `layout.options` lists its suites; every suite must have:
  1. restroom access inside the suite (`restroom: true`);
  2. its own office (`office_sf` > 0);
  3. docks sized 1 per 4,000-12,000 SF;
  4. an office share that fits the user type: distribution 5-15%, flex / light-industrial 15-25%;
  5. new docks, restrooms or office (`new_docks`, `new_restrooms`, `new_office_sf`) carried in the demise budget:
     the option lists "docks" / "restrooms" / "office" in `budget_items`, and every strategy that prices the layout
     carries strategy `capex`.
Coverage (fail closed): every strategy with more than one suite needs an option whose suite areas equal its priced
suites; an option naming a strategy must match it; option titles are present and unique. The SVG draws the suites
side by side across `layout.building` (length_ft x depth_ft, which must equal the building SF within 2%).
"""
from __future__ import annotations

import os
from xml.sax.saxutils import escape

DOCK_SF_MIN, DOCK_SF_MAX = 4000, 12000
OFFICE_SHARE = {"distribution": (0.05, 0.15), "flex": (0.15, 0.25), "light_industrial": (0.15, 0.25)}
COVERAGE = "layout coverage"


def check_suite(s: dict) -> list:
    errs, name, sf = [], s.get("name", "?"), s.get("sf", 0) or 0
    if not s.get("restroom"):
        errs.append(f"{name}: no restroom access inside the suite")
    office = s.get("office_sf", 0) or 0
    if office <= 0:
        errs.append(f"{name}: no office of its own")
    docks = s.get("docks", 0) or 0
    if docks <= 0:
        errs.append(f"{name}: no dock positions")
    elif not DOCK_SF_MIN <= sf / docks <= DOCK_SF_MAX:
        errs.append(f"{name}: {sf / docks:,.0f} SF per dock is outside 1 per {DOCK_SF_MIN:,}-{DOCK_SF_MAX:,} SF")
    ut = s.get("user_type")
    if ut not in OFFICE_SHARE:
        errs.append(f"{name}: user_type must be one of {sorted(OFFICE_SHARE)}, got {ut!r}")
    elif sf > 0 and office > 0:
        lo, hi = OFFICE_SHARE[ut]
        if not lo <= office / sf <= hi:
            errs.append(f"{name}: office share {office / sf:.1%} is outside the {ut} band {lo:.0%}-{hi:.0%}")
    return errs


def _priced(deal, st) -> list:
    return sorted(s["sf"] for s in deal.suites(st))


def check(deal) -> dict:
    """{option title or COVERAGE: [breaches]}; empty lists everywhere = pass."""
    lay = deal.section("layout")
    opts = lay.get("options") or []
    out = {COVERAGE: []}
    titles = [o.get("title") for o in opts]
    if any(not isinstance(t, str) or not t.strip() for t in titles) or len(set(titles)) != len(titles):
        out[COVERAGE].append("every layout option needs a unique, non-empty title")
        return out
    if opts:
        b = lay.get("building") or {}
        L, Wd = b.get("length_ft"), b.get("depth_ft")
        if not (isinstance(L, (int, float)) and isinstance(Wd, (int, float)) and L > 0 and Wd > 0):
            out[COVERAGE].append("layout.building needs length_ft and depth_ft (to-scale plan)")
        elif abs(L * Wd / deal.building_sf() - 1) > 0.02:
            out[COVERAGE].append(f"layout.building {L} x {Wd} ft = {L * Wd:,.0f} SF is not the building's "
                                 f"{deal.building_sf():,.0f} SF (within 2%)")
    leasing = [s for s in deal.strategies if not s.get("storage")]
    for o in opts:
        errs = []
        budget = set(o.get("budget_items") or [])
        sfs = sorted(s.get("sf", 0) for s in o.get("suites") or [])
        for s in o.get("suites") or []:
            errs += check_suite(s)
            for field, item in (("new_docks", "docks"), ("new_restrooms", "restrooms"), ("new_office_sf", "office")):
                if (s.get(field) or 0) > 0 and item not in budget:
                    errs.append(f"{s.get('name', '?')}: {field} > 0 but the demise budget does not carry '{item}'")
        tag = o.get("strategy")
        if tag is not None:
            st = next((s for s in leasing if s["tag"] == tag), None)
            if st is None:
                errs.append(f"names unknown or non-leasing strategy {tag!r}")
            elif _priced(deal, st) != sfs:
                errs.append(f"suite SF {sfs} does not match strategy {tag}'s priced suites {_priced(deal, st)}")
        if any((s.get(f) or 0) > 0 for s in o.get("suites") or [] for f in ("new_docks", "new_restrooms",
                                                                            "new_office_sf")):
            for st in leasing:
                if (st["tag"] == tag or _priced(deal, st) == sfs) and not st.get("capex"):
                    errs.append(f"new docks/restrooms/office but strategy {st['tag']} carries no capex demise budget")
        out[o["title"]] = errs
    drawn = [sorted(s.get("sf", 0) for s in o.get("suites") or []) for o in opts]
    for st in leasing:
        if len(deal.suites(st)) > 1 and _priced(deal, st) not in drawn:
            out[COVERAGE].append(f"strategy {st['tag']} prices {len(deal.suites(st))} demised suites "
                                 f"{_priced(deal, st)} but no layout option matches them")
    return out


def breaches(deal) -> list:
    return [f"{k}: {e}" for k, errs in check(deal).items() for e in errs]


def svg(deal, opt: dict) -> str:
    b = deal.section("layout")["building"]
    L, Wd = float(b["length_ft"]), float(b["depth_ft"])
    k = 700 / L
    h = Wd * k
    body, x = [], 30.0
    for s in opt["suites"]:
        w = s["sf"] / Wd * k
        body.append(f'<rect x="{x:.1f}" y="40" width="{w:.1f}" height="{h:.1f}" fill="#f2f2f2" stroke="#000"/>')
        off = (s["office_sf"] / Wd) * k
        body.append(f'<rect x="{x:.1f}" y="40" width="{off:.1f}" height="{h:.1f}" fill="#bdd7ee" stroke="#000"/>')
        for d in range(int(s["docks"])):
            dx = x + w * (d + 1) / (s["docks"] + 1)
            body.append(f'<rect x="{dx - 4:.1f}" y="{40 + h - 3:.1f}" width="8" height="6" fill="#000"/>')
        body.append(f'<text x="{x + 4:.1f}" y="{40 + h / 2:.1f}">{escape(s["name"])} {s["sf"]:,.0f} SF</text>')
        body.append(f'<text x="{x + 4:.1f}" y="{40 + h / 2 + 14:.1f}">office {s["office_sf"]:,.0f} / '
                    f'{int(s["docks"])} docks{" / WC" if s.get("restroom") else ""}</text>')
        x += w
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="760" height="{h + 80:.0f}" font-family="Arial" '
            f'font-size="11"><text x="10" y="20" font-weight="bold">{escape(opt["title"])} (to scale: '
            f'{L:,.0f} x {Wd:,.0f} ft; blue = office)</text>' + "".join(body) + "</svg>")


def write(deal, out_dir: str) -> list:
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    for i, o in enumerate(deal.section("layout").get("options") or []):
        p = os.path.join(out_dir, f"layout_{i + 1}.svg")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(svg(deal, o))
        paths.append(p)
    return paths
