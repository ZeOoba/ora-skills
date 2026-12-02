"""Load and validate an HBU deal.json (schema 2) and turn every strategy into an ora_walk ComponentDeal.

The HBU layer restates no doctrine check. Suites become ora_walk components and the building block becomes the
ComponentDeal's own fields, so ora_walk's validation, cited_overrides gate, LOOSER-THAN-DOCTRINE measurement,
IRR add-on derivation, basis leg and stabilization-year guards apply to every strategy. This module adds only:

  * the overlay inputs ora_walk cannot express (yard, land sale, storage conversion): every numeric input needs a
    source, and every departure from an HBU default (HBU_DEFAULTS) needs a citation in building.cited_overrides
    under its `yard.<name>.<key>` / `land_sale.<name>.<key>` / `storage.<name>.<key>` label;
  * the per-strategy IRR add-on inputs ora_walk takes as given: single tenant (any one tenant > 50% of rent,
    suites and yard), environmental (the site's use, or an IOS yard), majority-vacant stays derived by ora_walk;
  * one site evidence block: the FEMA flag that clears the basis land credit is the same flag that admits a land
    lever (they can no longer disagree);
  * strategy evidence for replacing the doctrine walk (zoning letter, rent support).

Everything is collected and raised as one HbuConfigError listing every problem.
"""
from __future__ import annotations

import copy
import json
import math
import re
from dataclasses import replace

from ora_walk import components as C
from ora_walk import doctrine as D
from ora_walk.solver import normalize_market

from . import overlays as O

SCHEMA_VERSION = 2
TAG_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]{0,24}$")
SINGLE_TENANT_SHARE = 0.50     # doctrine: any ONE tenant strictly above 50% of rent

# HBU defaults for overlay inputs. A departure in the looser direction needs a citation (label in
# building.cited_overrides). [EST] values are HBU conventions until the December back-test; the doctrine ones cite
# their source. Direction: "min" = a lower input is looser, "max" = a higher input is looser.
HBU_DEFAULTS = {
    "yard": {
        "vacancy": (0.10, "min", "[EST] yard vacancy and turnover"),
        "free_months": (D.LEASE_UP_FREE_MONTHS, "min", "Lease-Up Block free rent"),
        "start_month": (1 + D.LEASE_UP_DOWNTIME_MONTHS, "min", "Lease-Up Block downtime (first lease month)"),
        "rate_growth": (D.MARKET_RENT_GROWTH, "max", "market rent growth Base"),
        "opex_growth": (D.EXPENSE_GROWTH, "min", "expense growth"),
        "lc_pct": (C.NEW_LEASE_LC, "min", "Lease-Up Block new-lease LC, % of lease consideration"),
        "lease_term_m": (C.DEFAULT_LEASE_TERM_M, "max", "default lease term (a longer term books fewer commissions)"),
    },
    "land_sale": {
        "cost_pct": (0.06, "min", "[EST] commission, plat, survey and legal"),
        "year": (2, "min", "[EST] earliest sale year: plat / lot split first"),
    },
    "storage": {
        "rate_growth": (D.MARKET_RENT_GROWTH, "max", "market rent growth Base"),
        "opex_growth": (D.EXPENSE_GROWTH, "min", "expense growth"),
        "expense_ratio": (0.35, "min", "[EST] operating cost floor, share of collections, excluding tax, insurance, "
                                       "R&M and management (Gabriel ruling 2026-12-01)"),
        "other_income_pct": (0.05, "max", "[EST] other-income cap, share of rent (Gabriel ruling 2026-12-01)"),
        "stabilized_occupancy": (0.90, "max", "[EST] stabilized economic occupancy ceiling (Gabriel go 2026-12-02)"),
    },
}
STORAGE_RAMP_MIN_YEAR = 3   # [EST] first stabilized year of a conversion vacant at close; Year 1 is the conversion
                            # (no occupancy). An earlier ramp is a cited departure (storage.<n>.occupancy)
YARD_KEYS = ("sf", "rate_psf", "start_month", "free_months", "vacancy", "rate_growth", "opex_psf", "opex_growth",
             "capex", "exit_cap", "lc_pct", "lease_term_m")
LAND_KEYS = ("sf", "price_psf", "cost_pct", "year", "comp_count")
STORAGE_KEYS = ("nrsf", "rate_psf", "rate_growth", "occupancy", "other_income_pct", "expense_ratio", "min_opex",
                "opex_growth", "conversion_cost", "exit_cap")
# Building fields the HBU layer sets itself (derived per strategy, or from the site block): never from deal.json.
DERIVED_FIELDS = {"name", "components", "overlays", "ask_price", "market", "single_tenant", "environmental_heavy_use",
                  "land_flood_cleared", "judgment_addons", "stabilization_year"}
