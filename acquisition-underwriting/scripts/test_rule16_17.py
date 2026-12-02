"""Rule 16 (flyer_tieout.py) and Rule 17 (tenant_demand.py) tests. Stdlib unittest; openpyxl for the xlsx test."""
import json, os, copy, subprocess, sys, tempfile, unittest
import flyer_tieout as F, tenant_demand as T

H = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(H, "fixtures", "synthetic_flyer_facts.json")) as _f: FX = json.load(_f)
with open(os.path.join(H, "fixtures", "synthetic_tenant_demand.json")) as _f: DX = json.load(_f)
with open(os.path.join(H, "tenant_profiles.json")) as _f: CAT = json.load(_f)


def facts(record=None, secondary=None, documents=None):
    """record=None means no county figure for the fields under test; the record always carries a
    parcel id (an empty record is an input error) and a filler document ties to it."""
    fields = {"parcel": "000-000001"}; fields.update(record or {})
    return {"record": {"source": "county (synthetic)", "fields": fields},
            "secondary": [{"source": "CoStar (synthetic)", "fields": secondary}] if secondary is not None else [],
            "documents": documents if documents is not None else [doc("filler OM", ("parcel", "000-000001", 9))]}


def doc(source, *pairs):
    return {"source": source, "facts": [{"field": f, "value": v, "page": p} for f, v, p in pairs]}


class Rule16(unittest.TestCase):
    # --- original behaviour on the synthetic fixture ---
    def test_fixture_one_page_against_one_page_is_a_typo(self):
        # the ratified origin case: p.4 contradicts p.3, p.3 matches the record, one page each -> likely typo, FLAG
        r = F.run(FX); self.assertEqual(r["status"], "FLAG")
        self.assertTrue(any(x["check"] == "INTERNAL" and x["field"] == "building_sf" for x in r["rows"]))

    def test_synthetic_fixture_row_statuses(self):
        got = sorted((x["field"], x["check"], x["status"]) for x in F.run(FX)["rows"])
        self.assertEqual(got, sorted([
            ("building_sf", "INTERNAL", "FLAG"), ("building_sf", "RECORD", "FLAG"), ("building_sf", "SECONDARY", "FLAG"),
            ("office_sf", "SECONDARY", "FLAG"), ("office_sf", "SECONDARY", "FLAG"), ("office_sf", "POOLED (Rule 6)", "FLAG"),
            ("drive_in_size", "SECONDARY", "FLAG"), ("zoning", "RECORD", "FLAG")]))

    def test_stray_page_typo_is_flag_not_hard_stop(self):
        # 36,000 on two pages (matches the record), 34,000 on one stray page: ratified exception
        d = copy.deepcopy(FX); d["documents"][0]["facts"].append({"field": "building_sf", "value": 36000, "page": 7})
        r = F.run(d); self.assertEqual(r["status"], "FLAG")
        self.assertFalse(any(x["check"] == "POOLED (Rule 6)" and x["field"] == "building_sf" for x in r["rows"]))

    def test_two_pages_against_one_is_not_a_typo(self):
        r = F.run(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 30000, 1), ("building_sf", 30000, 2),
                                                            ("building_sf", 36000, 9))]))
        self.assertEqual(r["status"], "HARD-STOP")

    def test_majority_figure_is_not_a_typo(self):
        r = F.run(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 30000, 1), ("building_sf", 30000, 2),
                                                            ("building_sf", 30000, 5), ("building_sf", 36000, 9))]))
        self.assertEqual(r["status"], "HARD-STOP")

    def test_genuine_sf_variance_hard_stops(self):
        d = copy.deepcopy(FX); d["documents"] = [doc("OM", ("building_sf", 33200, 1))]
        self.assertEqual(F.run(d)["status"], "HARD-STOP")

    def test_two_to_five_pct_flags(self):
        d = copy.deepcopy(FX); d["documents"] = [doc("OM", ("building_sf", 35200, 1))]
        self.assertEqual(F.run(d)["status"], "FLAG")

    def test_zoning_district_code_differs(self):
        r = F.run(FX); self.assertTrue(any(x["field"] == "zoning" and x["status"] == "FLAG" for x in r["rows"]))

    def test_clean_doc_passes(self):
        d = copy.deepcopy(FX); d["secondary"] = []
        d["documents"] = [doc("OM", ("building_sf", 36000, 1), ("zoning", "M", 1))]
        r = F.run(d); self.assertEqual(r["status"], "PASS"); self.assertFalse(r["t2_cap"])

    # --- 1: secondary rows and SECONDARY-vs-RECORD raise the status (pooled Rule 6) ---
    def test_secondary_sf_over_five_pct_hard_stops(self):
        r = F.run(facts({"building_sf": 36000}, {"building_sf": 38500}, [doc("OM", ("building_sf", 36000, 1))]))
        self.assertEqual(r["status"], "HARD-STOP")
        self.assertTrue(any(x["check"] == "POOLED (Rule 6)" and x["status"] == "HARD-STOP" for x in r["rows"]))

    def test_secondary_vs_record_alone_raises_status(self):
        r = F.run(facts({"year_built": 1950}, {"year_built": 1960}))
        self.assertEqual(r["status"], "FLAG")
        self.assertTrue(any(x["check"] == "SECONDARY-vs-RECORD" for x in r["rows"]))

    def test_secondary_row_raises_status(self):
        # field only in the secondary: the SECONDARY row must raise the status
        r = F.run(facts(None, {"clear_ft": 18}, [doc("OM", ("clear_ft", 20, 1))]))
        self.assertEqual(r["status"], "FLAG")

    def test_secondary_hard_stop_on_typo_page_only_flags(self):
        # page 2 contradicts page 1, page 1 matches the county record: ratified typo exception
        r = F.run(facts({"building_sf": 36000}, {"building_sf": 36000},
                        [doc("OM", ("building_sf", 36000, 1), ("building_sf", 30000, 2), ("building_sf", 36000, 3))]))
        self.assertEqual(r["status"], "FLAG")

    def test_typo_exception_needs_a_page_matching_record(self):
        # both pages contradict the county record: no page matches it, so no typo exception
        r = F.run(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 30000, 1), ("building_sf", 29000, 2))]))
        self.assertEqual(r["status"], "HARD-STOP")

    def test_typo_exception_needs_record_match(self):
        # other page matches only the secondary, not the county record: no exception
        r = F.run(facts({"building_sf": 36000}, {"building_sf": 33000},
                        [doc("OM", ("building_sf", 33000, 1), ("building_sf", 30000, 2))]))
        self.assertEqual(r["status"], "HARD-STOP")

    # --- 2: documents compared with each other ---
    def test_two_oms_disagree_no_reference_hard_stops(self):
        r = F.run(facts(None, None, [doc("OM A", ("building_sf", 36000, 1)), doc("OM B", ("building_sf", 30000, 1))]))
        self.assertEqual(r["status"], "HARD-STOP")

    def test_two_oms_three_pct_no_reference_flags(self):
        r = F.run(facts(None, None, [doc("OM A", ("building_sf", 36000, 1)), doc("OM B", ("building_sf", 35000, 1))]))
        self.assertEqual(r["status"], "FLAG")

    def test_office_and_land_pooled_flag_only(self):
        r = F.run(facts(None, None, [doc("OM A", ("office_sf", 4000, 1), ("land_ac", 2.0, 1)),
                                   doc("OM B", ("office_sf", 8000, 1), ("land_ac", 3.0, 1))]))
        self.assertEqual(r["status"], "FLAG")
        self.assertEqual({x["field"] for x in r["rows"] if x["check"] == "POOLED (Rule 6)"}, {"office_sf", "land_ac"})

    def test_land_pooled_two_pct_tolerance(self):
        ok = F.run(facts({"land_ac": 2.00}, None, [doc("A", ("land_ac", 2.00, 1)), doc("B", ("land_ac", 2.03, 1))]))
        bad = F.run(facts({"land_ac": 2.00}, None, [doc("A", ("land_ac", 2.00, 1)), doc("B", ("land_ac", 2.05, 1))]))
        self.assertEqual(ok["status"], "PASS"); self.assertEqual(bad["status"], "FLAG")

    # --- 9: unknown fields, nulls ---
    def test_unknown_field_rejected(self):
        with self.assertRaises(ValueError):
            F.run(facts(None, None, [doc("OM", ("bldg_sf", 36000, 1))]))
        with self.assertRaises(ValueError):
            F.run(facts({"acreage": 2.0}))

    def test_null_value_is_data_gap_flag(self):
        r = F.run(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", None, 1))]))
        self.assertEqual(r["status"], "FLAG")
        self.assertTrue(any(x["check"] == "DATA-GAP" and x["status"] == "FLAG" for x in r["rows"]))
        r2 = F.run(facts({"building_sf": None}))
        self.assertEqual(r2["status"], "FLAG")

    # --- 12: zoning T2 cap ---
    def test_zoning_mismatch_caps_t2(self):
        r = F.run(FX); self.assertTrue(r["t2_cap"])
        z = [x for x in r["rows"] if x["field"] == "zoning"]
        self.assertTrue(z and all("caps the verdict at T2 WATCH until a zoning letter resolves it (Rule 13)" in x["basis"] for x in z))

    # --- 14: zoning normalization ---
    def test_zone_separator_insensitive(self):
        self.assertEqual(F.compare("zoning", "M-1", "M1")[0], "OK")
        self.assertEqual(F.compare("zoning", "M 1", "m/1")[0], "OK")
        self.assertEqual(F.compare("zoning", "M", "M1")[0], "FLAG")
        self.assertEqual(F.compare("zoning", "M1", "M2")[0], "FLAG")

    # --- 15: zero values ---
    def test_zero_value_does_not_divide_by_zero(self):
        self.assertEqual(F.compare("building_sf", 0, 36000)[0], "HARD-STOP")
        self.assertEqual(F.compare("office_sf", 0, 0)[0], "OK")
        self.assertEqual(F.compare("office_sf", 0, 4000)[0], "FLAG")

    # --- 13: mutants ---
    def test_min_denominator(self):
        # 1850/36000 = 5.14% (HARD-STOP); 1850/37850 = 4.89% would only FLAG
        self.assertEqual(F.compare("building_sf", 37850, 36000)[0], "HARD-STOP")
        self.assertEqual(F.compare("building_sf", 36000, 37850)[0], "HARD-STOP")
        self.assertEqual(F.run(facts(None, None, [doc("A", ("building_sf", 36000, 1)), doc("B", ("building_sf", 37850, 1))]))["status"], "HARD-STOP")

    def test_bump_takes_worst_not_last(self):
        # a HARD-STOP row followed by a FLAG row must still report HARD-STOP
        r = F.run(facts({"building_sf": 36000, "zoning": "M"}, None,
                        [doc("OM", ("building_sf", 30000, 1), ("zoning", "M2", 1), ("office_sf", 4000, 1)),
                         doc("OM 2", ("office_sf", 8000, 1))]))
        self.assertEqual(r["rows"][-1]["status"], "FLAG")   # last row is a FLAG, worst is a HARD-STOP
        self.assertEqual(r["status"], "HARD-STOP")

    def test_abs_compare_both_directions(self):
        self.assertEqual(F.compare("clear_ft", 16, 18)[0], "FLAG")
        self.assertEqual(F.compare("clear_ft", 18, 16)[0], "FLAG")
        self.assertEqual(F.compare("docks", 3, 5)[0], "FLAG")

    def test_internal_only_bumps(self):
        # pages differ by 0.3%: each ties to the record within 2%, so only the INTERNAL row can raise the status
        r = F.run(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, 1), ("building_sf", 36100, 2))]))
        self.assertEqual(r["status"], "FLAG")
        self.assertEqual([x["check"] for x in r["rows"]], ["INTERNAL"])

    def test_year_built_two_year_tolerance(self):
        self.assertEqual(F.compare("year_built", 1952, 1950)[0], "OK")
        self.assertEqual(F.compare("year_built", 1948, 1950)[0], "OK")
        self.assertEqual(F.compare("year_built", 1953, 1950)[0], "FLAG")
        self.assertEqual(F.compare("year_built", 1947, 1950)[0], "FLAG")

    def test_office_ten_pct_tolerance(self):
        self.assertEqual(F.compare("office_sf", 4350, 4000)[0], "OK")     # 8.75%
        self.assertEqual(F.compare("office_sf", 4500, 4000)[0], "FLAG")   # 12.5%

    def test_question_fields(self):
        r = F.run(facts(None, {"docks": 3, "year_built": 1950}, [doc("OM", ("docks", 5, 1), ("year_built", 1960, 1))]))
        self.assertTrue(any(q.startswith("docks:") for q in r["questions"]))
        self.assertFalse(any(q.startswith("year_built:") for q in r["questions"]))

    def _cli(self, d):
        tmp = tempfile.mkdtemp(); p = os.path.join(tmp, "f.json")
        with open(p, "w") as fh: json.dump(d, fh)
        return subprocess.run([sys.executable, os.path.join(H, "flyer_tieout.py"), p], capture_output=True, text=True).returncode

    def test_cli_exit_codes(self):
        self.assertEqual(self._cli(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, 1))])), 0)
        self.assertEqual(self._cli(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 35200, 1))])), 1)
        self.assertEqual(self._cli(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 33200, 1))])), 2)
        self.assertEqual(self._cli(facts(None, None, [doc("OM", ("bogus", 1, 1))])), 2)   # input error fails closed
        self.assertEqual(self._cli({"record": {"source": "c", "fields": {}}, "documents": [doc("OM", ("docks", 9, 1))]}), 2)
        self.assertEqual(self._cli(facts({"building_sf": 36000}, None, [])), 2)

    def test_cli_output_write_failure_exits_2(self):
        tmp = tempfile.mkdtemp(); p = os.path.join(tmp, "f.json")
        with open(p, "w") as fh: json.dump(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, 1))]), fh)
        for flag in ("--md", "--json"):
            rc = subprocess.run([sys.executable, os.path.join(H, "flyer_tieout.py"), p, flag, tmp], capture_output=True, text=True).returncode
            self.assertEqual(rc, 2, flag)   # the output path is a directory: the write fails

    # --- round 2 ---
    def test_unreferenced_document_fields_are_data_gaps(self):
        r = F.run(facts(None, None, [doc("OM", ("zoning", "M1", 1), ("docks", 9, 1))]))
        self.assertEqual(r["status"], "FLAG"); self.assertTrue(r["t2_cap"])
        gaps = {x["field"] for x in r["rows"] if x["check"] == "DATA-GAP"}
        self.assertEqual(gaps, {"zoning", "docks"}); self.assertEqual(len(r["uncompared"]), 2)
        self.assertNotIn("all marketing facts tie", F.md(r))

    def test_all_tie_line_only_when_clean(self):
        r = F.run(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, 1))]))
        self.assertEqual(r["status"], "PASS"); self.assertIn("all marketing facts tie", F.md(r))
        self.assertNotIn("all marketing facts tie", F.md(dict(r, uncompared=["OM: docks"])))

    def test_empty_record_or_documents_rejected(self):
        with self.assertRaises(ValueError):
            F.run({"record": {"source": "c", "fields": {}}, "documents": [doc("OM", ("zoning", "M1", 1))]})
        with self.assertRaises(ValueError):
            F.run({"record": {"source": "c", "fields": {"zoning": None}}, "documents": [doc("OM", ("zoning", "M1", 1))]})
        with self.assertRaises(ValueError):
            F.run({"record": {"source": "c", "fields": {"zoning": "M"}}, "documents": []})

    def test_t2_cap_from_every_zoning_check(self):
        sec = F.run(facts(None, {"zoning": "M"}, [doc("OM", ("zoning", "M2", 1))]))
        self.assertTrue(sec["t2_cap"]); self.assertEqual({x["check"] for x in sec["rows"]}, {"DATA-GAP"})
        svr = F.run(facts({"zoning": "M"}, {"zoning": "M2"}))   # secondary zoning is never compared
        self.assertFalse(svr["t2_cap"]); self.assertEqual(svr["rows"], []); self.assertEqual(svr["status"], "PASS")
        gap = F.run(facts(None, None, [doc("OM", ("zoning", "M", 1))]))
        self.assertTrue(gap["t2_cap"]); self.assertEqual({x["check"] for x in gap["rows"]}, {"DATA-GAP"})
        internal = F.run(facts({"zoning": "M"}, None, [doc("OM", ("zoning", "M", 1), ("zoning", "M2", 2))]))
        row = next(x for x in internal["rows"] if x["check"] == "INTERNAL")
        self.assertIn(F.ZONING_CAP, row["basis"])
        for res in (sec, gap):
            self.assertTrue(all(F.ZONING_CAP in x["basis"] for x in res["rows"]))

    def test_hard_stop_boundary(self):
        self.assertEqual(F.compare("building_sf", 37790, 36000)[0], "FLAG")       # 4.97%
        self.assertEqual(F.compare("building_sf", 37810, 36000)[0], "HARD-STOP")  # 5.03%
        self.assertEqual(F.compare("building_sf", 36730, 36000)[0], "FLAG")       # 2.03%
        self.assertEqual(F.compare("building_sf", 36700, 36000)[0], "OK")         # 1.94%

    def test_secondary_row_level_hard_stop(self):
        r = F.run(facts(None, {"building_sf": 36000}, [doc("OM", ("building_sf", 30000, 1))]))
        row = next(x for x in r["rows"] if x["check"] == "SECONDARY")
        self.assertEqual(row["status"], "HARD-STOP"); self.assertEqual(r["status"], "HARD-STOP")

    def test_pooled_basis_when_no_reference(self):
        r = F.run(facts(None, None, [doc("OM A", ("building_sf", 36000, 1)), doc("OM B", ("building_sf", 30000, 1))]))
        row = next(x for x in r["rows"] if x["check"] == "POOLED (Rule 6)")
        self.assertIn("no county or secondary figure", row["basis"])
        r2 = F.run(facts({"building_sf": 36000}, None, [doc("OM A", ("building_sf", 30000, 1))]))
        row2 = next(x for x in r2["rows"] if x["check"] == "POOLED (Rule 6)")
        self.assertNotIn("no county or secondary figure", row2["basis"])


