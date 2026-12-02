"""HBU strategy engine tests (stdlib unittest; synthetic deal and synthetic RCT table only; no network, no Excel).

Run: python acquisition-underwriting/scripts/hbu/test_hbu.py
"""
import copy
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
sys.path.insert(0, SCRIPTS)

from openpyxl import load_workbook  # noqa: E402

from ora_walk import components as C  # noqa: E402
from ora_walk import doctrine as D  # noqa: E402
from ora_walk import rct_table  # noqa: E402
from hbu import charts, config, engine, layout, summary, tieout  # noqa: E402
from hbu.__main__ import inside_git, main as cli  # noqa: E402

with open(os.path.join(SCRIPTS, "fixtures", "rct-table.synthetic.json"), encoding="utf-8") as _fh:
    SYN = json.load(_fh)
with open(os.path.join(HERE, "examples", "synthetic_deal.json"), encoding="utf-8") as _fh:
    BASE = json.load(_fh)


def setUpModule():
    rct_table.use(SYN)


def tearDownModule():
    rct_table.use(None)


def cfg(**patch):
    c = copy.deepcopy(BASE)
    for path, v in patch.items():
        node = c
        keys = path.split("__")
        for k in keys[:-1]:
            node = node[int(k)] if isinstance(node, list) else node[k]
        last = keys[-1]
        if v is DEL:
            del node[last]
        elif isinstance(node, list):
            node[int(last)] = v
        else:
            node[last] = v
    return c


DEL = object()


def default_ramp(c):
    """A storage ramp at its default (stabilized by Year 3) is no departure: drop the example's citation."""
    c = copy.deepcopy(c)
    c["building"]["cited_overrides"].pop("overlay.storage_main.first_full_year", None)
    return c


def deal(c=None):
    return config.Deal(copy.deepcopy(c or BASE))


def with_evidence(c):
    c = copy.deepcopy(c)
    c["site"]["flood_determination"] = {"result": "clear", "source": "synthetic FEMA LOMA"}
    return c


_RUN = {}


def run(c=None):
    key = json.dumps(c or BASE, sort_keys=True)
    if key not in _RUN:
        _RUN[key] = engine.run(deal(c))
    return _RUN[key]


def row(res, tag):
    return next(s for s in res["strategies"] if s["tag"] == tag)