SENSITIVITY_KEYS = {"rent_delta_psf", "downtime_delta_m", "exit_cap_delta", "capex_mult"}
SITE_KEYS = {"building_sf", "parcel_sf", "environmental_heavy_use", "flood_determination", "survey_or_site_plan",
             "survey_source", "separable_sf"}
FLOOD_RESULTS = ("clear", "sfha", "none")   # clear = no part of the excess land in a Special Flood Hazard Area
# Inputs whose zero would silently drop a cost: a zero is a cited departure (<kind>.<name>.<key>)
# in-place lease fields: refused on HBU suites (the building is vacant or owner-user at close)
IN_PLACE_FIELDS = ("lease_expiry_month", "in_place_rent_monthly", "in_place_bump", "first_bump_month")
ZERO_NEEDS_CITATION = {"storage": ("min_opex",), "yard": ("opex_psf", "capex")}
# Per-strategy building overrides: only inputs whose departure is measured (ora_walk DEAL_DEFAULTS) or cited here
# (exit_cap). Building facts (capex, insurance, R&M, tax, basis and land fields) are shared by every strategy: a
# strategy adds capital through its own `capex`, never by lowering the building's.
STRATEGY_BUILDING_KEYS = {"exit_cap", *C.DEAL_DEFAULTS}
AFTERTAX_KEYS = ("land_share", "ordinary_rate", "rate_1250", "cg_rate")
LAND_LEVER_NOTE = "sensitivity only: Lens (f) / Ruling 4"


class HbuConfigError(ValueError):
    """Every problem found in a deal.json, one per line."""


def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _int(x) -> bool:
    return _num(x) and int(x) == x


def _src(x) -> bool:
    return isinstance(x, str) and bool(x.strip())