def demand(**bld):
    D = copy.deepcopy(DX); D["building"].update(bld); return D


def prof(**kw):
    p = {"id": "x", "name": "X", "sf": [10000, 60000], "min_clear": 20, "sf_per_door": [3000, 20000], "yard_ac_per_10k": 0.0,
         "yard_weight": 0, "office_pct": [0.0, 0.5], "zones": ["M"], "res_penalty": 10, "credit": "c", "credit_case": "none",
         "rent_driver": "r", "queries": []}
    p.update(kw); return p


class Rule17(unittest.TestCase):
    def test_ranking_synthetic(self):
        R = T.run(DX, CAT); L = {p["id"]: p["likelihood"] for p in R["profiles"]}
        self.assertEqual([p["id"] for p in R["profiles"]],
                         ["contractor", "branch_dist", "fleet_service", "light_mfg", "last_mile", "distribution_3pl"])
        self.assertEqual(L, {"contractor": "HIGH", "branch_dist": "MEDIUM-HIGH", "fleet_service": "MEDIUM-HIGH",
                             "light_mfg": "MEDIUM", "last_mile": "MEDIUM-LOW", "distribution_3pl": "VERY LOW"})

    def test_marketing_and_override(self):
        R = T.run(DX, CAT); m = R["marketing"]
        self.assertAlmostEqual(m["months_on_lease_market"], 5.3, places=1); self.assertEqual(m["leaseup_override_months"], 9.0)
        self.assertTrue(m["dual_lease_offering"])
        d = copy.deepcopy(DX); d["assumed_close"] = "2028-09-13"
        self.assertGreater(T.run(d, CAT)["marketing"]["leaseup_override_months"], 9)

    def test_override_halves_months(self):
        d = copy.deepcopy(DX); d["assumed_close"] = "2028-09-12"   # 913 days after 2026-03-14 -> 30.0 months
        m = T.run(d, CAT)["marketing"]
        self.assertEqual(m["months_marketed_through_close"], 30.0); self.assertEqual(m["leaseup_override_months"], 15.0)
        s = [x for x in T.run(d, CAT)["sensitivities"] if x.get("lease_up_dt") == 15.0]
        self.assertTrue(s and s[0]["governs_base"] is True)

    def test_credit_sensitivity_doctrine_constant(self):
        R = T.run(DX, CAT); self.assertTrue(any(s.get("credit") == 0.02 for s in R["sensitivities"]))

    # --- 3 / 5: lease_signed ---
    def test_historic_lease_signed_ignored(self):
        d = copy.deepcopy(DX)
        d["marketing"].insert(0, {"date": "2019-05-01", "party": "old", "type": "lease_signed", "terms": "", "source": "s"})
        m = T.run(d, CAT)["marketing"]
        self.assertFalse(m["lease_signed"])
        self.assertTrue(any("inquiry/tour log" in f for f in T.run(d, CAT)["flags"]))

    def test_lease_signed_without_lease_listing_reported(self):
        d = copy.deepcopy(DX)
        d["marketing"] = [{"date": "2019-05-01", "party": "old", "type": "lease_signed", "source": "s"},
                          {"date": "2026-02-21", "party": "B", "type": "sale", "price": 4600000, "source": "s"}]
        R = T.run(d, CAT); m = R["marketing"]
        self.assertTrue(m["lease_signed"]); self.assertFalse(m["leaseup_override_governs"])
        self.assertEqual(m["lease_signed_dates"], ["2019-05-01"])
        self.assertTrue(any("no lease listing" in f for f in R["flags"]))
        self.assertFalse(any(s.get("governs_base") for s in R["sensitivities"]))

    def test_same_day_lease_signed_sorts_after_listing(self):
        d = copy.deepcopy(DX); d["assumed_close"] = "2028-09-12"
        d["marketing"].insert(0, {"date": "2026-08-23", "party": "tenant", "type": "lease_signed", "source": "s"})
        R = T.run(d, CAT)
        self.assertTrue(R["marketing"]["lease_signed"]); self.assertFalse(R["marketing"]["leaseup_override_governs"])
        self.assertEqual(R["timeline"][-1]["type"], "lease_signed")
        self.assertFalse(any(s.get("governs_base") for s in R["sensitivities"]))

    def test_multi_year_gap_counts_listed_time_only(self):
        d = copy.deepcopy(DX); d["as_of"] = "2026-08-23"; d["assumed_close"] = "2026-11-21"
        d["marketing"] = [{"date": "2019-01-01", "party": "A", "type": "lease", "end": "2019-06-01", "source": "s"},
                          {"date": "2026-05-01", "party": "A", "type": "lease", "source": "s"}]
        m = T.run(d, CAT)["marketing"]
        self.assertEqual(m["first_lease_listing"], "2019-01-01")
        self.assertEqual(m["months_on_lease_market"], 8.7)          # 151 + 114 days listed, not 7 years
        self.assertEqual(m["months_marketed_through_close"], 11.7)  # 151 + 204 days
        self.assertEqual(m["leaseup_override_months"], 9.0)
        d["marketing"][0].pop("end")   # never ended: listed since 2019
        self.assertGreater(T.run(d, CAT)["marketing"]["months_on_lease_market"], 90)

    def test_unknown_event_type_rejected(self):
        d = copy.deepcopy(DX); d["marketing"].append({"date": "2026-08-01", "party": "A", "type": "lease_withdrawn", "source": "s"})
        with self.assertRaises(ValueError): T.run(d, CAT)

    def test_listing_end_validated(self):
        for end in ("2026-03-01", "2026-09-01"):   # before start / after as_of
            d = copy.deepcopy(DX); d["marketing"][2]["end"] = end
            with self.assertRaises(ValueError): T.run(d, CAT)
        d = copy.deepcopy(DX); d["marketing"][2]["end"] = "2026-03-14"   # start == end is allowed
        T.run(d, CAT)

    def test_dual_offering_ignores_earlier_campaign(self):
        d = copy.deepcopy(DX)
        d["marketing"] = [{"date": "2019-01-01", "party": "A", "type": "lease", "end": "2019-06-01", "terms": "x", "source": "s"},
                          {"date": "2020-01-01", "party": "T", "type": "lease_signed", "source": "s"},
                          {"date": "2026-05-01", "party": "B", "type": "lease", "terms": "y", "source": "s"}]
        self.assertFalse(T.run(d, CAT)["marketing"]["dual_lease_offering"])

    def test_dual_offering_different_terms(self):
        d = copy.deepcopy(DX)
        d["marketing"] = [{"date": "2026-03-14", "party": "A", "type": "lease", "end": "2026-04-30", "terms": "x", "source": "s"},
                          {"date": "2026-04-30", "party": "B", "type": "lease", "terms": "y", "source": "s"}]
        self.assertTrue(T.run(d, CAT)["marketing"]["dual_lease_offering"])
        d["marketing"][0]["end"] = "2026-04-29"; d["marketing"][1]["date"] = "2026-04-29"; d["marketing"][1]["terms"] = "x"
        self.assertTrue(T.run(d, CAT)["marketing"]["dual_lease_offering"])   # same-day windows overlap
        same = copy.deepcopy(DX)
        same["marketing"] = [{"date": "2026-03-14", "party": "A", "type": "lease", "terms": "x", "source": "s"},
                             {"date": "2026-05-01", "party": "a", "type": "lease", "terms": "y", "source": "s"}]
        self.assertFalse(T.run(same, CAT)["marketing"]["dual_lease_offering"])   # one party, new terms

    def test_thin_credit_medium_high(self):
        good = demand(clear_ft=16.5, residential_adjacent=False, open_zoning_case=False)
        p = prof(credit_case="loss_2pct", min_clear=22)
        self.assertEqual(T.band(T.fit(good["building"], p)[0]), "MEDIUM-HIGH")
        self.assertTrue(any(s.get("credit") == 0.02 for s in T.run(good, {"profiles": [p]})["sensitivities"]))

    def test_cli_errors_exit_2(self):
        tmp = tempfile.mkdtemp(); p = os.path.join(tmp, "d.json")
        with open(p, "w") as fh: json.dump(DX, fh)
        script = os.path.join(H, "tenant_demand.py")
        self.assertEqual(subprocess.run([sys.executable, script, p], capture_output=True, text=True).returncode, 0)
        for flag in ("--md", "--json"):
            self.assertEqual(subprocess.run([sys.executable, script, p, flag, tmp], capture_output=True, text=True).returncode, 2, flag)
        bad = copy.deepcopy(DX); bad["as_of"] = "08/23/2026"
        with open(p, "w") as fh: json.dump(bad, fh)
        self.assertEqual(subprocess.run([sys.executable, script, p], capture_output=True, text=True).returncode, 2)

    def test_current_lease_signed_counts_and_override_not_governing(self):
        d = copy.deepcopy(DX); d["assumed_close"] = "2028-09-12"
        d["marketing"].append({"date": "2026-08-23", "party": "tenant", "type": "lease_signed", "terms": "", "source": "s"})
        R = T.run(d, CAT)
        self.assertTrue(R["marketing"]["lease_signed"]); self.assertFalse(R["marketing"]["leaseup_override_governs"])
        self.assertFalse(any(s.get("governs_base") for s in R["sensitivities"]))
        self.assertFalse(any("inquiry/tour log" in f for f in R["flags"]))

    def test_relisted_after_signed_lease_opens_new_campaign(self):
        d = copy.deepcopy(DX)
        d["marketing"] = [{"date": "2025-01-01", "party": "A", "type": "lease", "terms": "", "source": "s"},
                          {"date": "2025-03-01", "party": "T", "type": "lease_signed", "terms": "", "source": "s"},
                          {"date": "2026-03-14", "party": "A", "type": "lease", "terms": "", "source": "s"}]
        m = T.run(d, CAT)["marketing"]
        self.assertFalse(m["lease_signed"]); self.assertEqual(m["first_lease_listing"], "2026-03-14")

    def test_three_month_flag_threshold(self):
        def flags(asof):
            d = copy.deepcopy(DX); d["as_of"] = asof
            d["marketing"] = [e for e in d["marketing"] if e["date"] <= asof]
            return T.run(d, CAT)
        under = flags("2026-06-09")   # 87 days -> 2.9 months
        at = flags("2026-06-12")      # 90 days -> 3.0 months
        self.assertLess(under["marketing"]["months_on_lease_market"], 3)
        self.assertFalse(any("inquiry/tour log" in f for f in under["flags"]))
        self.assertEqual(at["marketing"]["months_on_lease_market"], 3.0)
        self.assertTrue(any("inquiry/tour log" in f for f in at["flags"]))

    # --- 4: ask change ---
    def test_ask_change_uses_sale_asks_only(self):
        d = copy.deepcopy(DX)
        d["marketing"] = [{"date": "2021-01-01", "party": "x", "type": "sale_closed", "price": 1000000, "source": "s"},
                          {"date": "2026-01-01", "party": "B", "type": "sale", "price": 4000000, "source": "s"},
                          {"date": "2026-03-14", "party": "A", "type": "lease", "price": 9, "rent": 9.0, "source": "s"},
                          {"date": "2026-06-01", "party": "A", "type": "lease", "rent": 8.0, "source": "s"},
                          {"date": "2026-08-01", "party": "B", "type": "sale_or_lease", "price": 3000000, "source": "s"}]
        m = T.run(d, CAT)["marketing"]
        self.assertAlmostEqual(m["ask_change"], -0.25)
        self.assertEqual([p for _, p in m["ask_history"]], [4000000, 3000000])
        self.assertAlmostEqual(m["lease_rent_change"], 8.0 / 9.0 - 1)

    # --- 6: dates ---
    def test_dates_validated(self):
        for k, v in (("as_of", "08/23/2026"), ("as_of", "20260823"), ("assumed_close", "2026-13-01"), ("as_of", None), ("as_of", 20260823)):
            d = copy.deepcopy(DX); d[k] = v
            with self.assertRaises(ValueError): T.run(d, CAT)
        d = copy.deepcopy(DX); d["assumed_close"] = "2026-08-01"   # before as_of
        with self.assertRaises(ValueError): T.run(d, CAT)
        d = copy.deepcopy(DX); d["as_of"] = "2026-03-01"; d["assumed_close"] = "2026-11-21"   # listings after as_of
        with self.assertRaises(ValueError): T.run(d, CAT)
        d = copy.deepcopy(DX); d["marketing"][1]["date"] = "2026-2-21"
        with self.assertRaises(ValueError): T.run(d, CAT)

    # --- 7: zoning ---
    def test_zoning_delimiter_aware(self):
        for z in ("M", "M1", "M-1", "M 1", "m-2"):
            self.assertTrue(T.zone_matches(z, "M"), z)
        for z in ("MH", "MU", "MU-2", "IN", "M-U", "M-H", "I-N", "M U"):
            self.assertFalse(T.zone_matches(z, "M"), z); self.assertFalse(T.zone_matches(z, "I"), z)
        self.assertTrue(T.zone_matches("C-4", "C4")); self.assertFalse(T.zone_matches("C-2", "C4"))
        self.assertFalse(T.zone_matches("M", "M1"))
        p = prof(zones=["M"])
        self.assertGreater(T.fit(demand(zoning="M-1")["building"], p)[0], T.fit(demand(zoning="MU-2")["building"], p)[0])

    # --- 8: missing optional keys are conservative DATA-GAPs ---
    def test_missing_optional_keys_penalised(self):
        p = prof(min_year=1985, yard_ac_per_10k=0.5, yard_weight=30)
        full = demand(residential_adjacent=False, open_zoning_case=False, year_built=2000, yard_ac=5.0)["building"]
        base = T.fit(full, p)[0]
        for k in ("residential_adjacent", "open_zoning_case", "year_built", "yard_ac"):
            b = dict(full); del b[k]
            sc, _, con = T.fit(b, p)
            self.assertLess(sc, base, k); self.assertTrue(any("[DATA-GAP]" in c for c in con), k)
            b = dict(full); b[k] = None
            self.assertLess(T.fit(b, p)[0], base, k)

    def test_required_building_keys(self):
        for k in ("sf", "clear_ft", "docks", "drive_ins", "office_sf", "zoning"):
            d = copy.deepcopy(DX); del d["building"][k]
            with self.assertRaises(ValueError): T.run(d, CAT)
        d = copy.deepcopy(DX); d["building"]["sf"] = 0
        with self.assertRaises(ValueError): T.run(d, CAT)

    # --- 10: xlsx standalone ---
    def test_xlsx_writer_standalone_and_formula(self):
        from openpyxl import load_workbook
        p = os.path.join(tempfile.mkdtemp(), "td.xlsx")
        T.xlsx(T.run(DX, CAT), p)
        wb = load_workbook(p); self.assertEqual(wb.sheetnames, ["Tenant_Demand"])
        ws = wb["Tenant_Demand"]
        self.assertEqual(ws["A5"].value, "Months marketed through assumed close")
        self.assertEqual(ws["B6"].value, "=ROUND(MAX(9,B5/2),1)")
        T.xlsx(T.run(DX, CAT), p)   # re-writing its own standalone output is allowed

    def test_xlsx_refuses_unreadable_file(self):
        tmp = tempfile.mkdtemp()
        for name, data in (("junk.xlsx", b"not a workbook"), ("notes.txt", b"plain text")):
            p = os.path.join(tmp, name)
            with open(p, "wb") as fh: fh.write(data)
            with self.assertRaises(ValueError): T.xlsx(T.run(DX, CAT), p)
            with open(p, "rb") as fh: self.assertEqual(fh.read(), data)

    def test_xlsx_refuses_live_model(self):
        from openpyxl import Workbook, load_workbook
        p = os.path.join(tempfile.mkdtemp(), "model.xlsx")
        wb = Workbook(); wb.active.title = "Inputs"; wb["Inputs"]["A1"] = "=1+1"; wb.save(p)
        with open(p, "rb") as fh: before = fh.read()
        with self.assertRaises(ValueError): T.xlsx(T.run(DX, CAT), p)
        with open(p, "rb") as fh: self.assertEqual(fh.read(), before)
        self.assertEqual(load_workbook(p).sheetnames, ["Inputs"])

    # --- 13: mutants ---
    def test_eight_ft_gate_and_cap(self):
        p = prof(min_clear=24)
        gated = T.fit(demand(clear_ft=16, residential_adjacent=False, open_zoning_case=False)["building"], p)
        self.assertEqual(gated[0], 14)   # raw score would be well above 14
        self.assertTrue(any("HARD GATE" in c for c in gated[2]))
        open_ = T.fit(demand(clear_ft=16.5, residential_adjacent=False, open_zoning_case=False)["building"], p)
        self.assertGreater(open_[0], 14)
        self.assertFalse(any("HARD GATE" in c for c in open_[2]))

    def test_high_band_threshold(self):
        self.assertEqual(T.band(75), "HIGH"); self.assertEqual(T.band(74), "MEDIUM-HIGH")
        self.assertEqual(T.band(60), "MEDIUM-HIGH"); self.assertEqual(T.band(59), "MEDIUM")

    def test_thin_credit_trigger(self):
        good = demand(clear_ft=30, residential_adjacent=False, open_zoning_case=False)
        def sens(**kw):
            return [s for s in T.run(good, {"profiles": [prof(**kw)]})["sensitivities"] if s.get("credit") == 0.02]
        self.assertTrue(sens(credit_case="loss_2pct"))                       # HIGH, private no guarantor
        self.assertFalse(sens(credit_case="guaranty"))                       # HIGH, guaranty
        self.assertFalse(sens(credit_case="loss_2pct", min_clear=40))        # loss_2pct but below MEDIUM-HIGH
        self.assertEqual(T.band(T.fit(good["building"], prof(credit_case="loss_2pct", min_clear=40))[0]) in ("HIGH", "MEDIUM-HIGH"), False)

    def test_missing_evidence_flag(self):
        R = T.run(DX, CAT)
        self.assertTrue(any(f.startswith("No demand evidence yet for:") and "Fleet / service" in f for f in R["flags"]))
        d = copy.deepcopy(DX); d["evidence"].append({"profile": "fleet_service", "item": "i", "source": "s"})
        self.assertFalse(any(f.startswith("No demand evidence yet for:") for f in T.run(d, CAT)["flags"]))

    def test_event_sort(self):
        d = copy.deepcopy(DX); d["marketing"] = list(reversed(d["marketing"]))
        R = T.run(d, CAT)
        self.assertEqual([e["date"] for e in R["timeline"]], sorted(e["date"] for e in DX["marketing"]))
        self.assertEqual(R["marketing"]["first_lease_listing"], "2026-03-14")
        self.assertAlmostEqual(R["marketing"]["ask_change"], T.run(DX, CAT)["marketing"]["ask_change"])

    def test_residential_penalty(self):
        p = prof(res_penalty=20)
        on = T.fit(demand(residential_adjacent=True, open_zoning_case=False)["building"], p)[0]
        off = T.fit(demand(residential_adjacent=False, open_zoning_case=False)["building"], p)[0]
        self.assertIn(off - on, (26, 27))   # 20 raw points of 75

    # --- 16: dual offering ---
    def test_dual_offering_normalizes_party_names(self):
        d = copy.deepcopy(DX)
        d["marketing"] = [{"date": "2026-03-14", "party": "Listing  Broker A", "type": "lease", "source": "s"},
                          {"date": "2026-05-01", "party": "listing broker a", "type": "lease", "source": "s"}]
        self.assertFalse(T.run(d, CAT)["marketing"]["dual_lease_offering"])

    def test_dual_offering_needs_overlapping_windows(self):
        d = copy.deepcopy(DX)
        d["marketing"] = [{"date": "2026-03-14", "party": "A", "type": "lease", "end": "2026-04-30", "source": "s"},
                          {"date": "2026-05-01", "party": "B", "type": "lease", "source": "s"}]
        self.assertFalse(T.run(d, CAT)["marketing"]["dual_lease_offering"])
        d["marketing"][0]["end"] = "2026-06-30"
        self.assertTrue(T.run(d, CAT)["marketing"]["dual_lease_offering"])

    # --- 18: catalog is generic ---
    def test_catalog_queries_generic(self):
        blob = json.dumps(CAT)
        self.assertNotIn("JobsOhio", blob)
        lm = next(p for p in CAT["profiles"] if p["id"] == "light_mfg")
        self.assertTrue(any("state economic development" in q for q in lm["queries"]))