class ConfigGuards(unittest.TestCase):
    def bad(self, c, needle):
        with self.assertRaises(config.HbuConfigError) as cm:
            deal(c)
        self.assertIn(needle, str(cm.exception))

    def test_example_loads(self):
        self.assertEqual(deal().doctrine_tag, "S1")

    def test_schema_version(self):
        self.bad(cfg(schema_version=1), "schema_version must be 2")

    def test_derived_fields_refused(self):
        for k in ("land_flood_cleared", "single_tenant", "environmental_heavy_use", "stabilization_year",
                  "judgment_addons", "overlays"):
            self.bad(cfg(**{f"building__{k}": True}), f"building.{k} is derived")

    def test_strategy_building_override_of_derived_refused(self):
        c = cfg()
        c["strategies"][1]["building"] = {"stabilization_year": 2}
        self.bad(c, "cannot be overridden per strategy")

    # --- refute round 2 (Gabriel rulings 2026-12-01) ---
    def test_suite_exit_cap_refused(self):
        self.bad(cfg(suite_sets__MT__1__exit_cap=0.095), "exit_cap is set per strategy")

    def test_storage_defaults_need_citation(self):
        self.bad(cfg(storage_profiles__main__expense_ratio=0.30), "undeclared departure storage.main.expense_ratio")
        self.bad(cfg(storage_profiles__main__other_income_pct=0.08), "undeclared departure storage.main.other_income_pct")
        self.bad(cfg(storage_profiles__main__occupancy=[0.95]), "undeclared departure storage.main.occupancy")
        self.bad(cfg(storage_profiles__main__occupancy=[0.0, 0.86]), "undeclared departure storage.main.occupancy")

    def test_storage_is_noncore_cap_never_below_market(self):
        self.bad(cfg(storage_profiles__main__exit_cap=0.07), "conversion is non-core")
        self.bad(cfg(storage_profiles__main__core=True), "storage_profiles.main.core is not a known input")
        cd = deal().component_deal("S3")
        self.assertFalse(cd.overlays[0]["core"])
        self.assertEqual(cd.capex, BASE["building"]["capex"] + BASE["storage_profiles"]["main"]["conversion_cost"])

    def test_storage_gets_downside(self):
        c = cfg(storage_profiles__main__rate_psf=22.0)
        r = row(run(c), "S3")
        self.assertGreater(r["legs_base"]["irr"], 0)
        self.assertLess(r["legs_downside"]["irr"], r["legs_base"]["irr"])

    def test_new_solver_departures_need_citation(self):
        for lb in ("recoveries", "property_tax.tiers", "property_tax.lag_years"):
            c = cfg()
            del c["building"]["cited_overrides"][lb]
            self.bad(c, lb)

    def test_one_citation_one_value(self):
        c = cfg()
        c["strategies"][1]["suite_overrides"] = {"ti_psf": 7.0}
        c["strategies"][2]["suite_overrides"] = {"ti_psf": 0.0}
        c["building"]["cited_overrides"].update({"MT_A.ti_psf": "s", "MT_B.ti_psf": "s"})
        self.bad(c, "takes different values across strategies")

    def test_land_credit_cut_by_sold_share(self):
        d = deal()
        self.assertEqual(d.component_deal("S1").market_land_value, 600000)
        self.assertAlmostEqual(d.component_deal("S1L").market_land_value, 600000 * (1 - 100000 / 300000))

    def test_land_sale_above_credited_land_needs_citation(self):
        c = cfg()
        del c["building"]["cited_overrides"]["land_sale.excess.price_psf"]
        self.bad(c, "undeclared departure land_sale.excess.price_psf")
        c["land_sales"]["excess"]["price_psf"] = 2.0
        deal(c)

    def test_yard_carries_leasing_commission(self):
        d = deal()
        o = d.overlays(d.by_tag("S2Y"))[0]
        self.assertGreater(o["allin_capital"], 0)
        self.assertGreater(sum(o["capital"]), o["allin_capital"])          # re-leasing LC too

    def test_yard_capex_at_close(self):
        d = deal()
        y = BASE["yards"]["main"]
        self.assertEqual(d.component_deal("S2Y").capex, d.component_deal("S2").capex + y["capex"])
        self.bad(cfg(yards__main__capex_year=10), "yards.main.capex_year is not a known input")

    def test_zero_costs_need_citation(self):
        self.bad(cfg(storage_profiles__main__min_opex=0), "undeclared departure storage.main.min_opex")
        self.bad(cfg(yards__main__opex_psf=0), "undeclared departure yard.main.opex_psf")
        self.bad(cfg(yards__main__capex=0), "undeclared departure yard.main.capex")

    def test_storage_stabilizes_within_one_point(self):
        d = deal(default_ramp(cfg(storage_profiles__main__occupancy=[0.0, 0.43, 0.86, 0.861, 0.862, 0.863, 0.864,
                                                                      0.865, 0.866])))
        self.assertEqual(d.overlays(d.by_tag("S3"))[0]["first_full_year"], 3)

    # --- refute round 4 (Gabriel go 2026-12-02) ---
    def test_later_overlay_stabilization_needs_citation(self):
        # a later yard start pushes the Yield leg to a later, rent-grown year: a cited departure
        self.bad(cfg(yards__main__start_month=97), "overlay.yard_main.first_full_year")
        self.bad(cfg(yards__main__start_month=40, yards__main__free_months=11), "overlay.yard_main.first_full_year")
        c = cfg()
        del c["building"]["cited_overrides"]["overlay.storage_main.first_full_year"]
        self.bad(c, "overlay.storage_main.first_full_year")
        # a slow creep under the ramp line is the same departure (uncited here; a citation is per label, as for
        # every ora_walk departure, and the LOOSER measurement reports its effect)
        c = cfg(storage_profiles__main__occupancy=[0.0, 0.43, 0.84, 0.84, 0.84, 0.84, 0.84, 0.84, 0.84, 0.86])
        del c["building"]["cited_overrides"]["overlay.storage_main.first_full_year"]
        self.bad(c, "overlay.storage_main.first_full_year")
        cd = deal(cfg(storage_profiles__main__occupancy=[0.0, 0.43, 0.84, 0.84, 0.84, 0.84, 0.84, 0.84, 0.84, 0.86]))
        self.assertEqual(cd.overlays(cd.by_tag("S3"))[0]["first_full_year"], 9)

    # --- refute round 7 (Gabriel go 2026-12-02) ---
    # --- refute round 8 (Gabriel go 2026-12-02) ---
    def test_land_sale_needs_land_value(self):
        c = cfg(building__market_land_value=DEL)
        c["building"]["cited_overrides"].pop("land_sale.excess.price_psf")
        self.bad(c, "undeclared departure land_sale.excess.price_psf")
        deal(cfg(building__market_land_value=DEL))          # cited: accepted

    def test_competency_must_be_stated(self):
        self.bad(cfg(building__new_operating_competency=DEL), "new_operating_competency must be true or false")

    def test_storage_occupancy_length_and_reference_year(self):
        self.bad(cfg(storage_profiles__main__occupancy=[0.0, 0.43] + [0.86] * 10), "the model runs 11")
        from hbu import overlays as O
        self.assertEqual(O.STORAGE_REF_YEAR, config.STORAGE_RAMP_MIN_YEAR)
        # the default ramp (stabilized by Year 3) is no departure: its citation would be stale
        c = cfg(storage_profiles__main__occupancy=[0.0, 0.43, 0.86])
        self.bad(c, "overlay.storage_main.first_full_year cites no departure")
        deal(default_ramp(c))

    def test_in_place_lease_fields_refused(self):
        for k, v in (("lease_expiry_month", 84), ("in_place_rent_monthly", 10000.0), ("in_place_bump", 0.03),
                     ("first_bump_month", 13)):
            c = cfg()
            c["strategies"][1]["suite_overrides"] = {k: v}
            self.bad(c, "describe an in-place lease")

    def test_yard_keeps_environmental_addon(self):
        c = with_evidence(cfg(building__clean_phase_ii=True))
        self.assertFalse(deal(c).component_deal("S2Y").clean_phase_ii)
        self.assertTrue(deal(c).component_deal("S2").clean_phase_ii)
        r = row(run(c), "S2Y")
        self.assertIn(D.ENVIRONMENTAL_PREMIUM, [v for _, v in r["irr_floor_addons"]])

    def test_storage_size_and_occupancy_caps(self):
        self.bad(cfg(storage_profiles__main__nrsf=120000), "exceeds the building")
        self.bad(cfg(storage_profiles__main__occupancy=[0.0, 0.46, 0.92]),
                 "undeclared departure storage.main.stabilized_occupancy")

    def test_storage_needs_at_price_tax(self):
        c = cfg(building__state="MI", building__close_date="2026-12-15",
                building__property_tax={"profile": "MI", "rate": 0.03, "current_base": 1e6, "assessor_value": 2e6})
        self.bad(c, "needs an at_price property_tax profile")

    def test_storage_ramp_line(self):
        self.bad(cfg(storage_profiles__main__occupancy=[0.0, 0.85, 0.855, 0.86]), "Year(s) [2]")
        deal(default_ramp(cfg(storage_profiles__main__occupancy=[0.0, 0.43, 0.86])))
        self.bad(cfg(yards__main__lc_pct=0.03), "undeclared departure yard.main.lc_pct")
        self.bad(cfg(yards__main__lease_term_m=120), "undeclared departure yard.main.lease_term_m")

    def test_strategy_cannot_lower_shared_facts(self):
        for k, v in (("capex", 0), ("insurance_psf", 0.1), ("market_land_value", 9e6), ("property_tax", {})):
            c = cfg()
            c["strategies"][1]["building"] = {k: v}
            self.bad(c, f"building.{k} cannot be overridden per strategy")
        c = cfg()
        c["strategies"][1]["building"] = {"credit_loss": 0.005}
        self.bad(c, "credit_loss")                                   # measured departure: needs a citation
        c["building"]["cited_overrides"]["credit_loss"] = "synthetic: tenant credit review"
        deal(c)

    def test_property_tax_required(self):
        self.bad(cfg(building__property_tax=DEL), "building.property_tax is required")

    def test_aftertax_and_parcel_required(self):
        self.bad(cfg(aftertax=DEL), "aftertax is required")
        self.bad(cfg(aftertax__sources__cg_rate=""), "aftertax.sources.cg_rate")
        self.bad(cfg(site__parcel_sf=DEL), "site.parcel_sf is required")
        self.bad(cfg(land_sales__excess__sf=300000), "below site.parcel_sf")

    def test_overlay_input_needs_source(self):
        self.bad(cfg(yards__main__sources__vacancy=""), "yards.main.sources.vacancy is required")

    def test_overlay_input_required(self):
        self.bad(cfg(land_sales__excess__comp_count=DEL), "land_sales.excess.comp_count is required")

    def test_looser_yard_vacancy_needs_citation(self):
        self.bad(cfg(yards__main__vacancy=0.05), "undeclared departure yard.main.vacancy")
        c = cfg(yards__main__vacancy=0.05)
        c["building"]["cited_overrides"]["yard.main.vacancy"] = "synthetic: 5% per IOS broker"
        deal(c)

    def test_looser_storage_growth_needs_citation(self):
        c = cfg()
        del c["building"]["cited_overrides"]["storage.main.rate_growth"]
        self.bad(c, "undeclared departure storage.main.rate_growth")

    def test_land_sale_year_one_is_a_departure(self):
        self.bad(cfg(land_sales__excess__year=1), "undeclared departure land_sale.excess.year")

    def test_yard_start_before_lease_up_is_a_departure(self):
        self.bad(cfg(yards__main__start_month=6), "undeclared departure yard.main.start_month")

    def test_exit_cap_below_market_needs_citation(self):
        self.bad(cfg(building__exit_cap=0.07), "undeclared departure building.exit_cap")
        c = cfg()
        c["strategies"][1]["building"] = {"exit_cap": 0.07}
        self.bad(c, "undeclared departure strategy.S2.building.exit_cap")

    def test_stale_citation_refused(self):
        c = cfg()
        c["building"]["cited_overrides"]["MT_A.ti_psf"] = "nothing departs"
        self.bad(c, "cites no departure")

    def test_ora_walk_citation_gate_applies(self):
        c = cfg()
        del c["building"]["cited_overrides"]["ST.lease_term_m"]
        self.bad(c, "undeclared departures from doctrine defaults: ['ST.lease_term_m']")

    def test_ora_walk_looser_suite_input_needs_citation(self):
        c = cfg(suite_sets__MT__0__ti_psf=4.0)
        self.bad(c, "MT_A.ti_psf")

    def test_yard_cap_below_market_refused(self):
        self.bad(cfg(yards__main__exit_cap=0.07), "a non-core cap is never below it")

    def test_satellite_required_outside_tertiary(self):
        self.bad(cfg(building__satellite=DEL), "building.satellite must be true or false")
        deal(cfg(building__satellite=DEL, deal__market="Des Moines IA"))   # tertiary: derived by ora_walk

    def test_site_flags_required(self):
        self.bad(cfg(site__environmental_heavy_use=DEL), "site.environmental_heavy_use")
        self.bad(cfg(site__flood_determination={"result": "clear", "source": None}), "flood_determination.source")
        self.bad(cfg(site__flood_determination={"result": "yes", "source": "x"}), "flood_determination must be")
        self.bad(cfg(site__fema_determined=True), "fema_determined is replaced")
        self.bad(cfg(site__separable_sf=DEL), "separable_sf")

    def test_suites_must_sum_to_building(self):
        self.bad(cfg(suite_sets__MT__0__sf=25000), "not the building's")

    def test_levers_must_fit_separable_land(self):
        c = cfg(site__separable_sf=150000)
        c["strategies"].append({"tag": "S2YL", "name": "both levers", "suites": "MT", "capex": 350000, "yard": "main",
                                "land_sale": "excess"})
        self.bad(c, "above the separable")

    def test_doctrine_strategy_rules(self):
        c = cfg()
        c["strategies"][1]["doctrine"] = True
        self.bad(c, "exactly one strategy must be marked doctrine")
        self.bad(cfg(strategies__0__suites="MT"), "single-tenant lease (one suite)")

    def test_storage_occupancy_must_not_fall(self):
        self.bad(cfg(storage_profiles__main__occupancy=[0.5, 0.4, 0.86]), "must not fall")

    def test_sensitivity_direction(self):
        self.bad(cfg(sensitivity__bear__rent_delta_psf=0.5), "bear must be the downside")

    def test_nonfinite_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "d.json")
            with open(p, "w") as fh:
                fh.write(json.dumps(BASE).replace('"ask_price": 4200000', '"ask_price": NaN'))
            with self.assertRaises(config.HbuConfigError):
                config.load(p)