class Deal:
    """A validated HBU deal: `strategies` (ordered dicts), `component_deal(tag)` (the ora_walk deal),
    `ust`, `ask`, `market`."""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.errors: list = []
        self._validate()
        if self.errors:
            raise HbuConfigError("deal.json is invalid:\n  - " + "\n  - ".join(self.errors))

    # ---------- accessors ----------
    @property
    def ask(self) -> float:
        return float(self.cfg["deal"]["ask_price"])

    @property
    def ust(self) -> float:
        return float(self.cfg["deal"]["ust"])

    @property
    def market(self):
        return normalize_market(self.cfg["deal"]["market"])

    @property
    def strategies(self) -> list:
        return self.cfg["strategies"]

    def by_tag(self, tag: str) -> dict:
        return next(s for s in self.cfg["strategies"] if s["tag"] == tag)

    @property
    def doctrine_tag(self) -> str:
        return next(s["tag"] for s in self.cfg["strategies"] if s.get("doctrine"))

    def section(self, key: str) -> dict:
        return self.cfg.get(key) or {}

    def suites(self, st: dict) -> list:
        """The strategy's priced suites, after suite_defaults and suite_overrides."""
        raw = st.get("suites")
        if raw is None:
            return []
        lst = self.cfg["suite_sets"][raw] if isinstance(raw, str) else raw
        base = self.section("suite_defaults")
        return [{**base, **s, **(st.get("suite_overrides") or {})} for s in lst]

    # ---------- validation ----------
    def err(self, msg: str) -> None:
        self.errors.append(msg)

    def _validate(self) -> None:
        cfg = self.cfg
        if cfg.get("schema_version") != SCHEMA_VERSION:
            self.err(f"schema_version must be {SCHEMA_VERSION} (the v1 HBU schema re-implemented doctrine; rebuild "
                     "the deal from examples/synthetic_deal.json)")
            return
        known = {"schema_version", "deal", "building", "site", "suite_defaults", "suite_sets", "yards", "land_sales",
                 "storage_profiles", "strategies", "sensitivity", "summary", "layout", "aftertax", "_comment"}
        for k in sorted(set(cfg) - known):
            self.err(f"unknown top-level key {k!r}")
        dl = cfg.get("deal") or {}
        for k in ("id", "title", "market", "ust_source"):
            if not _src(dl.get(k)):
                self.err(f"deal.{k} is required (text)")
        if not (_num(dl.get("ask_price")) and dl["ask_price"] > 0):
            self.err("deal.ask_price must be a positive number")
        if not (_num(dl.get("ust")) and 0 < dl["ust"] < 0.20):
            self.err("deal.ust must be a decimal in (0, 0.20): FRED DGS10 trailing 30-day average, cite it in ust_source")
        b = cfg.get("building")
        if not isinstance(b, dict):
            self.err("building is required (ComponentDeal fields shared by every strategy)")
            return
        for k in sorted(set(b) & DERIVED_FIELDS):
            self.err(f"building.{k} is derived by the HBU layer (or comes from deal / site), never an input")
        if not isinstance(b.get("property_tax"), dict):
            self.err("building.property_tax is required (pro-forma reassessed at price, State Reassessment Matrix)")
        self._validate_aftertax()
        self._validate_site()
        self._validate_overlay_inputs()
        strats = cfg.get("strategies")
        if not isinstance(strats, list) or not strats:
            self.err("strategies must be a non-empty list")
            return
        tags = [s.get("tag") for s in strats]
        for t in tags:
            if not isinstance(t, str) or not TAG_RE.match(t):
                self.err(f"strategy tag {t!r}: letters/digits, starts with a letter, 25 chars max")
        if len(set(tags)) != len(tags):
            self.err("strategy tags must be unique")
        if sum(1 for s in strats if s.get("doctrine")) != 1:
            self.err("exactly one strategy must be marked doctrine: true (the doctrine single-tenant lease, the "
                     "walk every HBU strategy is compared with)")
        if self.errors:
            return
        sat = b.get("satellite")
        if self.market not in D.TERTIARY_MARKETS and not isinstance(sat, bool):
            self.err("building.satellite must be true or false (the tertiary/satellite add-on is never left untested)")
        if not isinstance(b.get("new_operating_competency"), bool):
            self.err("building.new_operating_competency must be true or false (the competency add-on is never left "
                     "untested; Gabriel ruling 2026-12-02)")
        for s in strats:
            self._validate_strategy(s)
        if self.errors:
            return
        self._validate_citations()
        self._validate_sensitivity()
        for s in strats:          # last: ora_walk's own validation of the built deal (cited_overrides gate included)
            try:
                C.validate(self.component_deal(s["tag"]))
            except Exception as e:     # noqa: BLE001 - every ora_walk refusal is a config error
                self.err(f"strategy {s['tag']}: ora_walk refused the deal: {e}")

    def _validate_site(self) -> None:
        site = self.cfg.get("site")
        if not isinstance(site, dict):
            self.err("site is required: {environmental_heavy_use, flood_determination, survey_or_site_plan, ...}")
            return
        for k in sorted(set(site) - SITE_KEYS):
            self.err(f"site.{k} is not a known input (fema_determined is replaced by flood_determination)")
        fd = site.get("flood_determination")
        if not (isinstance(fd, dict) and set(fd) == {"result", "source"} and fd["result"] in FLOOD_RESULTS):
            self.err(f"site.flood_determination must be {{result: {' | '.join(FLOOD_RESULTS)}, source}}: only a "
                     "determination that CLEARS the excess land credits land or admits a land lever (Gate 5 / Ruling 4)")
        elif fd["result"] != "none" and not _src(fd["source"]):
            self.err("site.flood_determination.source is required with a determination (cite it)")
        if not (_num(site.get("parcel_sf")) and site["parcel_sf"] > 0):
            self.err("site.parcel_sf is required (land basis sold in a land sale, separable land check)")
        if not (_num(site.get("building_sf")) and site["building_sf"] > 0):
            self.err("site.building_sf (GBA) is required: every leasing strategy's suites must sum to it")
        if not isinstance(site.get("environmental_heavy_use"), bool):
            self.err("site.environmental_heavy_use must be true or false (IOS, automotive, legacy manufacturing, dry "
                     "cleaner, UST): the add-on is never left untested")
        for flag, src in (("survey_or_site_plan", "survey_source"),):
            if not isinstance(site.get(flag), bool):
                self.err(f"site.{flag} must be true or false")
            elif site[flag] and not _src(site.get(src)):
                self.err(f"site.{flag} is true without site.{src} (cite the determination / the survey)")
        if site.get("survey_or_site_plan"):
            if not (_num(site.get("separable_sf")) and site["separable_sf"] > 0):
                self.err("site.separable_sf (separable acreage in SF, from the survey or site plan) is required "
                         "with a survey")

    def _validate_aftertax(self) -> None:
        at = self.cfg.get("aftertax")
        if not isinstance(at, dict):
            self.err("aftertax is required: {land_share, ordinary_rate, rate_1250, cg_rate, sources} (report-only line)")
            return
        for k in AFTERTAX_KEYS:
            if not (_num(at.get(k)) and 0 <= at[k] < 1):
                self.err(f"aftertax.{k} must be a decimal in [0, 1)")
            if not _src((at.get("sources") or {}).get(k)):
                self.err(f"aftertax.sources.{k} is required")
        for k in sorted(set(at) - set(AFTERTAX_KEYS) - {"sources"}):
            self.err(f"aftertax.{k} is not a known input")

    def _validate_overlay_inputs(self) -> None:
        for sec, keys, kind in (("yards", YARD_KEYS, "yard"), ("land_sales", LAND_KEYS, "land_sale"),
                                ("storage_profiles", STORAGE_KEYS, "storage")):
            for name, v in (self.cfg.get(sec) or {}).items():
                where = f"{sec}.{name}"
                if not isinstance(v, dict):
                    self.err(f"{where} must be an object")
                    continue
                for k in sorted(set(v) - set(keys) - {"sources"}):
                    self.err(f"{where}.{k} is not a known input")
                srcs = v.get("sources") or {}
                for k in keys:
                    if k not in v:
                        self.err(f"{where}.{k} is required")
                    elif not _src(srcs.get(k)):
                        self.err(f"{where}.sources.{k} is required (every overlay input is sourced)")
                if any(k not in v for k in keys):
                    continue
                if kind == "yard":
                    self._yard_ranges(where, v)
                elif kind == "land_sale":
                    self._land_ranges(where, v)
                else:
                    self._storage_ranges(where, v)

    def _pos(self, where, v, keys, lo=0.0, strict=False):
        for k in keys:
            x = v.get(k)
            if not _num(x) or (x <= lo if strict else x < lo):
                self.err(f"{where}.{k} must be a number {'>' if strict else '>='} {lo}")

    def _frac(self, where, v, keys, hi_open=True):
        for k in keys:
            x = v.get(k)
            if not _num(x) or not (0 <= x < 1 if hi_open else 0 <= x <= 1):
                self.err(f"{where}.{k} must be a decimal in [0, 1)")

    def _yard_ranges(self, where, y):
        self._pos(where, y, ("sf", "rate_psf"), strict=True)
        self._pos(where, y, ("opex_psf", "capex"))
        self._frac(where, y, ("vacancy", "rate_growth", "opex_growth"))
        for k, lo, hi in (("start_month", 1, 120), ("free_months", 0, 11)):
            if not (_int(y.get(k)) and lo <= y[k] <= hi):
                self.err(f"{where}.{k} must be a whole number {lo}-{hi}")
        if not (_num(y.get("exit_cap")) and 0.03 <= y["exit_cap"] <= 0.20):
            self.err(f"{where}.exit_cap must be in [0.03, 0.20]")
        self._frac(where, y, ("lc_pct",))
        if not (_int(y.get("lease_term_m")) and 12 < y["lease_term_m"] <= 240):
            self.err(f"{where}.lease_term_m must be whole months, 13-240")

    def _land_ranges(self, where, ls):
        self._pos(where, ls, ("sf", "price_psf"), strict=True)
        self._frac(where, ls, ("cost_pct",))
        if not (_int(ls.get("year")) and 1 <= ls["year"] <= D.HOLD_YEARS):
            self.err(f"{where}.year must be a whole number 1-{D.HOLD_YEARS} (inside the hold)")
        psf = (self.cfg.get("site") or {}).get("parcel_sf")
        if _num(ls.get("sf")) and _num(psf) and ls["sf"] >= psf:
            self.err(f"{where}.sf must be below site.parcel_sf")
        if not (_int(ls.get("comp_count")) and ls["comp_count"] >= 0):
            self.err(f"{where}.comp_count must be a whole number (executed land comps behind price_psf)")

    def _storage_ranges(self, where, s):
        self._pos(where, s, ("nrsf", "rate_psf", "conversion_cost"), strict=True)
        bsf = (self.cfg.get("site") or {}).get("building_sf")
        if _num(s.get("nrsf")) and _num(bsf) and s["nrsf"] > bsf:
            self.err(f"{where}.nrsf {s['nrsf']:,.0f} exceeds the building's {bsf:,.0f} SF (net rentable never exceeds gross)")
        self._pos(where, s, ("min_opex",))
        self._frac(where, s, ("rate_growth", "other_income_pct", "expense_ratio", "opex_growth"))
        occ = s.get("occupancy")
        if not (isinstance(occ, list) and occ and all(_num(x) and 0 <= x <= 1 for x in occ)):
            self.err(f"{where}.occupancy must be a non-empty list of decimals in [0, 1] (economic occupancy by year; "
                     "the last value holds)")
        elif any(b < a for a, b in zip(occ, occ[1:])):
            self.err(f"{where}.occupancy must not fall: list the ramp to stabilization, then the stabilized value")
        if isinstance(s.get("occupancy"), list) and len(s["occupancy"]) > D.HOLD_YEARS + 1:
            self.err(f"{where}.occupancy lists {len(s['occupancy'])} years; the model runs {D.HOLD_YEARS + 1}")
        if not (_num(s.get("exit_cap")) and 0.03 <= s["exit_cap"] <= 0.20):
            self.err(f"{where}.exit_cap must be in [0.03, 0.20]")
        ref = D.EXIT_CAPS.get(self.market or "", D.DEFAULT_EXIT_CAP)
        if _num(s.get("exit_cap")) and s["exit_cap"] < ref - 1e-12:
            self.err(f"{where}.exit_cap {s['exit_cap']:.2%} is below the market's industrial exit cap {ref:.2%}: a "
                     "conversion is non-core and its cap is never below it (Gabriel ruling 2026-12-01)")

    def _validate_strategy(self, s: dict) -> None:
        t = s["tag"]
        where = f"strategy {t}"
        known = {"tag", "name", "label", "doctrine", "suites", "suite_overrides", "capex", "yard", "land_sale",
                 "storage", "building", "judgment_addons", "evidence"}
        for k in sorted(set(s) - known):
            self.err(f"{where}: unknown key {k!r}")
        if not _src(s.get("name")):
            self.err(f"{where}: name is required")
        if s.get("storage") is not None:
            if s["storage"] not in (self.cfg.get("storage_profiles") or {}):
                self.err(f"{where}: storage {s['storage']!r} is not in storage_profiles")
            if s.get("suites") is not None or s.get("yard") is not None:
                self.err(f"{where}: a storage conversion takes the whole building (no suites, no yard)")
            if s.get("doctrine"):
                self.err(f"{where}: the doctrine strategy is the single-tenant lease, never a conversion")
        else:
            raw = s.get("suites")
            if isinstance(raw, str):
                if raw not in (self.cfg.get("suite_sets") or {}):
                    self.err(f"{where}: suite set {raw!r} not found")
                    return
            elif not isinstance(raw, list) or not raw:
                self.err(f"{where}: suites must name a suite set or list suites")
                return
            sts = self.suites(s)
            for i, su in enumerate(sts):
                if not isinstance(su, dict) or not _src(su.get("name")) or not (_num(su.get("sf")) and su["sf"] > 0):
                    self.err(f"{where}: suite {i} needs a name and a positive sf")
                    return
                if not (_num(su.get("rent_psf")) and su["rent_psf"] > 0):
                    self.err(f"{where}: suite {su['name']}: rent_psf (market rent at close, USD/SF/yr) is required")
                held = sorted(k for k in IN_PLACE_FIELDS if k in su)
                if held:   # HBU runs on a vacant or owner-user building: every suite is leased up from close
                    self.err(f"{where}: suite {su['name']}: {held} describe an in-place lease; an HBU building is "
                             "vacant or owner-user at close, so every suite is priced through lease-up "
                             "(Gabriel ruling 2026-12-02)")
                if "exit_cap" in su:
                    self.err(f"{where}: suite {su['name']}: exit_cap is set per strategy (building.exit_cap); a suite "
                             "with its own use and cap belongs in its own strategy or a cited building.exit_cap")
            total = sum(su["sf"] for su in sts)
            if _num(self.cfg["site"].get("building_sf")) and abs(total - self.cfg["site"]["building_sf"]) > 0.5:
                self.err(f"{where}: suites total {total:,.0f} SF, not the building's {self.cfg['site']['building_sf']:,.0f}")
            if s.get("doctrine") and len(sts) != 1:
                self.err(f"{where}: the doctrine strategy is the single-tenant lease (one suite)")
        for k, sec in (("yard", "yards"), ("land_sale", "land_sales")):
            if s.get(k) is not None and s[k] not in (self.cfg.get(sec) or {}):
                self.err(f"{where}: {k} {s[k]!r} is not in {sec}")
        if s.get("doctrine") and (s.get("yard") or s.get("land_sale")):
            self.err(f"{where}: the doctrine strategy carries no land lever")
        if not (_num(s.get("capex", 0)) and s.get("capex", 0) >= 0):
            self.err(f"{where}: capex must be a non-negative number (strategy capital at close: demise, power)")
        bo = s.get("building") or {}
        if not isinstance(bo, dict):
            self.err(f"{where}: building overrides must be an object")
        else:
            for k in sorted(set(bo) - STRATEGY_BUILDING_KEYS):
                self.err(f"{where}: building.{k} cannot be overridden per strategy (shared building fact or derived; "
                         f"allowed: {sorted(STRATEGY_BUILDING_KEYS)})")
        ja = s.get("judgment_addons") or {}
        if not isinstance(ja, dict):
            self.err(f"{where}: judgment_addons must be {{label: {{addon, reason}}}}")
        ev = s.get("evidence") or {}
        if not isinstance(ev, dict) or set(ev) - {"zoning_letter", "rent_support"}:
            self.err(f"{where}: evidence takes zoning_letter and rent_support (source text or null)")
        site = self.cfg["site"]
        if site.get("survey_or_site_plan"):
            used = 0.0
            if s.get("yard"):
                used += self.cfg["yards"][s["yard"]]["sf"]
            if s.get("land_sale"):
                used += self.cfg["land_sales"][s["land_sale"]]["sf"]
            if used > site["separable_sf"] + 0.5:
                self.err(f"{where}: yard + land sale use {used:,.0f} SF, above the separable {site['separable_sf']:,.0f} "
                         "SF on the survey")

    def hbu_departures(self) -> list:
        """[(label, message)] for overlay inputs looser than their HBU default, and a lease exit cap below the
        market's (ora_walk only flags a core component cap below it): each needs a cited override."""
        out = []
        ref = D.EXIT_CAPS.get(self.market or "", D.DEFAULT_EXIT_CAP)
        caps = [("building.exit_cap", (self.cfg.get("building") or {}).get("exit_cap"))]
        caps += [(f"strategy.{s.get('tag')}.building.exit_cap", (s.get("building") or {}).get("exit_cap"))
                 for s in self.cfg.get("strategies") or [] if isinstance(s.get("building"), dict)]
        for label, cap in caps:
            if _num(cap) and cap < ref - 1e-12:
                out.append((label, f"exit cap {cap:.2%} below the market exit cap {ref:.2%}"))
        for name, v in (self.cfg.get("storage_profiles") or {}).items():
            occ = v.get("occupancy")
            if isinstance(occ, list) and occ and all(_num(x) for x in occ):
                # default ramp: 0% in the conversion year, rising in a straight line to the stabilized occupancy in
                # Year STORAGE_RAMP_MIN_YEAR; any year above that line is a cited departure
                above = [y + 1 for y in range(len(occ))
                         if occ[y] > occ[-1] * min(1.0, y / (STORAGE_RAMP_MIN_YEAR - 1)) + 1e-12]
                if above:
                    out.append((f"storage.{name}.occupancy", f"occupancy above the default ramp in Year(s) {above} "
                                f"(0% in Year 1, straight line to the stabilized {occ[-1]:.0%} by Year "
                                f"{STORAGE_RAMP_MIN_YEAR})"))
        for sec, kind in (("yards", "yard"), ("storage_profiles", "storage")):
            for name, v in (self.cfg.get(sec) or {}).items():
                for k in ZERO_NEEDS_CITATION[kind]:
                    if _num(v.get(k)) and v[k] <= 0:
                        out.append((f"{kind}.{name}.{k}", f"{k} is zero: the cost is dropped"))
        b = self.cfg.get("building") or {}
        site = self.cfg.get("site") or {}
        if not (_num(b.get("market_land_value")) and b["market_land_value"] > 0):
            # no basis land value to test the sale price against: every sale price is a cited departure (round 9)
            for name, v in (self.cfg.get("land_sales") or {}).items():
                out.append((f"land_sale.{name}.price_psf", "no building.market_land_value to test the sale price "
                            "against: cite the land comps behind it"))
        elif _num(site.get("parcel_sf")) and site["parcel_sf"] > 0:
            land_psf = b["market_land_value"] / site["parcel_sf"]
            for name, v in (self.cfg.get("land_sales") or {}).items():
                if _num(v.get("price_psf")) and v["price_psf"] > land_psf + 1e-9:
                    out.append((f"land_sale.{name}.price_psf", f"sale at USD {v['price_psf']:.2f}/SF above the basis "
                                f"land value USD {land_psf:.2f}/SF (building.market_land_value / site.parcel_sf)"))
        for sec, kind in (("yards", "yard"), ("land_sales", "land_sale"), ("storage_profiles", "storage")):
            for name, v in (self.cfg.get(sec) or {}).items():
                for k, (dv, direction, why) in HBU_DEFAULTS[kind].items():
                    x = v.get(k)
                    if k == "stabilized_occupancy":
                        occ = v.get("occupancy")
                        x = occ[-1] if isinstance(occ, list) and occ and _num(occ[-1]) else None
                    if not _num(x):
                        continue
                    if (direction == "min" and x < dv - 1e-12) or (direction == "max" and x > dv + 1e-12):
                        out.append((f"{kind}.{name}.{k}", f"{x} vs default {dv} ({why})"))
        return out

    def _validate_citations(self) -> None:
        cites = self.cfg["building"].get("cited_overrides") or {}
        if not isinstance(cites, dict) or not all(isinstance(k, str) and _src(v) for k, v in cites.items()):
            self.err("building.cited_overrides must map each departure label to a non-empty source")
            return
        for label, msg in self.hbu_departures():
            if label not in cites:
                self.err(f"undeclared departure {label}: {msg}. Use the default or cite it in building.cited_overrides")
        # a citation must name a live departure (stale citations hide a removed input)
        live = {lb for lb, _ in self.hbu_departures()}
        for s in self.cfg["strategies"]:
            try:
                live |= set(C.departure_labels(self.component_deal(s["tag"], cite=False)))
            except Exception:   # noqa: BLE001 - ora_walk validation reports the real problem
                pass
        for label in sorted(set(cites) - live):
            self.err(f"building.cited_overrides.{label} cites no departure in any strategy: remove it")
        # one citation covers one value: a cited departure must carry the same value in every strategy that has it
        seen = {}
        for s in self.cfg["strategies"]:
            try:
                cd = self.component_deal(s["tag"], cite=False)
                labels = C.departure_labels(cd)
            except Exception:   # noqa: BLE001
                continue
            for lb in labels:
                seen.setdefault(lb, {})[s["tag"]] = _departure_value(cd, lb)
        for lb, vals in sorted(seen.items()):
            if len({json.dumps(v, sort_keys=True, default=str) for v in vals.values()}) > 1:
                self.err(f"cited departure {lb} takes different values across strategies {vals}: one citation covers "
                         "one value (split the suite names, or use one value)")

    def _validate_sensitivity(self) -> None:
        sens = self.cfg.get("sensitivity") or {}
        for case in ("bear", "bull"):
            v = sens.get(case)
            if v is None:
                self.err(f"sensitivity.{case} is required (report-only walk)")
                continue
            if not isinstance(v, dict) or set(v) != SENSITIVITY_KEYS:
                self.err(f"sensitivity.{case} must give exactly {sorted(SENSITIVITY_KEYS)}")
                continue
            for k in SENSITIVITY_KEYS:
                if not _num(v[k]):
                    self.err(f"sensitivity.{case}.{k} must be a number")
            if _num(v.get("downtime_delta_m")) and not _int(v["downtime_delta_m"]):
                self.err(f"sensitivity.{case}.downtime_delta_m must be whole months")
            if _num(v.get("capex_mult")) and v["capex_mult"] <= 0:
                self.err(f"sensitivity.{case}.capex_mult must be positive")
        if not self.errors and sens:
            b, u = sens["bear"], sens["bull"]
            if not (b["rent_delta_psf"] <= 0 <= u["rent_delta_psf"] and b["downtime_delta_m"] >= 0 >= u["downtime_delta_m"]
                    and b["exit_cap_delta"] >= 0 >= u["exit_cap_delta"] and b["capex_mult"] >= 1 >= u["capex_mult"]):
                self.err("sensitivity: bear must be the downside (rent <= 0, downtime >= 0, exit cap >= 0, capex >= 1) "
                         "and bull the upside")

    # ---------- building the ora_walk deal ----------
    def single_tenant(self, st: dict) -> bool:
        """Any one building tenant strictly above 50% of the building's lease rent (suite SF x rent; a yard is never
        in that denominator, so it never dilutes the add-on away), or a yard tenant strictly above 50% of all rent
        at close (suites plus yard). A one-suite strategy is single-tenant; a storage conversion has many small
        occupants."""
        if st.get("storage"):
            return False
        rents = [su["sf"] * su.get("rent_psf", 0.0) for su in self.suites(st)]
        total = sum(rents)
        if len(rents) == 1 or (total > 0 and max(rents) / total > SINGLE_TENANT_SHARE):
            return True
        # a yard tenant paying more than half of all rent at close (suites + yard) is a single tenant too (round 8)
        if st.get("yard"):
            y = self.cfg["yards"][st["yard"]]
            yard = y["sf"] * y["rate_psf"]
            return total + yard > 0 and yard / (total + yard) > SINGLE_TENANT_SHARE
        return False

    def environmental(self, st: dict) -> bool:
        """Environmental-heavy use: the site's own use, or an outdoor-storage (IOS) yard."""
        return bool(self.cfg["site"]["environmental_heavy_use"]) or bool(st.get("yard"))

    def overlays(self, st: dict) -> list:
        out = []
        if st.get("yard"):
            y = self.cfg["yards"][st["yard"]]
            out.append(O.yard_overlay(f"yard_{st['yard']}", y, f"yards.{st['yard']} (hbu/overlays.yard_overlay)"))
        if st.get("land_sale"):
            ls = self.cfg["land_sales"][st["land_sale"]]
            out.append(O.land_sale_overlay(f"land_{st['land_sale']}", ls,
                                           f"land_sales.{st['land_sale']} (hbu/overlays.land_sale_overlay)"))
        if st.get("storage"):
            s = self.cfg["storage_profiles"][st["storage"]]
            out.append(O.storage_overlay(f"storage_{st['storage']}", s, self.building_sf(),
                                         f"storage_profiles.{st['storage']} (hbu/overlays.storage_overlay)"))
        return out

    def building_sf(self) -> float:
        return float(self.cfg["site"]["building_sf"])

    def component_deal(self, tag: str, cite: bool = True) -> C.ComponentDeal:
        """The strategy as an ora_walk ComponentDeal. `cite=False` drops the citations (to list departures)."""
        st = self.by_tag(tag)
        b = copy.deepcopy(self.cfg["building"])
        b.update(copy.deepcopy(st.get("building") or {}))
        exit_cap = b.pop("exit_cap", None)
        if exit_cap is None:
            exit_cap = D.EXIT_CAPS.get(self.market or "", D.DEFAULT_EXIT_CAP)
        b["capex"] = b.get("capex", 0.0) + st.get("capex", 0.0)
        if st.get("storage"):   # the conversion is spent at close: day-1 capital in every leg's all-in
            b["capex"] += self.cfg["storage_profiles"][st["storage"]]["conversion_cost"]
        if st.get("yard"):      # yard improvements are spent at close too (never deferred to a later year)
            b["capex"] += self.cfg["yards"][st["yard"]]["capex"]
        comps = []
        for su in self.suites(st):
            su = {k: v for k, v in su.items() if not k.startswith("_")}
            comps.append({**su, "exit_cap": exit_cap})
        site = self.cfg["site"]
        if st.get("land_sale") and b.get("market_land_value") is not None:
            # the basis land credit drops by the sold share of the parcel (Gabriel ruling 2026-12-01)
            sold = self.cfg["land_sales"][st["land_sale"]]["sf"] / site["parcel_sf"]
            b["market_land_value"] = b["market_land_value"] * (1 - sold)
        if st.get("yard"):      # a Phase II on today's site says nothing about a future outdoor-storage use: the
            b["clean_phase_ii"] = False   # yard's environmental add-on always applies (Gabriel ruling 2026-12-02)
        spec = {**b, "name": f"{self.cfg['deal']['id']} {tag}", "components": comps, "ask_price": self.ask,
                "market": self.cfg["deal"]["market"], "single_tenant": self.single_tenant(st),
                "environmental_heavy_use": self.environmental(st), "land_flood_cleared": site["flood_determination"]["result"] == "clear",
                "overlays": self.overlays(st), "judgment_addons": copy.deepcopy(st.get("judgment_addons") or {})}
        if st.get("storage") and (b.get("property_tax") or {}).get("profile") != "at_price":
            raise HbuConfigError(f"strategy {tag}: a storage conversion needs an at_price property_tax profile (the "
                                 "conversion's added value cannot yet be carried through the DC / MI profiles)")
        if st.get("storage") and b.get("property_tax"):
            conv = self.cfg["storage_profiles"][st["storage"]]["conversion_cost"]
            spec["property_tax"] = {**b["property_tax"],
                                    "assess_add": b["property_tax"].get("assess_add", 0.0) + conv}
        if not cite:
            spec["cited_overrides"] = {}
        d = C.from_dict(spec, allow_overlays=True)
        if cite:    # ora_walk's cited_overrides: only the labels this deal carries (HBU labels and staleness across
            # strategies are checked here, in _validate_citations)
            live = set(C.departure_labels(d))
            d = replace(d, cited_overrides={k: v for k, v in (b.get("cited_overrides") or {}).items() if k in live})
        return d

    def land_gate(self, st: dict):
        """None when the strategy's land levers may govern; else the reason the walk is sensitivity only."""
        if not (st.get("yard") or st.get("land_sale")):
            return None
        site = self.cfg["site"]
        missing = []
        if not site["survey_or_site_plan"]:
            missing.append("survey or site plan showing separable acreage (Component Lens (f))")
        if site["flood_determination"]["result"] != "clear":
            missing.append("a FEMA / flood determination clearing the excess land (Gate 5 / Ruling 4; result "
                           f"{site['flood_determination']['result']!r})")
        if st.get("land_sale") and self.cfg["land_sales"][st["land_sale"]]["comp_count"] < D.LAND_COMP_MIN:
            missing.append(f"{D.LAND_COMP_MIN}+ executed land comps behind the sale price")
        return f"{LAND_LEVER_NOTE}: missing {'; '.join(missing)}" if missing else None

    def replace_gate(self, st: dict):
        """None when the strategy may replace the doctrine walk; else what is missing (zoning letter, rent support,
        land evidence)."""
        ev = st.get("evidence") or {}
        missing = [k.replace("_", " ") for k in ("zoning_letter", "rent_support") if not _src(ev.get(k))]
        lg = self.land_gate(st)
        if lg:
            missing.append(lg)
        return "; ".join(missing) or None


def _departure_value(cd, label: str):
    """The input value behind an ora_walk departure label (component field, deal field, nested tax or overlay)."""
    head, _, rest = label.partition(".")
    comps = {c.name: c for c in cd.components}
    if head in comps and rest:
        return getattr(comps[head], rest)
    if head in ("property_tax", "entity_tax") and rest:
        return (getattr(cd, head) or {}).get(rest)
    if head == "overlay":
        name, _, key = rest.rpartition(".")
        return next((o.get(key) for o in cd.overlays if o["name"] == name), None)
    return getattr(cd, label, None)


def load(path: str) -> Deal:
    with open(path, encoding="utf-8") as fh:
        cfg = json.load(fh, parse_constant=lambda c: (_ for _ in ()).throw(HbuConfigError(f"{c} is not a number")))
    return Deal(cfg)