def run_cli(script, *args):
    return subprocess.run([sys.executable, os.path.join(H, script), *args], capture_output=True, text=True).returncode


class Rule16Round3(unittest.TestCase):
    # --- 1: typo exception counts distinct pages and groups variants numerically ---
    def test_typo_counts_distinct_pages(self):
        r = F.run(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, 3), ("building_sf", 36000, 3),
                                                            ("building_sf", 34000, 4), ("building_sf", 34000, 5))]))
        self.assertEqual(r["status"], "HARD-STOP")

    def test_typo_groups_equal_floats(self):
        r = F.run(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, 3), ("building_sf", 34000, 4),
                                                            ("building_sf", 34000.0, 5))]))
        self.assertEqual(r["status"], "HARD-STOP")

    def test_typo_groups_values_within_tolerance(self):
        r = F.run(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, 3), ("building_sf", 34000, 4),
                                                            ("building_sf", 34010, 5))]))
        self.assertEqual(r["status"], "HARD-STOP")

    def test_typo_two_pages_against_two_stays_flag(self):
        r = F.run(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, 3), ("building_sf", 36000, 6),
                                                            ("building_sf", 34000, 4), ("building_sf", 34010, 5))]))
        self.assertEqual(r["status"], "FLAG")

    def test_typo_exception_needs_county_figure(self):
        # self-contradicting document, CoStar figure only: no exception, the stray page stays a HARD-STOP
        r = F.run(facts(None, {"building_sf": 36000}, [doc("OM", ("building_sf", 36000, 1), ("building_sf", 30000, 2))]))
        self.assertEqual(r["status"], "HARD-STOP")

    # --- 2: zoning needs the record ---
    def test_zoning_needs_record_even_with_secondary(self):
        r = F.run(facts({"building_sf": 36000}, {"zoning": "M-1"}, [doc("OM", ("zoning", "M1", 1), ("building_sf", 36000, 1))]))
        self.assertEqual(r["status"], "FLAG"); self.assertTrue(r["t2_cap"])
        self.assertTrue(any(x["field"] == "zoning" and x["check"] == "DATA-GAP" for x in r["rows"]))
        self.assertIn("OM: zoning", r["uncompared"])

    # --- 7: survivors ---
    def test_unknown_field_in_secondary_rejected(self):
        with self.assertRaises(ValueError):
            F.run(facts({"building_sf": 36000}, {"bogus": 1}))

    def test_secondary_null_is_data_gap(self):
        r = F.run(facts({"building_sf": 36000}, {"office_sf": None}, [doc("OM", ("building_sf", 36000, 1))]))
        self.assertEqual(r["status"], "FLAG")
        self.assertTrue(any(x["check"] == "DATA-GAP" and x["document"] == "CoStar (synthetic)" for x in r["rows"]))

    def test_data_gap_and_internal_rows_both_kept(self):
        # same field/document/stated/reference: the DATA-GAP flag in the dedupe key keeps both rows
        r = F.run(facts(None, None, [doc("OM", ("power", "400A", 1), ("power", "200A", 2))]))
        self.assertEqual(sorted(x["check"] for x in r["rows"]), ["DATA-GAP", "INTERNAL"])

    def test_md_t2_cap_line(self):
        self.assertIn("Zoning mismatch: " + F.ZONING_CAP, F.md(F.run(FX)))
        clean = F.run(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, 1))]))
        self.assertNotIn("Zoning mismatch", F.md(clean))

    def test_drive_ins_in_questions(self):
        r = F.run(facts(None, {"drive_ins": 2}, [doc("OM", ("drive_ins", 1, 1))]))
        self.assertTrue(any(q.startswith("drive_ins:") for q in r["questions"]))

    # --- 10: band edges ---
    def test_band_edges_exact(self):
        self.assertEqual(F.compare("building_sf", 36720, 36000)[0], "OK")     # exactly 2.0%
        self.assertEqual(F.compare("building_sf", 37800, 36000)[0], "FLAG")   # exactly 5.0%