class Derivation(unittest.TestCase):
    def test_single_tenant(self):
        d = deal()
        self.assertTrue(d.single_tenant(d.by_tag("S1")))
        self.assertFalse(d.single_tenant(d.by_tag("S2")))           # exactly 50/50 never triggers
        self.assertFalse(d.single_tenant(d.by_tag("S3")))
        d2 = deal(cfg(suite_sets__MT__0__rent_psf=7.0))
        self.assertTrue(d2.single_tenant(d2.by_tag("S2")))          # 51% of rent
        self.assertTrue(d2.single_tenant(d2.by_tag("S2Y")))         # a yard never dilutes the add-on away
        # round 8: a yard tenant paying more than half of all rent at close is a single tenant too
        suites = sum(su["sf"] * su["rent_psf"] for su in d.suites(d.by_tag("S2")))
        d3 = deal(cfg(yards__main__rate_psf=1.1 * suites / BASE["yards"]["main"]["sf"]))
        self.assertFalse(d3.single_tenant(d3.by_tag("S2")))
        self.assertTrue(d3.single_tenant(d3.by_tag("S2Y")))
        self.assertFalse(d.single_tenant(d.by_tag("S2Y")))          # the example yard is a minority of rent

    def test_environmental_from_yard(self):
        d = deal()
        self.assertFalse(d.environmental(d.by_tag("S2")))
        self.assertTrue(d.environmental(d.by_tag("S2Y")))

    def test_floors_and_addons(self):
        res = run()
        base = max(D.IRR_FLOOR_MIN, 0.045 + D.IRR_FLOOR_UST_SPREAD)
        want = {"S1": 0.02, "S2": 0.01, "S2Y": 0.015, "S1L": 0.02, "S3": 0.015}
        for tag, add in want.items():
            self.assertAlmostEqual(row(res, tag)["irr_floor"], base + add, places=12, msg=tag)

    def test_tertiary_from_market_not_override(self):
        c = cfg(deal__market="Des Moines IA", building__satellite=False)
        self.assertAlmostEqual(row(run(c), "S2")["irr_floor"], row(run(), "S2")["irr_floor"] + D.TERTIARY_MARKET_PREMIUM,
                               places=12)

    def test_one_fema_flag_feeds_basis_and_lever(self):
        no, yes = deal(), deal(with_evidence(BASE))
        self.assertFalse(no.component_deal("S1").land_flood_cleared)
        self.assertTrue(yes.component_deal("S1").land_flood_cleared)
        self.assertGreater(row(run(with_evidence(BASE)), "S1")["legs_base"]["basis"], row(run(), "S1")["legs_base"]["basis"])

    def test_storage_adds_assessed_value(self):
        cd = deal().component_deal("S3")
        self.assertEqual(cd.property_tax["assess_add"], BASE["storage_profiles"]["main"]["conversion_cost"])
        self.assertEqual(cd.components, [])
        self.assertEqual(cd.sf, BASE["site"]["building_sf"])


