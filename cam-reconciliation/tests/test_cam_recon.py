"""Tests for cam_recon.py. All figures are synthetic."""
import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "cam_recon.py"
spec = importlib.util.spec_from_file_location("cam_recon", SCRIPT)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

BASE = {
    "property": "Sample Property", "year": 2026, "denominator_sf": 10000,
    "expenses": [
        {"category": "taxes", "amount": 30000, "recoverable": True, "source": "tax bill"},
        {"category": "insurance", "amount": 10000, "recoverable": True, "source": "dec page"},
        {"category": "maintenance", "amount": 20000, "recoverable": True, "source": "GL 6100"},
        {"category": "maintenance", "amount": 5000, "recoverable": False, "source": "GL 6190"},
    ],
    "tenants": [{
        "name": "Tenant A", "suite": "1", "structure": "NNN", "sf": 2500,
        "start": "2024-01-01", "end": "2028-12-31", "categories": None,
        "annual_cap": None, "estimates_billed": 12000, "estimates_source": "ledger", "lease_source": "lease s.4"}],
}


def data(**tenant):
    d = copy.deepcopy(BASE)
    d["tenants"][0].update(tenant)
    return d


def one(d):
    r = m.reconcile(d)
    return (r["tenants"] + r["refused"])[0]


class CamTests(unittest.TestCase):
    def test_nnn_share_excludes_unrecoverable_lines(self):
        t = one(data())
        self.assertEqual((t["owed"], t["true_up"]), ("15000.00", "3000.00"))

    def test_credit_when_estimates_exceed_actual(self):
        self.assertEqual(one(data(estimates_billed=16000))["true_up"], "-1000.00")

    def test_stated_share_beats_sf_and_mismatch_warns(self):
        t = one(data(stated_share_pct=20))
        self.assertEqual(t["owed"], "12000.00")
        self.assertTrue(any("differs" in w for w in t["warnings"]))

    def test_partial_year_is_prorated_by_days(self):
        self.assertEqual(one(data(start="2026-07-01"))["days"], 184)
        self.assertEqual(one(data(start="2026-07-01"))["owed"], "7561.64")

    def test_leap_year(self):
        d = data(start="2024-07-01")
        d["year"] = 2024
        self.assertEqual(one(d)["owed"], "7540.98")

    def test_categories_limit_the_pool(self):
        self.assertEqual(one(data(categories=["taxes"]))["owed"], "7500.00")

    def test_base_year_bills_only_the_increase_and_never_below_zero(self):
        by = dict(structure="BASE_YEAR", base_year=2024, base_year_categories=None)
        self.assertEqual(one(data(base_year_amount=50000, **by))["owed"], "2500.00")
        self.assertEqual(one(data(base_year_amount=70000, **by))["owed"], "0.00")

    def test_base_year_refusals(self):
        by = dict(structure="BASE_YEAR", base_year=2024, base_year_categories=None)
        for bad in (dict(by), dict(by, base_year_amount=5.25),
                    dict(by, base_year_amount=50000, base_year_categories=["taxes"]),
                    dict(by, base_year_amount=50000, base_year=2027)):
            self.assertIn("refused_because", one(data(**bad)))

    def test_expense_stop(self):
        self.assertEqual(one(data(structure="EXPENSE_STOP", stop_psf=4))["owed"], "5000.00")
        self.assertIn("refused_because", one(data(structure="EXPENSE_STOP", stop_psf=400)))
        self.assertIn("refused_because", one(data(structure="EXPENSE_STOP")))

    def test_gross_owes_nothing(self):
        self.assertEqual(one(data(structure="GROSS", estimates_billed=0))["owed"], "0.00")

    def test_cap_applies_last_and_is_prorated(self):
        self.assertEqual(one(data(annual_cap=9000))["owed"], "9000.00")
        self.assertEqual(one(data(annual_cap=9000, start="2026-07-01"))["owed"], "4536.99")
        self.assertEqual(one(data(annual_cap=9000, cap_through="2025-12-31"))["owed"], "15000.00")
        self.assertIn("refused_because", one(data(annual_cap=9000, cap_through="2026-06-30")))

    def test_missing_facts_refuse_and_are_never_zero(self):
        for k in ("estimates_billed", "estimates_source", "lease_source", "structure", "categories", "annual_cap"):
            d = data()
            del d["tenants"][0][k]
            self.assertIn("refused_because", one(d), k)
        self.assertIn("refused_because", one(data(structure="UNKNOWN")))
        self.assertIn("refused_because", one(data(estimates_billed=float("nan"))))
        with self.assertRaises(m.TermsError):
            m.reconcile(data(start="2027-01-01"))

    def test_terms_from_another_structure_are_refused(self):
        for bad in (dict(base_year=2024, base_year_amount=50000), dict(stop_psf=4),
                    dict(structure="GROSS", stop_psf=4), dict(structure="GROSS", base_year=2024),
                    dict(structure="BASE_YEAR", base_year=2024, base_year_amount=50000,
                         base_year_categories=None, stop_psf=4)):
            self.assertIn("refused_because", one(data(**bad)), bad)

    def test_cap_edge_cases_are_refused(self):
        for bad in (dict(annual_cap=0), dict(cap_through="2027-01-01"),
                    dict(annual_cap=9000, cap_through="2026-06-15", start="2026-07-01")):
            self.assertIn("refused_because", one(data(**bad)), bad)

    def test_unknown_field_stops_the_run(self):
        with self.assertRaises(m.TermsError):
            m.reconcile(data(annual_Cap=9000))

    def test_tenant_pool_adjustment_changes_only_that_tenant(self):
        d = data(pool_adjustments=[{"category": "maintenance", "amount": -4000, "lease_section": "s.4(c)"}])
        d["tenants"].append(dict(copy.deepcopy(BASE["tenants"][0]), name="Tenant B", suite="2"))
        self.assertEqual([t["owed"] for t in m.reconcile(d)["tenants"]], ["14000.00", "15000.00"])
        self.assertIn("refused_because", one(data(categories=["taxes"], pool_adjustments=[
            {"category": "maintenance", "amount": 1, "lease_section": "s.4"}])))

    def test_adjustment_cannot_exceed_its_category_and_is_reported(self):
        def adj(*amounts):
            return data(pool_adjustments=[{"category": "taxes", "amount": a, "lease_section": "s.4"}
                                          for a in amounts])
        for bad in ((-90000,), (-20000, -20000)):
            self.assertIn("refused_because", one(adj(*bad)))
        self.assertEqual(one(adj(-9000))["pool_adjustments"], {"taxes": "-9000.00"})
        self.assertEqual(one(adj(-30000))["owed"], "7500.00")
        self.assertTrue(one(adj(900000))["warnings"])
        self.assertFalse(one(adj(3000))["warnings"])

    def test_suite_spellings_match(self):
        self.assertEqual(len({m.suite_key(s) for s in ("1", "Suite 1", "Suite1", "Ste. 1", "Unit 1", "#1")}), 1)
        self.assertNotEqual(m.suite_key("1A"), m.suite_key("1B"))
        self.assertNotEqual(m.suite_key("1-2"), m.suite_key("12"))
        for s in ("1 - 2", "Suite 1 - 2", "1 & 2", "1, 2", "1/2", "1\u20132"):
            self.assertEqual(m.suite_key(s), m.suite_key("1-2"), s)
        for s in ("1-A", "Suite 1-A", "Suite 1 - A", "1 A", "Suite-1A"):
            self.assertEqual(m.suite_key(s), "1a", s)

    def test_suite_overlap_and_excess_sf_stop_the_run(self):
        d = data()
        d["tenants"].append(dict(d["tenants"][0], name="Tenant B"))
        with self.assertRaises(m.TermsError):
            m.reconcile(d)
        d["tenants"][1].update(suite="2", sf=9000)
        with self.assertRaises(m.TermsError):
            m.reconcile(d)

    def test_successive_tenants_in_one_suite_are_allowed(self):
        d = data(end="2026-06-30")
        d["tenants"].append(dict(d["tenants"][0], name="Tenant B", start="2026-07-01", end="2028-12-31"))
        self.assertEqual(sum(t["days"] for t in m.reconcile(d)["tenants"]), 365)

    def test_part_year_over_recovery_is_flagged(self):
        d = data(stated_share_pct=40, end="2026-06-30")
        for n in ("2", "3"):
            d["tenants"].append(dict(d["tenants"][0], name="Tenant " + n, suite=n))
        self.assertTrue(m.reconcile(d)["property_warnings"])

    def test_expense_without_source_or_flag_stops_the_run(self):
        for k in ("source", "recoverable"):
            d = data()
            del d["expenses"][0][k]
            with self.assertRaises(m.TermsError):
                m.reconcile(d)

    def test_capital_line_needs_its_lease_basis(self):
        d = data()
        d["expenses"].append({"category": "capital", "amount": 9, "recoverable": True, "source": "x"})
        with self.assertRaises(m.TermsError):
            m.reconcile(d)

    def test_over_recovery_is_flagged(self):
        d = data(stated_share_pct=60)
        d["tenants"].append(dict(d["tenants"][0], name="Tenant B", suite="2"))
        self.assertTrue(m.reconcile(d)["property_warnings"])

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "in.json"
            for d, code in ((data(), 0), (data(structure="UNKNOWN"), 1), ({"year": 2026}, 2),
                            (dict(BASE, tenants=["x"]), 2), ([], 2)):
                f.write_text(json.dumps(d), encoding="utf-8")
                p = subprocess.run([sys.executable, str(SCRIPT), str(f)], capture_output=True, text=True)
                self.assertEqual(p.returncode, code, p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