class Rule17Round3(unittest.TestCase):
    def mk(self, events, **kw):
        d = copy.deepcopy(DX); d["marketing"] = events; d.update(kw); return d

    # --- 3: off-market ---
    def test_off_market_stops_the_clock(self):
        d = self.mk([{"date": "2023-01-01", "party": "A", "type": "lease", "end": "2023-04-01", "source": "s"}])
        R = T.run(d, CAT); m = R["marketing"]
        self.assertEqual(m["off_lease_market_since"], "2023-04-01")
        self.assertEqual(m["months_on_lease_market"], 3.0); self.assertEqual(m["months_marketed_through_close"], 3.0)
        self.assertEqual(m["leaseup_override_months"], 9.0)
        self.assertTrue(any("Off the lease market since 2023-04-01" in f for f in R["flags"]))

    def test_off_market_override_uses_marketed_window(self):
        d = self.mk([{"date": "2024-01-01", "party": "A", "type": "lease", "end": "2025-12-31", "source": "s"}])
        m = T.run(d, CAT)["marketing"]
        self.assertEqual(m["months_marketed_through_close"], 24.0); self.assertEqual(m["leaseup_override_months"], 12.0)

    def test_listing_ending_on_as_of_is_not_off_market(self):
        d = self.mk([{"date": "2026-03-14", "party": "A", "type": "lease", "end": "2026-08-23", "source": "s"}])
        m = T.run(d, CAT)["marketing"]
        self.assertIsNone(m["off_lease_market_since"]); self.assertEqual(m["months_on_lease_market"], 5.3)
        self.assertEqual(m["months_marketed_through_close"], 5.3)   # an ended listing counts only start to end

    # --- 4: current-owner asks ---
    def test_ask_change_current_owner_only(self):
        d = self.mk([{"date": "2019-01-01", "party": "B", "type": "sale", "price": 2000000, "source": "s"},
                     {"date": "2021-01-16", "party": "x", "type": "sale_closed", "price": None, "source": "s"},
                     {"date": "2026-02-21", "party": "B", "type": "sale", "price": 4600000, "source": "s"},
                     {"date": "2026-06-11", "party": "B", "type": "sale", "price": 4430000, "source": "s"}])
        m = T.run(d, CAT)["marketing"]
        self.assertAlmostEqual(m["ask_change"], 4430000 / 4600000 - 1)
        self.assertEqual(len(m["ask_history"]), 2)

    # --- 5: evidence ---
    def test_blank_evidence_does_not_count(self):
        d = copy.deepcopy(DX)
        d["evidence"] += [{"profile": "fleet_service", "item": "", "source": "x"},
                          {"profile": "fleet_service", "item": "i", "source": "  "},
                          {"profile": "fleet_service", "item": "i"}]
        R = T.run(d, CAT)
        self.assertTrue(any(f.startswith("No demand evidence yet for:") and "Fleet / service" in f for f in R["flags"]))
        self.assertEqual(next(p for p in R["profiles"] if p["id"] == "fleet_service")["evidence"], [])

    # --- 6: rent series ---
    def test_rent_series_current_campaign_only(self):
        d = self.mk([{"date": "2024-01-01", "party": "A", "type": "lease", "rent": 10.0, "end": "2024-06-01", "source": "s"},
                     {"date": "2025-01-01", "party": "x", "type": "sale_closed", "source": "s"},
                     {"date": "2026-03-14", "party": "A", "type": "lease", "rent": 8.0, "source": "s"},
                     {"date": "2026-06-01", "party": "A", "type": "lease", "rent": 9.0, "source": "s"}])
        m = T.run(d, CAT)["marketing"]
        self.assertEqual([r for _, r in m["lease_rent_history"]], [8.0, 9.0])
        self.assertAlmostEqual(m["lease_rent_change"], 9.0 / 8.0 - 1)

    # --- 7: survivors ---
    def test_earlier_lease_flag_after_relisting(self):
        d = self.mk([{"date": "2025-01-01", "party": "A", "type": "lease", "source": "s"},
                     {"date": "2025-03-01", "party": "T", "type": "lease_signed", "source": "s"},
                     {"date": "2026-03-14", "party": "A", "type": "lease", "source": "s"}])
        R = T.run(d, CAT)
        self.assertTrue(any("Earlier lease signed 2025-03-01" in f for f in R["flags"]))

    def test_earlier_lease_flag_before_any_listing(self):
        d = self.mk([{"date": "2019-05-01", "party": "T", "type": "lease_signed", "source": "s"},
                     {"date": "2026-03-14", "party": "A", "type": "lease", "source": "s"}])
        self.assertTrue(any("Earlier lease signed 2019-05-01" in f for f in T.run(d, CAT)["flags"]))

    def test_no_listing_lease_has_no_earlier_flag(self):
        d = self.mk([{"date": "2019-05-01", "party": "T", "type": "lease_signed", "source": "s"},
                     {"date": "2026-02-21", "party": "B", "type": "sale", "price": 4600000, "source": "s"}])
        R = T.run(d, CAT)
        self.assertFalse(any("Earlier lease signed" in f for f in R["flags"]))
        self.assertIn("no lease listing", T.md(R))
        self.assertNotIn("signed after listing", T.md(R))

    def test_dual_offering_helper(self):
        import datetime as dt
        a, b, c, e = dt.date(2026, 1, 1), dt.date(2026, 2, 1), dt.date(2026, 3, 1), dt.date(2026, 4, 1)
        self.assertEqual(T.dual_offering({"x": [(a, b)], "y": [(c, e)]}, {"x": {"t1"}, "y": {"t2"}}), {"different terms"})
        self.assertEqual(T.dual_offering({"x": [(a, b)], "y": [(c, e)]}, {"x": {"t1"}, "y": {"t1"}}), set())
        self.assertEqual(T.dual_offering({"x": [(a, c)], "y": [(b, e)]}, {"x": {"t1"}, "y": {"t1"}}), {"overlapping listings"})
        self.assertEqual(T.dual_offering({"x": [(a, c)]}, {"x": {"t1", "t2"}}), set())
        # a party's listings are checked one by one: y sits in x's gap, so no overlap
        self.assertEqual(T.dual_offering({"x": [(a, a), (e, e)], "y": [(b, c)]}, {"x": {"t1"}, "y": {"t1"}}), set())

    def test_dual_flag_wording_follows_branch(self):
        d = self.mk([{"date": "2026-03-14", "party": "A", "type": "lease", "terms": "x", "source": "s"},
                     {"date": "2026-05-01", "party": "B", "type": "lease", "terms": "x", "source": "s"}])
        f = next(f for f in T.run(d, CAT)["flags"] if f.startswith("Two parties"))
        self.assertIn("overlapping listings", f); self.assertNotIn("different terms", f)
        self.assertEqual(T.run(d, CAT)["marketing"]["dual_lease_basis"], ["overlapping listings"])

    def test_no_evidence_flag_for_medium(self):
        p = prof(min_clear=22, office_pct=[0.5, 0.9], sf_per_door=[100, 200], name="Medium user")
        d = demand(clear_ft=16.5, residential_adjacent=False, open_zoning_case=False); d["evidence"] = []
        R = T.run(d, {"profiles": [p]})
        self.assertEqual(R["profiles"][0]["likelihood"], "MEDIUM")
        self.assertTrue(any(f.startswith("No demand evidence yet for:") and "Medium user" in f for f in R["flags"]))

    def test_combined_case_twelve_month_floor(self):
        s = next(x for x in T.run(DX, CAT)["sensitivities"] if x["case"] == "Tenant-profile case")
        self.assertEqual(s["lease_up_dt"], 12)
        d = copy.deepcopy(DX); d["assumed_close"] = "2028-09-12"
        s = next(x for x in T.run(d, CAT)["sensitivities"] if x["case"] == "Tenant-profile case")
        self.assertEqual(s["lease_up_dt"], 15.0)

    def test_override_governs_only_above_nine(self):
        d = copy.deepcopy(DX); d["assumed_close"] = "2027-09-13"   # 18.0 months -> 9.0
        R = T.run(d, CAT)
        self.assertEqual(R["marketing"]["leaseup_override_months"], 9.0)
        self.assertFalse(any(s.get("governs_base") for s in R["sensitivities"]))
        self.assertTrue(any(s.get("lease_up_dt") == 12 and "governs_base" not in s for s in R["sensitivities"]))
        d["assumed_close"] = "2027-09-19"                          # 18.2 months -> 9.1
        R = T.run(d, CAT)
        self.assertEqual(R["marketing"]["leaseup_override_months"], 9.1)
        self.assertTrue(any(s.get("governs_base") is True and s["lease_up_dt"] == 9.1 for s in R["sensitivities"]))

    def test_band_edges_lower(self):
        for sc, b in ((45, "MEDIUM"), (44, "MEDIUM-LOW"), (30, "MEDIUM-LOW"), (29, "LOW"), (15, "LOW"), (14, "VERY LOW")):
            self.assertEqual(T.band(sc), b, sc)

    def test_door_and_office_components(self):
        b = demand(clear_ft=30, residential_adjacent=False, open_zoning_case=False)["building"]
        self.assertEqual(T.fit(b, prof())[0], 100)
        self.assertEqual(T.fit(b, prof(sf_per_door=[100, 200]))[0], 87)     # doors 15 -> 5 of 75
        self.assertEqual(T.fit(b, prof(office_pct=[0.5, 0.9]))[0], 92)      # office 10 -> 4 of 75

    # --- CLI --xlsx and 11: all-or-nothing outputs ---
    def _demand_file(self):
        tmp = tempfile.mkdtemp(); p = os.path.join(tmp, "d.json")
        with open(p, "w") as fh: json.dump(DX, fh)
        return tmp, p

    def test_cli_xlsx_writes_standalone(self):
        from openpyxl import load_workbook
        tmp, p = self._demand_file(); out = os.path.join(tmp, "td.xlsx")
        self.assertEqual(run_cli("tenant_demand.py", p, "--xlsx", out), 0)
        self.assertEqual(load_workbook(out).sheetnames, ["Tenant_Demand"])
        self.assertEqual(sorted(os.listdir(tmp)), ["d.json", "td.xlsx"])

    def test_cli_xlsx_refuses_model_and_writes_nothing(self):
        from openpyxl import Workbook
        tmp, p = self._demand_file(); model = os.path.join(tmp, "model.xlsx"); md_out = os.path.join(tmp, "m.md")
        wb = Workbook(); wb.active.title = "Inputs"; wb.save(model)
        with open(model, "rb") as fh: before = fh.read()
        self.assertEqual(run_cli("tenant_demand.py", p, "--xlsx", model, "--md", md_out), 2)
        with open(model, "rb") as fh: self.assertEqual(fh.read(), before)
        self.assertFalse(os.path.exists(md_out))
        self.assertEqual(sorted(os.listdir(tmp)), ["d.json", "model.xlsx"])

    def test_cli_output_failure_removes_partial_outputs(self):
        tmp, p = self._demand_file(); out = os.path.join(tmp, "td.xlsx"); js = os.path.join(tmp, "r.json")
        self.assertEqual(run_cli("tenant_demand.py", p, "--xlsx", out, "--json", js, "--md", tmp), 2)
        self.assertEqual(sorted(os.listdir(tmp)), ["d.json"])   # no xlsx, no json, no .partial files

    def test_cli_failure_leaves_existing_output_untouched(self):
        from openpyxl import Workbook, load_workbook
        tmp, p = self._demand_file(); out = os.path.join(tmp, "td.xlsx")
        wb = Workbook(); wb.active.title = "Tenant_Demand"; wb.active["A1"] = "previous run"; wb.save(out)
        self.assertEqual(run_cli("tenant_demand.py", p, "--xlsx", out, "--md", tmp), 2)
        self.assertEqual(load_workbook(out)["Tenant_Demand"]["A1"].value, "previous run")
        self.assertEqual(sorted(os.listdir(tmp)), ["d.json", "td.xlsx"])


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as fh: json.dump(obj, fh, ensure_ascii=False)