class Gates(unittest.TestCase):
    def test_land_levers_withheld_without_fema(self):
        res = run()
        for tag in ("S2Y", "S1L"):
            r = row(res, tag)
            self.assertEqual(r["status"], engine.SENSITIVITY)
            self.assertIsNone(r["governing"])
            self.assertIn("Ruling 4", r["reason"])
            self.assertFalse(r["eligible"])

    def test_land_levers_govern_with_evidence(self):
        res = run(with_evidence(BASE))
        for tag in ("S2Y", "S1L"):
            self.assertEqual(row(res, tag)["status"], engine.GOVERNING)
            self.assertEqual(row(res, tag)["governing"], row(res, tag)["binding"])

    def test_sfha_determination_never_clears(self):
        c = copy.deepcopy(BASE)
        c["site"]["flood_determination"] = {"result": "sfha", "source": "synthetic FIRM panel: excess land in Zone AE"}
        d = deal(c)
        self.assertFalse(d.component_deal("S1").land_flood_cleared)
        r = row(run(c), "S2Y")
        self.assertEqual(r["status"], engine.SENSITIVITY)
        self.assertIn("'sfha'", r["reason"])

    def test_land_sale_needs_three_comps(self):
        c = with_evidence(cfg(land_sales__excess__comp_count=2))
        r = row(run(c), "S1L")
        self.assertEqual(r["status"], engine.SENSITIVITY)
        self.assertIn("land comps", r["reason"])

    def test_land_lever_needs_survey(self):
        c = with_evidence(cfg(site__survey_or_site_plan=False, site__separable_sf=DEL, site__survey_source=None))
        self.assertIn("survey", row(run(c), "S2Y")["reason"])

    def test_governing_is_min_of_legs(self):
        for r in run()["strategies"]:
            self.assertEqual(r["base_walk"], min(r["legs_base"].values()))
            self.assertEqual(r["downside_walk"], min(r["legs_downside"].values()))
            self.assertEqual(r["binding"], min(r["base_walk"], r["downside_walk"]))

    def test_storage_downside_opex_on_downside_collections(self):
        c = cfg(storage_profiles__main__rate_psf=40.0)
        cd = deal(c).component_deal("S3")
        o = cd.overlays[0]
        sp = c["storage_profiles"]["main"]
        self.assertEqual(o["opex_ratio"], sp["expense_ratio"])
        for down in (False, True):
            ov = C._overlay_case(o, down)
            for t in range(D.HOLD_YEARS + 1):
                floor = sp["min_opex"] * (1 + sp["opex_growth"]) ** t
                self.assertAlmostEqual(ov["opex"][t], max(sp["expense_ratio"] * ov["collected"][t], floor), places=6)
        base, down = C._overlay_case(o, False), C._overlay_case(o, True)
        self.assertLess(down["opex"][5], base["opex"][5])           # Downside cost follows Downside collections
        r = row(run(c), "S3")
        self.assertGreater(r["legs_downside"]["yield"], 0)          # storage can now carry a Downside walk

    def test_noncore_overlay_gets_downside(self):
        r = row(run(), "S2Y")
        self.assertLess(r["legs_downside"]["irr"], r["legs_base"]["irr"])
        self.assertNotIn("COMPONENT LENS: no non-core component — Downside equals Base", r["flags"])

    def test_replace_gate_needs_zoning_letter(self):
        r = row(run(), "S3")
        self.assertFalse(r["eligible"])
        self.assertIn("zoning letter", r["replace_gap"])

    def test_recommendation_and_bridge_skip_sensitivities(self):
        res = run()
        self.assertEqual(res["recommended"], "S2")
        self.assertEqual(res["bridge"], ["S1", "S2"])
        self.assertIn("S2Y", res["bridge_excluded"])

    def test_bridge_uses_lever_once_evidenced(self):
        res = run(with_evidence(BASE))
        self.assertEqual(res["bridge"][0], "S1")
        self.assertEqual(res["bridge"][-1], res["recommended"])
        best = max((r for r in res["strategies"] if r["eligible"]), key=lambda r: r["governing"])
        self.assertEqual(res["recommended"], best["tag"])

    def test_rct_missing_withholds_every_walk(self):
        rct_table.use(None)
        old = os.environ.pop("ORA_RCT_TABLE", None)
        try:
            with unittest.mock.patch.object(rct_table, "DEFAULT_PATHS", ()):
                res = engine.run(deal())
        finally:
            rct_table.use(SYN)
            if old is not None:
                os.environ["ORA_RCT_TABLE"] = old
        self.assertFalse(res["complete"])
        self.assertIsNone(res["recommended"])
        for r in res["strategies"]:
            self.assertEqual(r["status"], engine.NO_WALK)
            self.assertIsNone(r["governing"])
            self.assertIsNone(r["legs_base"])

    def test_sensitivities_bracket_binding(self):
        for r in run()["strategies"]:
            self.assertLessEqual(r["bear"], r["binding"] + 0.5, r["tag"])
            self.assertGreaterEqual(r["bull"], r["binding"] - 0.5, r["tag"])


