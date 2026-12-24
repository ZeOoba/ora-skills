"""Tests for screen_applicant.py. All figures are synthetic."""
import copy
import importlib.util
import json
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "screen_applicant.py"
spec = importlib.util.spec_from_file_location("screen_applicant", SCRIPT)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def fact(v):
    return {"value": v, "source": "doc"}


BASE = {
    "monthly_base_rent": fact(5000), "monthly_recoveries": fact(1000), "term_months": fact(36),
    "deposit": fact(5000), "tenant_improvements": fact(12000), "leasing_commission": fact(9000),
    "free_rent_months": fact(1), "annual_revenue": fact(720000), "annual_net_income": fact(50000),
    "cash": fact(36000), "years_in_business": fact(8),
    "documents": {k: True for k in m.DOCUMENTS},
}


class ScreenTests(unittest.TestCase):
    def test_metrics(self):
        r = m.screen(BASE)
        self.assertEqual(r["status"], "READY FOR JUDGMENT")
        x = r["metrics"]
        self.assertEqual(x["occupancy_cost_pct_of_revenue"], 10.0)
        self.assertEqual(x["cash_months_of_occupancy_cost"], 6.0)
        self.assertEqual(x["upfront_landlord_cost"], 26000.0)
        self.assertEqual(x["uncovered_at_signing"], 21000.0)

    def test_missing_or_unsourced_fact_is_named_and_not_computed(self):
        for bad in (None, {"value": 720000}, {"value": "n/a", "source": "doc"}):
            d = copy.deepcopy(BASE)
            d["annual_revenue"] = bad
            r = m.screen(d)
            self.assertEqual(r["status"], "INCOMPLETE")
            self.assertIn("annual_revenue", r["missing_facts"])
            self.assertIsNone(r["metrics"]["occupancy_cost_pct_of_revenue"])

    def test_zero_revenue_is_not_a_division_error(self):
        d = copy.deepcopy(BASE)
        d["annual_revenue"] = fact(0)
        self.assertIsNone(m.screen(d)["metrics"]["occupancy_cost_pct_of_revenue"])

    def test_missing_document_blocks(self):
        d = copy.deepcopy(BASE)
        d["documents"]["financial_statements"] = False
        r = m.screen(d)
        self.assertEqual((r["status"], r["missing_documents"]), ("INCOMPLETE", ["financial_statements"]))

    def test_identifier_fields_are_refused(self):
        for k in ("ssn", "birthdate", "license_no", "account_number", "home_address", "applicant"):
            with self.assertRaises(ValueError):
                m.screen(dict(BASE, **{k: "x"}))
        for s in ("SSN 123-45-6789", "123456789", "123 45 6789", "123  45 6789", "DOB 1980-01-01",
                  "123-456789", "date of birth 1/1/1980", "driver's license", "driver\u2019s license"):
            with self.assertRaises(ValueError):
                m.screen(dict(BASE, cash={"value": 1, "source": s}))
            with self.assertRaises(ValueError):
                m.screen(dict(BASE, cash=s))
        with self.assertRaises(ValueError):
            m.screen(dict(BASE, documents={"signed_application": "123-45-6789"}))
        for ok in ("bank, 43215-1234", "state business license"):
            self.assertEqual(m.screen(dict(BASE, cash={"value": 1, "source": ok}))["missing_facts"], [])
        with self.assertRaises(ValueError):
            m.screen(dict(BASE, cash={"value": 1, "source": "doc", "ssn": "x"}))
        self.assertEqual(m.screen(dict(BASE, annual_revenue=fact(123456789)))["status"], "READY FOR JUDGMENT")

    def test_no_decision_is_issued(self):
        self.assertNotIn("APPROVE", json.dumps(m.screen(BASE)).upper())


if __name__ == "__main__":
    unittest.main()