class Rule16Round4(unittest.TestCase):
    def cli(self, d, *extra, env=None):
        tmp = tempfile.mkdtemp(); p = os.path.join(tmp, "f.json"); write_json(p, d)
        e = dict(os.environ); e.update(env or {})
        return subprocess.run([sys.executable, os.path.join(H, "flyer_tieout.py"), p, *extra], capture_output=True, env=e).returncode, tmp

    # --- H2: encoding ---
    def test_cp1252_console_does_not_crash(self):
        env = {"PYTHONIOENCODING": "cp1252"}
        hard = facts({"building_sf": 36000}, None, [doc("OM \u0141\u00f3d\u017a", ("building_sf", 30000, 1), ("power", "400A \u2032 \u2265", 1))])
        rc, _ = self.cli(hard, env=env); self.assertEqual(rc, 2)
        flag = facts({"building_sf": 36000}, None, [doc("OM \u0141\u00f3d\u017a", ("building_sf", 35200, 1), ("power", "\u2265 400A", 1))])
        rc, _ = self.cli(flag, env=env); self.assertEqual(rc, 1)   # printed, not crashed

    def test_md_written_utf8(self):
        flag = facts({"building_sf": 36000}, None, [doc("OM \u0141\u00f3d\u017a", ("building_sf", 35200, 1))])
        tmp = tempfile.mkdtemp(); p = os.path.join(tmp, "f.json"); out = os.path.join(tmp, "o.md"); write_json(p, flag)
        rc = subprocess.run([sys.executable, os.path.join(H, "flyer_tieout.py"), p, "--md", out], capture_output=True,
                            env=dict(os.environ, PYTHONIOENCODING="cp1252")).returncode
        self.assertEqual(rc, 1)
        with open(out, encoding="utf-8") as fh: self.assertIn("\u0141\u00f3d\u017a", fh.read())

    # --- M1: non-finite numbers ---
    def test_nan_and_inf_rejected(self):
        for v in ("NaN", "nan", "inf", float("nan"), float("inf"), "36,000", True):
            with self.assertRaises(ValueError, msg=repr(v)):
                F.run(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", v, 1))]))
        with self.assertRaises(ValueError):
            F.run(facts({"building_sf": float("nan")}, None, [doc("OM", ("building_sf", 36000, 1))]))
        tmp = tempfile.mkdtemp(); p = os.path.join(tmp, "f.json")
        raw = json.dumps(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 1, 1))])).replace('"value": 1,', '"value": NaN,')
        self.assertIn("NaN", raw)
        with open(p, "w", encoding="utf-8") as fh: fh.write(raw)
        self.assertEqual(subprocess.run([sys.executable, os.path.join(H, "flyer_tieout.py"), p], capture_output=True).returncode, 2)

    # --- M2: page labels ---
    def test_county_side_without_page_counts_zero(self):
        r = F.run(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, None), ("building_sf", 34000, 4))]))
        self.assertEqual(r["status"], "HARD-STOP")

    def test_contradicting_fact_without_page_never_excluded(self):
        r = F.run(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, 3), ("building_sf", 34000, None))]))
        self.assertEqual(r["status"], "HARD-STOP")

    def test_page_labels_normalized(self):
        same = F.run(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, "p.3"), ("building_sf", 36000, 3),
                                                               ("building_sf", 34000, 4), ("building_sf", 34000, 5))]))
        self.assertEqual(same["status"], "HARD-STOP")   # "p.3" and 3 are one page: 2 contradicting vs 1
        two = F.run(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, "p.3"), ("building_sf", 36000, "Page 6"),
                                                              ("building_sf", 34000, "p.4"))]))
        self.assertEqual(two["status"], "FLAG")
        self.assertEqual(F.page_key({"page": "p.02"}), "2"); self.assertIsNone(F.page_key({"page": "cover"}))

    # --- L2: all contradicting pages together ---
    def test_several_wrong_figures_counted_together(self):
        r = F.run(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 34000, 1), ("building_sf", 31000, 2),
                                                            ("building_sf", 28000, 3), ("building_sf", 36000, 4),
                                                            ("building_sf", 36000, 5))]))
        self.assertEqual(r["status"], "HARD-STOP")

    # --- M3: secondary zoning ---
    def test_secondary_zoning_never_compared(self):
        r = F.run(facts({"zoning": "M"}, {"zoning": "M-1 Light Industrial"}, [doc("OM", ("zoning", "M", 1))]))
        self.assertEqual(r["status"], "PASS"); self.assertFalse(r["t2_cap"])

    # --- L5: null record zoning ---
    def test_null_record_zoning_caps_only_with_document_zoning(self):
        r = F.run(facts({"building_sf": 36000, "zoning": None}, None, [doc("OM", ("building_sf", 36000, 1))]))
        self.assertEqual(r["status"], "FLAG"); self.assertFalse(r["t2_cap"])
        self.assertFalse(any(F.ZONING_CAP in x["basis"] for x in r["rows"]))
        r = F.run(facts({"building_sf": 36000, "zoning": None}, None, [doc("OM", ("building_sf", 36000, 1), ("zoning", "M", 1))]))
        self.assertTrue(r["t2_cap"])
        self.assertTrue(all("_cap" not in x for x in r["rows"]))

    # --- L1: all-or-nothing outputs ---
    def test_outputs_all_or_nothing_read_only(self):
        import stat
        d = facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, 1))])
        tmp = tempfile.mkdtemp(); p = os.path.join(tmp, "f.json"); write_json(p, d)
        md_out, js_out = os.path.join(tmp, "o.md"), os.path.join(tmp, "o.json")
        for q in (md_out, js_out):
            with open(q, "w", encoding="utf-8") as fh: fh.write("old")
        os.chmod(js_out, stat.S_IREAD)
        try:
            rc = subprocess.run([sys.executable, os.path.join(H, "flyer_tieout.py"), p, "--md", md_out, "--json", js_out], capture_output=True).returncode
        finally:
            os.chmod(js_out, stat.S_IREAD | stat.S_IWRITE)
        self.assertEqual(rc, 2)
        with open(md_out, encoding="utf-8") as fh: self.assertEqual(fh.read(), "old")
        self.assertEqual(sorted(os.listdir(tmp)), ["f.json", "o.json", "o.md"])

    def test_non_numeric_rejected_without_reference(self):
        # no county or secondary figure, so nothing would ever call float() on it: validate must reject it
        with self.assertRaises(ValueError):
            F.run(facts(None, None, [doc("OM", ("docks", "three", 1))]))

    def test_new_outputs_removed_when_a_replace_fails(self):
        from unittest import mock
        d = facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, 1))])
        tmp = tempfile.mkdtemp(); p = os.path.join(tmp, "f.json"); write_json(p, d)
        md_out, js_out = os.path.join(tmp, "o.md"), os.path.join(tmp, "o.json")
        real = os.replace
        def flaky(src, dst):
            if dst == js_out: raise OSError("simulated failure")
            return real(src, dst)
        with mock.patch.object(F.os, "replace", flaky), mock.patch("sys.stdout", new=open(os.devnull, "w", encoding="utf-8")):
            rc = F.main([p, "--md", md_out, "--json", js_out])
        self.assertEqual(rc, 2)
        self.assertEqual(sorted(os.listdir(tmp)), ["f.json"])   # the md this run placed is removed

    def test_outputs_restored_when_a_replace_fails(self):
        from unittest import mock
        d = facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, 1))])
        tmp = tempfile.mkdtemp(); p = os.path.join(tmp, "f.json"); write_json(p, d)
        md_out, js_out = os.path.join(tmp, "o.md"), os.path.join(tmp, "o.json")
        with open(md_out, "w", encoding="utf-8") as fh: fh.write("old")
        real = os.replace
        def flaky(src, dst):
            if dst == js_out: raise OSError("simulated failure")
            return real(src, dst)
        with mock.patch.object(F.os, "replace", flaky), mock.patch("sys.stdout", new=open(os.devnull, "w", encoding="utf-8")):
            rc = F.main([p, "--md", md_out, "--json", js_out])
        self.assertEqual(rc, 2)
        with open(md_out, encoding="utf-8") as fh: self.assertEqual(fh.read(), "old")
        self.assertEqual(sorted(os.listdir(tmp)), ["f.json", "o.md"])