class Layout(unittest.TestCase):
    def test_example_passes(self):
        self.assertEqual(layout.breaches(deal()), [])

    def breach(self, c, needle):
        self.assertTrue(any(needle in b for b in layout.breaches(deal(c))), layout.breaches(deal(c)))

    def test_suite_rules(self):
        self.breach(cfg(layout__options__0__suites__0__restroom=False), "no restroom")
        self.breach(cfg(layout__options__0__suites__0__office_sf=0), "no office")
        self.breach(cfg(layout__options__0__suites__0__docks=1), "SF per dock")
        self.breach(cfg(layout__options__0__suites__0__office_sf=9000), "office share")
        self.breach(cfg(layout__options__0__suites__0__user_type="lab"), "user_type")

    def test_budget_carried(self):
        self.breach(cfg(layout__options__0__budget_items=["docks"]), "does not carry 'restrooms'")
        self.breach(cfg(strategies__1__capex=0), "carries no capex demise budget")

    def test_coverage(self):
        self.breach(cfg(layout__options=[]), "no layout option matches")
        self.breach(cfg(layout__options__0__strategy="S1"), "does not match strategy S1")
        self.breach(cfg(layout__building__length_ft=250), "within 2%")

    def test_cli_prices_nothing_on_breach(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "d.json")
            with open(p, "w") as fh:
                json.dump(cfg(layout__options__0__suites__0__restroom=False), fh)
            self.assertEqual(cli(["run", "--deal", p, "--out", os.path.join(tmp, "o")]), 1)
            self.assertFalse(os.path.exists(os.path.join(tmp, "o", "results.json")))

    def test_tieout_fails_on_layout_breach(self):
        # round 7: a tie-out never passes while a layout breach stands
        with tempfile.TemporaryDirectory() as tmp:
            good, bad = os.path.join(tmp, "g.json"), os.path.join(tmp, "b.json")
            _jdump(BASE, good)
            _jdump(cfg(layout__options__0__suites__0__restroom=False), bad)
            out = os.path.join(tmp, "o")
            self.assertEqual(cli(["run", "--deal", good, "--out", out]), 0)
            self.assertEqual(cli(["tieout", "--deal", bad, "--out", out]), 1)


class Evaluator(unittest.TestCase):
    def ws(self, cells):
        from openpyxl import Workbook
        ws = Workbook().active
        for k, v in cells.items():
            ws[k] = v
        return ws

    def test_formulas(self):
        ws = self.ws({"A1": 3, "A2": 5, "A3": 2, "B1": "=MIN(A1,A2,A3)", "B2": "=SUM(A1:A3)-A3*2", "B3": "=(A1+A2)/-A3",
                      "B4": "=B1+B2"})
        self.assertEqual(tieout.evaluate(ws, "B1"), 2)
        self.assertEqual(tieout.evaluate(ws, "B2"), 6)
        self.assertEqual(tieout.evaluate(ws, "B3"), -4)
        self.assertEqual(tieout.evaluate(ws, "B4"), 8)

    def test_errors(self):
        ws = self.ws({"A1": "text", "B1": "=A1+1", "C1": "=C2", "C2": "=C1", "D1": "=MIN(A1"})
        for ref in ("B1", "C1", "D1"):
            with self.assertRaises(tieout.FormulaError):
                tieout.evaluate(ws, ref)