class Rule17Round4(unittest.TestCase):
    def mk(self, events, **kw):
        d = copy.deepcopy(DX); d["marketing"] = events; d.update(kw); return d

    # --- H1: union of listing windows, resets only at lease_signed / sale_closed ---
    def test_one_day_repost_keeps_history(self):
        d = self.mk([{"date": "2024-01-01", "party": "A", "type": "lease", "end": "2025-12-31", "source": "s"},
                     {"date": "2026-01-01", "party": "A", "type": "lease", "source": "s"}], as_of="2026-03-01", assumed_close="2026-06-01")
        R = T.run(d, CAT); m = R["marketing"]
        self.assertEqual(m["first_lease_listing"], "2024-01-01")
        self.assertEqual(m["months_marketed_through_close"], 28.9); self.assertEqual(m["leaseup_override_months"], 14.5)   # 28.9 / 2 = 14.45, half-up (was 14.4 under round())
        self.assertTrue(any(s.get("governs_base") is True for s in R["sensitivities"]))

    def test_same_day_repost_not_double_counted(self):
        d = self.mk([{"date": "2024-01-01", "party": "A", "type": "lease", "end": "2025-12-31", "source": "s"},
                     {"date": "2025-12-31", "party": "A", "type": "lease", "source": "s"}], as_of="2026-03-01", assumed_close="2026-06-01")
        m = T.run(d, CAT)["marketing"]
        self.assertEqual(m["months_marketed_through_close"], 29.0)   # one window 2024-01-01 .. 2026-06-01
        self.assertEqual(m["months_on_lease_market"], 26.0)

    def test_lease_signed_resets_history(self):
        d = self.mk([{"date": "2019-01-01", "party": "A", "type": "lease", "end": "2019-06-01", "source": "s"},
                     {"date": "2019-07-01", "party": "T", "type": "lease_signed", "source": "s"},
                     {"date": "2026-05-01", "party": "A", "type": "lease", "source": "s"}])
        R = T.run(d, CAT); m = R["marketing"]
        self.assertEqual(m["first_lease_listing"], "2026-05-01"); self.assertEqual(m["months_on_lease_market"], 3.7)
        self.assertFalse(m["lease_signed"]); self.assertEqual(m["marketing_reset"], "lease_signed 2019-07-01")
        self.assertTrue(any("Earlier lease signed 2019-07-01" in f for f in R["flags"]))

    def test_sale_closed_resets_history(self):
        d = self.mk([{"date": "2019-01-01", "party": "A", "type": "lease", "end": "2019-06-01", "source": "s"},
                     {"date": "2021-01-16", "party": "x", "type": "sale_closed", "source": "s"},
                     {"date": "2026-05-01", "party": "A", "type": "lease", "source": "s"}])
        R = T.run(d, CAT); m = R["marketing"]
        self.assertEqual(m["first_lease_listing"], "2026-05-01"); self.assertEqual(m["months_on_lease_market"], 3.7)
        self.assertFalse(any("Earlier lease signed" in f for f in R["flags"]))

    def test_signed_lease_caps_open_listing(self):
        d = self.mk([{"date": "2026-03-14", "party": "A", "type": "lease", "source": "s"},
                     {"date": "2026-05-14", "party": "T", "type": "lease_signed", "source": "s"}])
        m = T.run(d, CAT)["marketing"]
        self.assertTrue(m["lease_signed"]); self.assertEqual(m["months_on_lease_market"], 2.0)
        self.assertEqual(m["months_marketed_through_close"], 2.0)

    def test_inquiry_flag_uses_listed_time(self):
        d = self.mk([{"date": "2024-01-01", "party": "A", "type": "lease", "end": "2024-02-15", "source": "s"},
                     {"date": "2026-07-23", "party": "A", "type": "lease", "source": "s"}])
        R = T.run(d, CAT)
        self.assertLess(R["marketing"]["months_on_lease_market"], 3)
        self.assertFalse(any("inquiry/tour log" in f for f in R["flags"]))

    # --- dual offering ---
    def test_dual_via_different_terms_without_overlap(self):
        d = self.mk([{"date": "2026-01-01", "party": "A", "type": "lease", "end": "2026-02-01", "terms": "NNN 8.00", "source": "s"},
                     {"date": "2026-05-01", "party": "B", "type": "lease", "terms": "gross 9.00", "source": "s"}])
        R = T.run(d, CAT)
        self.assertEqual(R["marketing"]["dual_lease_basis"], ["different terms"])
        f = next(f for f in R["flags"] if f.startswith("Two parties"))
        self.assertIn("(different terms: A: NNN 8.00; B: gross 9.00)", f)

    def test_terms_differing_in_case_or_spacing_are_equal(self):
        d = self.mk([{"date": "2026-01-01", "party": "A", "type": "lease", "end": "2026-02-01", "terms": "NNN  8.00", "source": "s"},
                     {"date": "2026-05-01", "party": "B", "type": "lease", "terms": "nnn 8.00", "source": "s"}])
        self.assertFalse(T.run(d, CAT)["marketing"]["dual_lease_offering"])

    def test_one_party_changing_terms_is_not_dual(self):
        d = self.mk([{"date": "2026-01-01", "party": "A", "type": "lease", "terms": "NNN 9.00", "source": "s"},
                     {"date": "2026-05-01", "party": " a ", "type": "lease", "terms": "NNN 8.00", "source": "s"}])
        self.assertFalse(T.run(d, CAT)["marketing"]["dual_lease_offering"])

    # --- M5: same-day sale_closed and ask ---
    def test_same_day_ask_and_sale_closed_excluded(self):
        d = self.mk([{"date": "2026-02-21", "party": "B", "type": "sale", "price": 4600000, "source": "s"},
                     {"date": "2026-02-21", "party": "x", "type": "sale_closed", "source": "s"},
                     {"date": "2026-06-11", "party": "B", "type": "sale", "price": 4430000, "source": "s"},
                     {"date": "2026-08-23", "party": "B", "type": "sale", "price": 4030000, "source": "s"}])
        m = T.run(d, CAT)["marketing"]
        self.assertEqual([p for _, p in m["ask_history"]], [4430000, 4030000])
        self.assertAlmostEqual(m["ask_change"], 4030000 / 4430000 - 1)

    # --- L4: labels ---
    def test_memo_and_workbook_labels(self):
        R = T.run(DX, CAT); self.assertIn("since current owner's first ask", T.md(R))
        from openpyxl import load_workbook
        d = self.mk([{"date": "2019-05-01", "party": "T", "type": "lease_signed", "source": "s"}])
        out = os.path.join(tempfile.mkdtemp(), "t.xlsx"); T.xlsx(T.run(d, CAT), out)
        ws = load_workbook(out)["Tenant_Demand"]
        self.assertEqual(ws["B7"].value, "no (no lease listing; lease_signed on record)")

    # --- H2 / M4 / L1: CLI ---
    def demand_file(self, data=None):
        tmp = tempfile.mkdtemp(); p = os.path.join(tmp, "d.json"); write_json(p, data or DX); return tmp, p

    def test_cp1252_console_and_utf8_files(self):
        d = copy.deepcopy(DX); d["building"]["name"] = "\u0141\u00f3d\u017a \u2265 16\u2032"
        d["marketing"][2]["party"] = "\u0141\u00f3d\u017a broker \u2265 16\u2032"
        tmp, p = self.demand_file(d); out = os.path.join(tmp, "o.md")
        rc = subprocess.run([sys.executable, os.path.join(H, "tenant_demand.py"), p, "--md", out], capture_output=True,
                            env=dict(os.environ, PYTHONIOENCODING="cp1252")).returncode
        self.assertEqual(rc, 0)
        with open(out, encoding="utf-8") as fh: self.assertIn("Łódź broker ≥ 16′", fh.read())

    def test_read_only_second_destination(self):
        import stat
        from openpyxl import Workbook, load_workbook
        tmp, p = self.demand_file(); out = os.path.join(tmp, "td.xlsx"); md_out = os.path.join(tmp, "o.md")
        wb = Workbook(); wb.active.title = "Tenant_Demand"; wb.active["A1"] = "previous run"; wb.save(out)
        with open(md_out, "w", encoding="utf-8") as fh: fh.write("old")
        os.chmod(md_out, stat.S_IREAD)
        try:
            rc = subprocess.run([sys.executable, os.path.join(H, "tenant_demand.py"), p, "--xlsx", out, "--md", md_out], capture_output=True).returncode
        finally:
            os.chmod(md_out, stat.S_IREAD | stat.S_IWRITE)
        self.assertEqual(rc, 2)
        self.assertEqual(load_workbook(out)["Tenant_Demand"]["A1"].value, "previous run")
        self.assertEqual(sorted(os.listdir(tmp)), ["d.json", "o.md", "td.xlsx"])

    def test_new_outputs_removed_when_a_replace_fails(self):
        from unittest import mock
        tmp, p = self.demand_file(); out = os.path.join(tmp, "td.xlsx"); md_out = os.path.join(tmp, "o.md")
        real = os.replace
        def flaky(src, dst):
            if dst == md_out: raise OSError("simulated failure")
            return real(src, dst)
        with mock.patch.object(T.os, "replace", flaky), mock.patch("sys.stdout", new=open(os.devnull, "w", encoding="utf-8")):
            rc = T.main([p, "--xlsx", out, "--md", md_out])
        self.assertEqual(rc, 2)
        self.assertEqual(sorted(os.listdir(tmp)), ["d.json"])   # the xlsx this run placed is removed

    def test_backups_restored_when_a_replace_fails(self):
        from unittest import mock
        from openpyxl import Workbook, load_workbook
        tmp, p = self.demand_file(); out = os.path.join(tmp, "td.xlsx"); md_out = os.path.join(tmp, "o.md")
        wb = Workbook(); wb.active.title = "Tenant_Demand"; wb.active["A1"] = "previous run"; wb.save(out)
        real = os.replace
        def flaky(src, dst):
            if dst == md_out: raise OSError("simulated failure")
            return real(src, dst)
        with mock.patch.object(T.os, "replace", flaky), mock.patch("sys.stdout", new=open(os.devnull, "w", encoding="utf-8")):
            rc = T.main([p, "--xlsx", out, "--md", md_out])
        self.assertEqual(rc, 2)
        self.assertEqual(load_workbook(out)["Tenant_Demand"]["A1"].value, "previous run")
        self.assertEqual(sorted(os.listdir(tmp)), ["d.json", "td.xlsx"])


class Round5(unittest.TestCase):
    # --- 1: a page-less contradicting fact voids the typo exception ---
    def test_pageless_contradicting_fact_voids_exception(self):
        for third in (None, "cover"):
            r = F.run(facts({"building_sf": 20000}, None, [doc("OM", ("building_sf", 20000, 1), ("building_sf", 15000, 2),
                                                                ("building_sf", 19500, third))]))
            self.assertEqual(r["status"], "HARD-STOP", third)
        ok = F.run(facts({"building_sf": 20000}, None, [doc("OM", ("building_sf", 20000, 1), ("building_sf", 15000, 2))]))
        self.assertEqual(ok["status"], "FLAG")   # the ratified one-against-one case still holds

    # --- 2: listings open across a sale_closed carry over ---
    def test_open_listing_carries_across_sale(self):
        d = copy.deepcopy(DX); d["as_of"] = "2026-08-23"; d["assumed_close"] = "2026-11-21"
        d["marketing"] = [{"date": "2024-01-02", "party": "Broker A", "type": "lease", "source": "s"},
                          {"date": "2024-06-01", "party": "x", "type": "sale_closed", "source": "s"}]
        R = T.run(d, CAT); m = R["marketing"]
        self.assertEqual(m["first_lease_listing"], "2024-06-01")
        self.assertEqual(m["months_marketed_through_close"], 29.7); self.assertEqual(m["leaseup_override_months"], 14.9)
        self.assertTrue(any("inquiry/tour log" in f for f in R["flags"]))
        self.assertTrue(any(s.get("governs_base") is True for s in R["sensitivities"]))

    def test_listing_ending_after_sale_carries_clipped(self):
        d = copy.deepcopy(DX)
        d["marketing"] = [{"date": "2024-01-02", "party": "A", "type": "lease", "end": "2024-09-01", "source": "s"},
                          {"date": "2024-06-01", "party": "x", "type": "sale_closed", "source": "s"},
                          {"date": "2026-05-01", "party": "A", "type": "lease", "source": "s"}]
        m = T.run(d, CAT)["marketing"]
        self.assertEqual(m["months_on_lease_market"], 6.8)   # 92 days (06-01..09-01) + 114 days (05-01..08-23)
        d["marketing"][0]["end"] = "2024-05-15"              # ended before the sale: not carried
        self.assertEqual(T.run(d, CAT)["marketing"]["months_on_lease_market"], 3.7)

    def test_lease_signed_ends_open_listing(self):
        d = copy.deepcopy(DX)
        d["marketing"] = [{"date": "2024-01-02", "party": "A", "type": "lease", "source": "s"},
                          {"date": "2024-06-01", "party": "T", "type": "lease_signed", "source": "s"},
                          {"date": "2026-05-01", "party": "B", "type": "lease", "source": "s"}]
        m = T.run(d, CAT)["marketing"]
        self.assertEqual(m["first_lease_listing"], "2026-05-01"); self.assertEqual(m["months_on_lease_market"], 3.7)
        self.assertFalse(m["dual_lease_offering"])

    # --- 3: a null secondary zoning is never a row ---
    def test_null_secondary_zoning_no_row(self):
        r = F.run(facts({"zoning": "M"}, {"zoning": None}, [doc("OM", ("zoning", "M", 1))]))
        self.assertEqual(r["rows"], []); self.assertFalse(r["t2_cap"]); self.assertEqual(r["status"], "PASS")
        r = F.run(facts({"building_sf": 36000}, {"office_sf": None}, [doc("OM", ("building_sf", 36000, 1))]))
        self.assertEqual([x["check"] for x in r["rows"]], ["DATA-GAP"])   # other null secondaries still are

    # --- 4: page_key takes the leading integer ---
    def test_page_key_leading_integer(self):
        for v, k in ((2, "2"), (2.0, "2"), ("p.2", "2"), ("Page 1 of 4", "1"), ("p.02", "2"), ("12-13", "12")):
            self.assertEqual(F.page_key({"page": v}), k, v)
        for v in (None, "cover", 2.5, True, float("nan")):
            self.assertIsNone(F.page_key({"page": v}), v)

    def test_page_of_n_is_one_page(self):
        # "Page 1 of 4" and 1 are the same page: one county page against two contradicting pages -> no exception
        r = F.run(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, "Page 1 of 4"), ("building_sf", 36000, 1),
                                                            ("building_sf", 34000, "Page 2 of 4"), ("building_sf", 34000, 3))]))
        self.assertEqual(r["status"], "HARD-STOP")

    # --- 5a: half-up override, same in xlsx and md/json ---
    def test_half_up_override(self):
        self.assertEqual(T.half_up(14.45), 14.5); self.assertEqual(T.half_up(14.85), 14.9); self.assertEqual(T.half_up(14.44), 14.4)
        d = copy.deepcopy(DX); d["assumed_close"] = "2028-09-12"
        R = T.run(d, CAT)
        self.assertIn(f"**{R['marketing']['leaseup_override_months']} months**", T.md(R))

    # --- 5b: building and price numerics ---
    def test_tenant_rejects_bad_numerics(self):
        for k in ("sf", "clear_ft", "docks", "drive_ins", "office_sf", "land_ac", "yard_ac", "year_built"):
            for v in (float("nan"), float("inf"), True, "36000"):
                d = copy.deepcopy(DX); d["building"][k] = v
                with self.assertRaises(ValueError, msg=f"{k}={v!r}"): T.run(d, CAT)
        for k in ("price", "rent"):
            for v in (float("nan"), "4.6M", False):
                d = copy.deepcopy(DX); d["marketing"][1][k] = v
                with self.assertRaises(ValueError, msg=f"{k}={v!r}"): T.run(d, CAT)
        tmp = tempfile.mkdtemp(); p = os.path.join(tmp, "d.json")
        raw = json.dumps(DX).replace('"clear_ft": 16.5', '"clear_ft": NaN'); self.assertIn("NaN", raw)
        with open(p, "w", encoding="utf-8") as fh: fh.write(raw)
        self.assertEqual(subprocess.run([sys.executable, os.path.join(H, "tenant_demand.py"), p], capture_output=True).returncode, 2)

    # --- 5c: a document with no facts ---
    def test_document_with_no_facts_rejected(self):
        d = facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, 1)), {"source": "Flyer", "facts": []}])
        with self.assertRaises(ValueError): F.run(d)
        tmp = tempfile.mkdtemp(); p = os.path.join(tmp, "f.json"); write_json(p, d)
        self.assertEqual(subprocess.run([sys.executable, os.path.join(H, "flyer_tieout.py"), p], capture_output=True).returncode, 2)


class Round6(unittest.TestCase):
    # --- C1: the contradiction must sit on another page ---
    def test_same_page_contradiction_is_not_a_typo(self):
        r = F.run(facts({"building_sf": 36000}, None, [doc("Flyer", ("building_sf", 36000, 1), ("building_sf", 50000, 1))]))
        self.assertEqual(r["status"], "HARD-STOP")
        r = F.run(facts({"building_sf": 36000}, None, [doc("Flyer", ("building_sf", 36000, "p.3"), ("building_sf", 50000, 3))]))
        self.assertEqual(r["status"], "HARD-STOP")
        r = F.run(facts({"building_sf": 36000}, None, [doc("Flyer", ("building_sf", 36000, "p.3"), ("building_sf", 50000, 4))]))
        self.assertEqual(r["status"], "FLAG")   # other page: the ratified exception still applies

    # --- C2: page labels ---
    def test_multi_number_page_label_rejected(self):
        for label in ("2026 OM p.1", "p.1-2", "v2 page 3"):
            with self.assertRaises(ValueError, msg=label):
                F.run(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, label))]))
        tmp = tempfile.mkdtemp(); pth = os.path.join(tmp, "f.json")
        write_json(pth, facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, "2026 OM p.1"))]))
        r = subprocess.run([sys.executable, os.path.join(H, "flyer_tieout.py"), pth], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 2); self.assertIn("bare page number", r.stderr)

    def test_single_number_and_n_of_m_labels_allowed(self):
        for label, key in (("p.2", "2"), ("Page 2", "2"), ("2", "2"), ("Page 1 of 4", "1"), ("1 OF 4", "1"), ("p. 3 of 12", "3")):
            F.run(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, label))]))
            self.assertEqual(F.page_key({"page": label}), key, label)

    # --- C3: markdown table safety ---
    def test_md_cells_escape_pipes(self):
        r = F.run(facts(None, None, [doc("OM A", ("building_sf", 36000, 1)), doc("OM B", ("building_sf", 30000, 1))]))
        pooled = next(x for x in r["rows"] if x["check"] == "POOLED (Rule 6)")
        self.assertIn("abs(max - min) / min", pooled["basis"]); self.assertNotIn("|max", pooled["basis"])
        r = F.run(facts({"power": "400A"}, None, [doc("OM | flyer", ("power", "200A | 3-phase\nnew", 1))]))
        text = F.md(r)
        for line in text.splitlines():
            if line.startswith("| power"):
                self.assertEqual(line.count("|") - line.count("\\|"), 10, line)   # 9 cells -> 10 unescaped pipes

    # --- C4: lease superseded by a sale ---
    def test_lease_superseded_by_sale_wording(self):
        d = copy.deepcopy(DX)
        d["marketing"] = [{"date": "2024-01-02", "party": "A", "type": "lease", "source": "s"},
                          {"date": "2024-06-01", "party": "T", "type": "lease_signed", "source": "s"},
                          {"date": "2025-03-01", "party": "x", "type": "sale_closed", "source": "s"}]
        R = T.run(d, CAT)
        self.assertTrue(R["marketing"]["leaseup_override_governs"]); self.assertFalse(R["marketing"]["lease_signed"])
        self.assertTrue(any(f.startswith("Lease signed 2024-06-01 superseded by recorded sale 2025-03-01; no lease listing since the sale")
                            for f in R["flags"]))
        self.assertFalse(any("before the current lease marketing" in f for f in R["flags"]))
        d["marketing"].append({"date": "2026-05-01", "party": "A", "type": "lease", "source": "s"})
        R = T.run(d, CAT)
        self.assertTrue(any("Earlier lease signed 2024-06-01, before the current lease marketing" in f for f in R["flags"]))

    # --- C6: dedupe key includes the check ---
    def test_same_named_documents_keep_every_check(self):
        r = F.run(facts({"building_sf": 36000}, {"building_sf": 36000},
                        [doc("OM", ("building_sf", 30000, 1)), doc("OM", ("building_sf", 30000, 1))]))
        checks = sorted({x["check"] for x in r["rows"] if x["status"] == "HARD-STOP"})
        self.assertEqual(checks, ["POOLED (Rule 6)", "RECORD", "SECONDARY"])
        r = F.run({"record": {"source": "OM p.1", "fields": {"building_sf": 36000}},
                   "secondary": [{"source": "x", "fields": {"building_sf": 36000}}],
                   "documents": [doc("OM", ("building_sf", 30000, 1))]})
        self.assertIn("RECORD", {x["check"] for x in r["rows"]})

    def test_dedupe_does_not_merge_checks_with_equal_keys(self):
        # RECORD and SECONDARY rows with the same field/document/stated/reference text must both survive
        r = F.run({"record": {"source": "src", "fields": {"building_sf": 36000}},
                   "secondary": [{"source": "src", "fields": {"building_sf": 36000}}],
                   "documents": [doc("OM", ("building_sf", 30000, 1))]})
        self.assertEqual(sorted(x["check"] for x in r["rows"] if x["document"] == "OM p.1"), ["RECORD", "SECONDARY"])

    # --- C7: question fields ---
    def test_office_and_drive_in_size_in_questions(self):
        r = F.run(facts({"office_sf": 4000}, {"drive_in_size": "12'"}, [doc("OM", ("office_sf", 6000, 1), ("drive_in_size", "14'", 1))]))
        self.assertTrue(any(q.startswith("office_sf:") for q in r["questions"]))
        self.assertTrue(any(q.startswith("drive_in_size:") for q in r["questions"]))


class Round7(unittest.TestCase):
    # --- C1: page type ---
    def test_page_must_be_scalar(self):
        for page in ([3, 4], {"n": 3}, True, 2.5, float("nan"), float("inf")):
            with self.assertRaises(ValueError, msg=repr(page)):
                F.run(facts({"building_sf": 50000}, None, [doc("OM", ("building_sf", 50000, 1), ("building_sf", 40000, page))]))
        for page in (None, 3, 3.0, "p.3"):
            F.run(facts({"building_sf": 50000}, None, [doc("OM", ("building_sf", 50000, page))]))
        tmp = tempfile.mkdtemp(); pth = os.path.join(tmp, "f.json")
        write_json(pth, facts({"building_sf": 50000}, None, [doc("OM", ("building_sf", 50000, 1), ("building_sf", 40000, [3, 4]))]))
        self.assertEqual(subprocess.run([sys.executable, os.path.join(H, "flyer_tieout.py"), pth], capture_output=True).returncode, 2)

    def test_non_numeric_record_value_rejected_even_when_unused(self):
        # a record figure no document states is never compared, so only validate() can catch it
        with self.assertRaises(ValueError):
            F.run(facts({"building_sf": 36000, "docks": "three"}, None, [doc("OM", ("building_sf", 36000, 1))]))
        with self.assertRaises(ValueError):
            F.run(facts({"building_sf": 36000}, {"clear_ft": "tall"}, [doc("OM", ("building_sf", 36000, 1))]))

    # --- C2: same-day lease_signed and sale_closed ---
    def test_same_day_sale_sorts_after_lease_signed(self):
        listing = {"date": "2024-01-02", "party": "A", "type": "lease", "source": "s"}
        signed = {"date": "2024-06-01", "party": "T", "type": "lease_signed", "source": "s"}
        sale = {"date": "2024-06-01", "party": "x", "type": "sale_closed", "source": "s"}
        for order in ([listing, signed, sale], [listing, sale, signed]):
            d = copy.deepcopy(DX); d["marketing"] = copy.deepcopy(order)
            R = T.run(d, CAT); m = R["marketing"]
            self.assertTrue(m["leaseup_override_governs"], [e["type"] for e in order])
            self.assertFalse(m["lease_signed"]); self.assertEqual(m["marketing_reset"], "sale_closed 2024-06-01")
            self.assertEqual([e["type"] for e in R["timeline"]], ["lease", "lease_signed", "sale_closed"])
            self.assertTrue(any("superseded by recorded sale 2024-06-01" in f for f in R["flags"]))

    # --- C3: party is required ---
    def test_event_party_required(self):
        for bad in (None, "", "   "):
            d = copy.deepcopy(DX)
            d["marketing"][0] = {"date": "2021-01-16", "type": "sale_closed", "source": "county"}
            if bad is not None: d["marketing"][0]["party"] = bad
            with self.assertRaises(ValueError): T.run(d, CAT)
        tmp = tempfile.mkdtemp(); pth = os.path.join(tmp, "d.json")
        d = copy.deepcopy(DX); del d["marketing"][0]["party"]; write_json(pth, d)
        self.assertEqual(subprocess.run([sys.executable, os.path.join(H, "tenant_demand.py"), pth], capture_output=True).returncode, 2)

    # --- C4: same-named documents keep their own rows ---
    def test_same_named_documents_rows_kept_per_document(self):
        r = F.run(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 30000, 1)), doc("OM", ("building_sf", 30000, 1))]))
        self.assertEqual(len([x for x in r["rows"] if x["check"] == "RECORD"]), 2)
        self.assertTrue(all("_doc" not in x and "_cap" not in x for x in r["rows"]))
        one = F.run(facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 30000, 1), ("building_sf", 30000, 1))]))
        self.assertEqual(len([x for x in one["rows"] if x["check"] == "RECORD"]), 1)   # same document still dedupes

    # --- C8: numeric fields compare as numbers ---
    def test_numeric_string_and_number_not_internal(self):
        r = F.run(facts({"building_sf": 50000}, None, [doc("OM", ("building_sf", "50000", 1), ("building_sf", 50000, 2),
                                                            ("building_sf", 50000.0, 3))]))
        self.assertEqual(r["status"], "PASS"); self.assertFalse(any(x["check"] == "INTERNAL" for x in r["rows"]))
        r = F.run(facts({"drive_in_size": "14'"}, None, [doc("OM", ("drive_in_size", "14'", 1), ("drive_in_size", "14' ", 2))]))
        self.assertTrue(any(x["check"] == "INTERNAL" for x in r["rows"]))   # text fields still compare as text