def _jload(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def _jdump(obj, p):
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(obj, fh)


class TieOutChain(unittest.TestCase):
    """Builds the workbook and charts once, then proves the tie-out PASSes on it and FAILs on each tampering."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.deal = deal()
        cls.res = engine.run(cls.deal)
        cls.wb = os.path.join(cls.tmp, "hbu_summary.xlsx")
        summary.write(cls.res, cls.wb)
        cls.charts = os.path.join(cls.tmp, "charts")
        charts.write(cls.res, cls.charts)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def tamper(self, fn=None, chart_fn=None):
        d = tempfile.mkdtemp(dir=self.tmp)
        wb, ch = os.path.join(d, "w.xlsx"), os.path.join(d, "charts")
        shutil.copy(self.wb, wb)
        shutil.copytree(self.charts, ch)
        if fn:
            book = load_workbook(wb)
            fn(book[summary.SHEET])
            book.save(wb)
        if chart_fn:
            chart_fn(ch)
        return tieout.tieout(self.deal, wb, ch)

    def assertFails(self, t, needle):
        self.assertTrue(t.fails, "tampering went undetected")
        self.assertTrue(any(needle in f for f in t.fails), t.fails)

    def r(self, tag):
        return summary.layout(self.res)["rows"][tag]

    def test_clean_chain_passes(self):
        t = tieout.tieout(self.deal, self.wb, self.charts)
        self.assertEqual(t.fails, [])
        self.assertGreater(t.checks, 150)

    def test_leg_value(self):
        r = self.r("S2")
        self.assertFails(self.tamper(lambda ws: ws.__setitem__(f"F{r}", ws[f"F{r}"].value + 1000)), "S2 base irr leg")

    def test_walk_formula_drops_a_leg(self):
        r = self.r("S1")
        self.assertFails(self.tamper(lambda ws: ws.__setitem__(f"G{r}", f"=MIN(D{r},E{r})")), "formula")

    def test_governing_on_sensitivity_row(self):
        r = self.r("S2Y")
        self.assertFails(self.tamper(lambda ws: ws.__setitem__(f"M{r}", f"=L{r}")), "without its evidence")

    def test_governing_hardcoded(self):
        r = self.r("S2")
        self.assertFails(self.tamper(lambda ws: ws.__setitem__(f"M{r}", 2_500_000)), "governing cell")

    def test_floor_cell(self):
        r = self.r("S1")
        self.assertFails(self.tamper(lambda ws: ws.__setitem__(f"C{r}", 0.11)), "IRR floor")

    def test_status_text(self):
        r = self.r("S1L")
        self.assertFails(self.tamper(lambda ws: ws.__setitem__(f"N{r}", engine.GOVERNING)), "status")

    def test_bridge_reads_sensitivity(self):
        lay = summary.layout(self.res)
        r = lay["bridge_first"] + 1
        y = self.r("S2Y")
        self.assertFails(self.tamper(lambda ws: ws.__setitem__(f"B{r}", f"=M{y}-M{self.r('S1')}")), "bridge row")

    def test_bridge_end_hardcoded(self):
        lay = summary.layout(self.res)
        end = lay["bridge_first"] + len(summary.bridge_rows(self.res)) - 1
        self.assertFails(self.tamper(lambda ws: ws.__setitem__(f"B{end}", 9_999_999)), "bridge")

    def test_row_deleted(self):
        self.assertFails(self.tamper(lambda ws: ws.delete_rows(self.r("S2"))), "strategy rows")

    def test_bear_value(self):
        r = self.r("S1")
        self.assertFails(self.tamper(lambda ws: ws.__setitem__(f"P{r}", 1.0)), "bear walk")

    def test_chart_value(self):
        def f(ch):
            p = os.path.join(ch, "chart_data.json")
            data = _jload(p)
            data["walk_by_strategy"][0]["value"] += 50_000
            _jdump(data, p)
        self.assertFails(self.tamper(chart_fn=f), "chart walk S1")

    def test_chart_counts_sensitivity_as_value(self):
        def f(ch):
            p = os.path.join(ch, "chart_data.json")
            data = _jload(p)
            for w in data["walk_by_strategy"]:
                if w["tag"] == "S2Y":
                    w["value"], w["sensitivity"] = w["sensitivity"], None
            _jdump(data, p)
        self.assertFails(self.tamper(chart_fn=f), "S2Y")

    def test_svg_not_from_data(self):
        def f(ch):
            p = os.path.join(ch, "value_bridge.svg")
            with open(p, encoding="utf-8") as fh:
                s = fh.read().replace('data-hash="', 'data-hash="0')
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(s)
        self.assertFails(self.tamper(chart_fn=f), "value_bridge.svg")

    def test_stray_cell_anywhere(self):
        self.assertFails(self.tamper(lambda ws: ws.__setitem__("V7", "S2Y walk USD 9,999,999 (value)")), "differ")
        self.assertFails(self.tamper(lambda ws: ws.__setitem__("A2", "Downside not applied")), "differ")
        self.assertFails(self.tamper(lambda ws: ws.__setitem__(f"B{self.r('S2')}", "Renamed")), "differ")

    def test_display_tampering(self):
        def fmt(ws):
            ws[f"M{self.r('S2')}"].number_format = '"9,999,999"'
        self.assertFails(self.tamper(fmt), "formatted differently")

        def hide(ws):
            ws.row_dimensions[self.r("S1")].hidden = True
        self.assertFails(self.tamper(hide), "hidden rows")

        def hide_sheet(ws):
            ws.parent[summary.FLAGS_SHEET].sheet_state = "hidden"
        self.assertFails(self.tamper(hide_sheet), "is hidden")

        def white(ws):
            from openpyxl.styles import Font
            ws[f"O{self.r('S2Y')}"].font = Font(color="FFFFFFFF")
        self.assertFails(self.tamper(white), "formatted differently")

    def test_display_tampering_round3(self):
        r = self.r("S2")

        def width(ws):
            ws.column_dimensions["M"].width = 0.01      # width 0 is never written to the file
        self.assertFails(self.tamper(width), "column widths")

        def height(ws):
            ws.row_dimensions[r].height = 0.1
        self.assertFails(self.tamper(height), "row heights")

        def font_name(ws):
            from openpyxl.styles import Font
            ws[f"M{r}"].font = Font(name="Wingdings")
        self.assertFails(self.tamper(font_name), "formatted differently")

        def indent(ws):
            from openpyxl.styles import Alignment
            ws[f"M{r}"].alignment = Alignment(indent=200)
        self.assertFails(self.tamper(indent), "formatted differently")

        def comment(ws):
            from openpyxl.comments import Comment
            ws[f"M{r}"].comment = Comment("walk is really 9,999,999", "x")
        self.assertFails(self.tamper(comment), "")

        def zeros(ws):
            ws.sheet_view.showZeros = False
        self.assertFails(self.tamper(zeros), "sheet view")

        def name(ws):
            from openpyxl.workbook.defined_name import DefinedName
            ws.parent.defined_names["Walk"] = DefinedName("Walk", attr_text=f"HBU_Summary!$M${r}")
        self.assertFails(self.tamper(name), "defines names")

    def test_display_tampering_round4(self):
        r = self.r("S2")
        from openpyxl.styles import Font
        from openpyxl.styles.colors import Color

        def theme_white(ws):
            ws[f"M{r}"].font = Font(color=Color(theme=0))
        self.assertFails(self.tamper(theme_white), "formatted differently")

        def tint_white(ws):
            ws[f"M{r}"].font = Font(color=Color(theme=1, tint=1.0))
        self.assertFails(self.tamper(tint_white), "formatted differently")

    def test_edited_theme_part(self):
        import zipfile
        d = tempfile.mkdtemp(dir=self.tmp)
        wb, ch = os.path.join(d, "w.xlsx"), os.path.join(d, "charts")
        shutil.copytree(self.charts, ch)
        with zipfile.ZipFile(self.wb) as z:
            parts = {n: z.read(n) for n in z.namelist()}
        theme = parts["xl/theme/theme1.xml"].decode()
        self.assertIn("<a:dk1>", theme)
        head, _, tail = theme.partition("<a:dk1>")
        body, _, rest = tail.partition("</a:dk1>")
        parts["xl/theme/theme1.xml"] = (head + '<a:dk1><a:srgbClr val="FFFFFF"/></a:dk1>' + rest).encode()
        with zipfile.ZipFile(wb, "w", zipfile.ZIP_DEFLATED) as z:
            for n, b in parts.items():
                z.writestr(n, b)
        self.assertFails(tieout.tieout(self.deal, wb, ch), "edited after the engine wrote them")

    def test_any_resave_fails(self):
        # a workbook re-saved by another writer is no longer the engine's, even with no visible change
        self.assertFails(self.tamper(lambda ws: None), "edited after the engine wrote them")

    def test_duplicate_part_refused(self):
        import zipfile
        d = tempfile.mkdtemp(dir=self.tmp)
        wb, ch = os.path.join(d, "w.xlsx"), os.path.join(d, "charts")
        shutil.copytree(self.charts, ch)
        with zipfile.ZipFile(self.wb) as z:
            parts = [(n, z.read(n)) for n in z.namelist()]
        with zipfile.ZipFile(wb, "w", zipfile.ZIP_DEFLATED) as z:
            for n, b in parts:
                if n == "xl/worksheets/sheet1.xml":
                    z.writestr(n, b.replace(b"</sheetData>", b"<row r='999'/></sheetData>"))
                z.writestr(n, b)
        self.assertFails(tieout.tieout(self.deal, wb, ch), "repeats a part name")

    def test_core_metadata_tamper(self):
        import zipfile
        d = tempfile.mkdtemp(dir=self.tmp)
        wb, ch = os.path.join(d, "w.xlsx"), os.path.join(d, "charts")
        shutil.copytree(self.charts, ch)
        with zipfile.ZipFile(self.wb) as z:
            parts = {n: z.read(n) for n in z.namelist()}
        core = parts["docProps/core.xml"].decode()
        parts["docProps/core.xml"] = core.replace("</cp:coreProperties>",
                                                  "<cp:keywords>IC APPROVED</cp:keywords></cp:coreProperties>").encode()
        with zipfile.ZipFile(wb, "w", zipfile.ZIP_DEFLATED) as z:
            for n, b in parts.items():
                z.writestr(n, b)
        self.assertFails(tieout.tieout(self.deal, wb, ch), "edited after the engine wrote them")

    def test_zero_leg_is_rechecked(self):
        # a leg reported as 0 must fail its floor at USD 2; S1's Base IRR leg clears far above it
        cd = self.deal.component_deal("S1")
        resw = next(s for s in self.res["strategies"] if s["tag"] == "S1")
        t = tieout.TieOut()
        tieout._verify_leg(t, cd, resw, "base", "irr", 0.0, "S1 base irr")
        self.assertTrue(any("reported 0" in f for f in t.fails), t.fails)

    def test_image_over_a_cell(self):
        import zipfile
        d = tempfile.mkdtemp(dir=self.tmp)
        wb, ch = os.path.join(d, "w.xlsx"), os.path.join(d, "charts")
        shutil.copy(self.wb, wb)
        shutil.copytree(self.charts, ch)
        with zipfile.ZipFile(wb, "a") as z:
            z.writestr("xl/media/image1.png", b"\x89PNG fake")
            z.writestr("xl/drawings/drawing1.xml", "<xdr:wsDr/>")
        self.assertFails(tieout.tieout(self.deal, wb, ch), "workbook parts differ")

    def test_cached_value_must_match_formula(self):
        import zipfile
        d = tempfile.mkdtemp(dir=self.tmp)
        wb, ch = os.path.join(d, "w.xlsx"), os.path.join(d, "charts")
        shutil.copy(self.wb, wb)
        shutil.copytree(self.charts, ch)
        r = self.r("S2")
        with zipfile.ZipFile(wb) as z:
            parts = {n: z.read(n) for n in z.namelist()}
        sheet = parts["xl/worksheets/sheet1.xml"].decode()
        old = f'<c r="M{r}"><f>L{r}</f><v></v></c>'
        self.assertIn(old, sheet)
        parts["xl/worksheets/sheet1.xml"] = sheet.replace(old, f'<c r="M{r}"><f>L{r}</f><v>9999999</v></c>').encode()
        with zipfile.ZipFile(wb, "w") as z:
            for n, b in parts.items():
                z.writestr(n, b)
        self.assertFails(tieout.tieout(self.deal, wb, ch), "caches")

    def test_flags_sheet_edited_or_removed(self):
        def drop(ws):
            del ws.parent[summary.FLAGS_SHEET]
        self.assertFails(self.tamper(drop), "sheets")

        def strip(ws):
            fl = ws.parent[summary.FLAGS_SHEET]
            fl.delete_rows(2, fl.max_row)
        self.assertFails(self.tamper(strip), "differ")

    def test_svg_drawing_edited(self):
        def f(ch):
            p = os.path.join(ch, "walk_by_strategy.svg")
            with open(p, encoding="utf-8") as fh:
                s = fh.read().replace(" (sensitivity only)", "").replace('url(#hatch)', '#1f4e79')
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(s)
        self.assertFails(self.tamper(chart_fn=f), "walk_by_strategy.svg differs")

    def test_bridge_never_reads_unevidenced_strategy(self):
        c = cfg(summary__bridge_path=["S3", "S2"])
        res = run(c)
        self.assertNotIn("S3", res["bridge"])
        self.assertIn("S3", res["bridge_excluded"])

    def test_missing_workbook_sheet_is_not_a_pass(self):
        from openpyxl import Workbook
        p = os.path.join(self.tmp, "empty.xlsx")
        Workbook().save(p)
        t = tieout.tieout(self.deal, p, self.charts)
        self.assertTrue(t.fails)

    def test_no_walk_rows_must_be_blank(self):
        rct_table.use(None)
        try:
            with unittest.mock.patch.object(rct_table, "DEFAULT_PATHS", ()), \
                 unittest.mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("ORA_RCT_TABLE", None)
                res = engine.run(self.deal)
                d = tempfile.mkdtemp(dir=self.tmp)
                wb, ch = os.path.join(d, "w.xlsx"), os.path.join(d, "charts")
                summary.write(res, wb)
                charts.write(res, ch)
                self.assertEqual(tieout.tieout(self.deal, wb, ch).fails, [])
                book = load_workbook(wb)
                book[summary.SHEET][f"D{self.r('S1')}"] = 1_000_000
                book.save(wb)
                self.assertTrue(tieout.tieout(self.deal, wb, ch).fails)
        finally:
            rct_table.use(SYN)


class Cli(unittest.TestCase):
    def test_refuses_output_inside_git(self):
        self.assertTrue(inside_git(HERE))
        self.assertEqual(cli(["run", "--deal", os.path.join(HERE, "examples", "synthetic_deal.json"),
                              "--out", os.path.join(HERE, "out")]), 1)
        self.assertFalse(os.path.exists(os.path.join(HERE, "out")))

    def test_run_then_tieout(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "o")
            p = os.path.join(HERE, "examples", "synthetic_deal.json")
            self.assertEqual(cli(["run", "--deal", p, "--out", out]), 0)
            self.assertEqual(cli(["tieout", "--deal", p, "--out", out]), 0)
            self.assertTrue(os.path.exists(os.path.join(out, "layouts", "layout_1.svg")))
            # round 8: the demising plans are tied out too
            lp = os.path.join(out, "layouts", "layout_1.svg")
            with open(lp, encoding="utf-8") as fh:
                svg = fh.read()
            with open(lp, "w", encoding="utf-8") as fh:
                fh.write(svg.replace("</svg>", "<text>9 docks</text></svg>"))
            self.assertEqual(cli(["tieout", "--deal", p, "--out", out]), 1)
            # round 9: no file the engine never writes, in layouts/, charts/ or the folder itself
            with open(lp, "w", encoding="utf-8") as fh:
                fh.write(svg)
            self.assertEqual(cli(["tieout", "--deal", p, "--out", out]), 0)
            for extra in (os.path.join(out, "layouts", "layout_9.svg"), os.path.join(out, "charts", "walk_FINAL.svg"),
                          os.path.join(out, "README_for_IC.txt")):
                with open(extra, "w", encoding="utf-8") as fh:
                    fh.write("x")
                self.assertEqual(cli(["tieout", "--deal", p, "--out", out]), 1, extra)
                os.remove(extra)

    def test_tieout_exit_2_without_a_walk(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "o")
            p = os.path.join(HERE, "examples", "synthetic_deal.json")
            rct_table.use(None)
            try:
                with unittest.mock.patch.object(rct_table, "DEFAULT_PATHS", ()), \
                     unittest.mock.patch.dict(os.environ, {"ORA_RCT_TABLE": ""}):
                    self.assertEqual(cli(["run", "--deal", p, "--out", out]), 2)
                    self.assertEqual(cli(["tieout", "--deal", p, "--out", out]), 2)
            finally:
                rct_table.use(SYN)


import unittest.mock  # noqa: E402

if __name__ == "__main__":
    unittest.main(verbosity=1)