class Round8(unittest.TestCase):
    # --- 1: --md/--json destinations ---
    def test_flyer_refuses_spreadsheet_or_input_destination(self):
        tmp = tempfile.mkdtemp(); pth = os.path.join(tmp, "f.json")
        write_json(pth, facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, 1))]))
        with open(pth, encoding="utf-8") as fh: before = fh.read()
        for flag, dst in (("--md", "model.xlsx"), ("--json", "model.XLSM"), ("--md", "old.xls"), ("--md", pth), ("--json", pth)):
            out = dst if os.path.isabs(dst) else os.path.join(tmp, dst)
            rc = subprocess.run([sys.executable, os.path.join(H, "flyer_tieout.py"), pth, flag, out], capture_output=True).returncode
            self.assertEqual(rc, 2, (flag, dst))
        with open(pth, encoding="utf-8") as fh: self.assertEqual(fh.read(), before)
        self.assertEqual(os.listdir(tmp), ["f.json"])

    def test_tenant_refuses_spreadsheet_or_input_destination(self):
        tmp = tempfile.mkdtemp(); pth = os.path.join(tmp, "d.json"); write_json(pth, DX)
        with open(pth, encoding="utf-8") as fh: before = fh.read()
        cat = os.path.join(H, "tenant_profiles.json")
        with open(cat, encoding="utf-8") as fh: cat_before = fh.read()
        for args in (["--md", os.path.join(tmp, "m.xlsx")], ["--json", os.path.join(tmp, "m.xlsm")], ["--md", pth],
                     ["--json", pth], ["--md", cat], ["--xlsx", pth], ["--xlsx", os.path.join(tmp, "ok.xlsx"), "--md", pth]):
            rc = subprocess.run([sys.executable, os.path.join(H, "tenant_demand.py"), pth, *args], capture_output=True).returncode
            self.assertEqual(rc, 2, args)
        with open(pth, encoding="utf-8") as fh: self.assertEqual(fh.read(), before)
        with open(cat, encoding="utf-8") as fh: self.assertEqual(fh.read(), cat_before)
        r = subprocess.run([sys.executable, os.path.join(H, "tenant_demand.py"), pth, "--xlsx", pth], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 2); self.assertIn("refusing to overwrite an input file", r.stderr)
        self.assertEqual(os.listdir(tmp), ["d.json"])   # nothing written, not even the valid --xlsx

    def test_trailing_dot_space_and_other_spreadsheet_extensions_refused(self):
        # Windows drops trailing dots/spaces, so "model.xlsx." would write model.xlsx
        tmp = tempfile.mkdtemp(); fj = os.path.join(tmp, "f.json"); dj = os.path.join(tmp, "d.json")
        write_json(fj, facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, 1))])); write_json(dj, DX)
        model = os.path.join(tmp, "model.xlsx")
        with open(model, "w", encoding="utf-8") as fh: fh.write("MODEL")
        for script, inp in (("flyer_tieout.py", fj), ("tenant_demand.py", dj)):
            for flag in ("--md", "--json"):
                for dst in (model + ".", model + " ", model + ". ", os.path.join(tmp, "m.xlsb"), os.path.join(tmp, "m.xltx"),
                            os.path.join(tmp, "m.xltm"), os.path.join(tmp, "m.ods")):
                    rc = subprocess.run([sys.executable, os.path.join(H, script), inp, flag, dst], capture_output=True).returncode
                    self.assertEqual(rc, 2, (script, flag, dst))
        with open(model, encoding="utf-8") as fh: self.assertEqual(fh.read(), "MODEL")
        self.assertEqual(sorted(os.listdir(tmp)), ["d.json", "f.json", "model.xlsx"])

    def test_short_name_and_stream_destinations_refused(self):
        import ctypes
        tmp = tempfile.mkdtemp(); fj = os.path.join(tmp, "f.json"); dj = os.path.join(tmp, "d.json")
        write_json(fj, facts({"building_sf": 36000}, None, [doc("OM", ("building_sf", 36000, 1))])); write_json(dj, DX)
        book = os.path.join(tmp, "Template.xltx")
        with open(book, "w", encoding="utf-8") as fh: fh.write("MODEL")
        dsts = [book + ":s.md", os.path.join(tmp, "x.md:s"), os.path.join(tmp, "m.xlt"), os.path.join(tmp, "m.xlam"),
                *(os.path.join(tmp, "m" + e) for e in (".csv", ".xlw", ".ots", ".fods"))]
        if os.name == "nt":
            buf = ctypes.create_unicode_buffer(1024)
            if ctypes.windll.kernel32.GetShortPathNameW(book, buf, 1024) and buf.value.lower() != book.lower():
                dsts.append(buf.value)          # e.g. TEMPLA~1.XLT, which resolves to Template.xltx
        for script, inp in (("flyer_tieout.py", fj), ("tenant_demand.py", dj)):
            for flag in ("--md", "--json"):
                for dst in dsts:
                    rc = subprocess.run([sys.executable, os.path.join(H, script), inp, flag, dst], capture_output=True).returncode
                    self.assertEqual(rc, 2, (script, flag, dst))
        with open(book, encoding="utf-8") as fh: self.assertEqual(fh.read(), "MODEL")
        self.assertEqual(sorted(os.listdir(tmp)), ["Template.xltx", "d.json", "f.json"])

    def test_guard_checks_resolved_extension(self):
        # the resolved path's extension is checked, independent of 8.3 support on the test volume
        from unittest import mock
        for mod in (F, T):
            with mock.patch.object(mod.os.path, "realpath", lambda p: "C:\\x\\Template.xltx" if p == "ALIAS~1.MD" else p):
                with self.assertRaises(ValueError):
                    mod.guard_outputs([("--md", "ALIAS~1.MD")], [])
            with self.assertRaises(ValueError):
                mod.guard_outputs([("--md", os.path.join(os.sep, "x", "report.md:stream"))], [])
            mod.guard_outputs([("--md", os.path.join(os.sep, "x", "report.md"))], [])   # a plain path passes (no drive colon: POSIX has no drive)

    # --- 2: tenant memo cells escaped ---
    def test_tenant_md_cells_escaped(self):
        d = copy.deepcopy(DX)
        d["marketing"][2]["party"] = "Broker | A"; d["marketing"][2]["terms"] = "NNN\nnegotiable"
        text = T.md(T.run(d, CAT))
        row = next(l for l in text.splitlines() if "Broker" in l and "lease" in l and l.startswith("| 2026-03-14"))
        self.assertIn("Broker \\| A", row); self.assertIn("NNN negotiable", row)
        self.assertEqual(row.count("|") - row.count("\\|"), 6, row)   # 5 cells -> 6 unescaped pipes
        p = copy.deepcopy(CAT); p["profiles"][0]["name"] = "Contractor | yard"
        line = next(l for l in T.md(T.run(DX, p)).splitlines() if l.startswith("| Contractor"))
        self.assertEqual(line.count("|") - line.count("\\|"), 8, line)

    # --- 3: formula-like text stays text ---
    def test_xlsx_formula_like_text_is_literal(self):
        from openpyxl import load_workbook
        d = copy.deepcopy(DX)
        d["marketing"][2]["party"] = "=HYPERLINK(\"http://x\")"; d["marketing"][2]["terms"] = "+1 call"
        d["marketing"][1]["terms"] = "-cut"; d["marketing"][3]["terms"] = "@broker"
        out = os.path.join(tempfile.mkdtemp(), "t.xlsx"); T.xlsx(T.run(d, CAT), out)
        ws = load_workbook(out)["Tenant_Demand"]
        cells = {c.value: c.data_type for row in ws.iter_rows() for c in row if isinstance(c.value, str)}
        for v in ("=HYPERLINK(\"http://x\")", "+1 call", "-cut", "@broker"):
            self.assertEqual(cells.get(v), "s", v)
        self.assertEqual(ws["B6"].value, "=ROUND(MAX(9,B5/2),1)"); self.assertEqual(ws["B6"].data_type, "f")

    def test_xlsx_summary_block_text_is_literal(self):
        # every summary-block value except the B6 override formula goes through the literal-text guard
        from openpyxl import load_workbook
        R = T.run(DX, CAT); R["marketing"]["first_lease_listing"] = "=1+1"
        out = os.path.join(tempfile.mkdtemp(), "t.xlsx"); T.xlsx(R, out)
        ws = load_workbook(out)["Tenant_Demand"]
        self.assertEqual(ws["B3"].value, "=1+1"); self.assertEqual(ws["B3"].data_type, "s")
        self.assertEqual(ws["B6"].data_type, "f")

    # --- 4: zoning dashes and periods ---
    def test_zone_unicode_dashes_and_period(self):
        for z in ("M\u20131", "M.1", "M\u20101", "M\u22121", "m\u2014 1"):
            self.assertEqual(F.compare("zoning", z, "M-1")[0], "OK", z)
        self.assertEqual(F.compare("zoning", "M\u20132", "M-1")[0], "FLAG")
        self.assertEqual(F.compare("zoning", "R-7.5", "R-75")[0], "FLAG")   # decimal point between digits is significant
        self.assertEqual(F.compare("zoning", "R-7.5", "R 7.5")[0], "OK")
        self.assertEqual(F.compare("zoning", "R-7 .5", "R-75")[0], "FLAG")
        self.assertEqual(F.compare("zoning", "R-7. 5", "R-7.5")[0], "OK")

    # --- 5: exact band edges with binary floats ---
    def test_float_band_edges(self):
        self.assertEqual(F.compare("land_ac", 2.958, 2.9)[0], "OK")          # exactly 2.0%
        self.assertEqual(F.compare("land_ac", 2.959, 2.9)[0], "FLAG")
        self.assertEqual(F.compare("building_sf", 3.465, 3.3)[0], "FLAG")     # exactly 5.0%: FLAG, not HARD-STOP
        self.assertEqual(F.compare("building_sf", 3.466, 3.3)[0], "HARD-STOP")
        r = F.run(facts({"land_ac": 2.9}, None, [doc("OM", ("land_ac", 2.958, 1))]))
        self.assertEqual(r["status"], "PASS")

    # --- 6: building sanity ---
    def test_building_sanity(self):
        for k, v in (("clear_ft", -1), ("docks", -1), ("drive_ins", -2), ("office_sf", -10), ("land_ac", -0.1),
                     ("yard_ac", -0.5), ("sf", 0), ("sf", -36000), ("office_sf", 36001), ("yard_ac", 3.0)):
            d = copy.deepcopy(DX); d["building"][k] = v
            with self.assertRaises(ValueError, msg=f"{k}={v}"): T.run(d, CAT)
        d = copy.deepcopy(DX); d["building"]["yard_ac"] = 2.9; d["building"]["office_sf"] = 36000; d["building"]["docks"] = 0
        T.run(d, CAT)   # equal limits and zero counts are fine
        d = copy.deepcopy(DX); del d["building"]["land_ac"]; d["building"]["yard_ac"] = 5.0
        T.run(d, CAT)   # yard vs land only when both are given
        tmp = tempfile.mkdtemp(); pth = os.path.join(tmp, "d.json")
        d = copy.deepcopy(DX); d["building"]["office_sf"] = 40000; write_json(pth, d)
        self.assertEqual(subprocess.run([sys.executable, os.path.join(H, "tenant_demand.py"), pth], capture_output=True).returncode, 2)


if __name__ == "__main__":
    unittest.main()
