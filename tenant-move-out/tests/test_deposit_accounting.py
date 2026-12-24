"""Tests for deposit_accounting.py. All figures are synthetic."""
import copy
import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "deposit_accounting.py"
spec = importlib.util.spec_from_file_location("deposit_accounting", SCRIPT)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

BASE = {
    "deposit_held": 5000, "deposit_source": "lease s.5 and ledger",
    "possession_returned": "2026-12-31", "possession_source": "key receipt",
    "return_days": 30, "return_days_source": "lease s.5",
    "charges": [{"type": "damage", "description": "dock door", "amount": 1200.50,
                 "lease_section": "s.9", "evidence": "invoice 1; photos", "beyond_normal_wear": True}],
}


def data(**kw):
    d = copy.deepcopy(BASE)
    d.update(kw)
    return d


def charge(**kw):
    d = data()
    d["charges"][0].update(kw)
    return d


class DepositTests(unittest.TestCase):
    def test_refund_and_deadline(self):
        r = m.account(BASE)
        self.assertEqual((r["refund_due"], r["balance_due"]), ("3799.50", "0.00"))
        self.assertEqual(r["return_deadline"], "2027-01-30")
        self.assertEqual(r["status"], "READY FOR REVIEW")

    def test_balance_due_when_charges_exceed_deposit(self):
        r = m.account(charge(amount=6000))
        self.assertEqual((r["refund_due"], r["balance_due"]), ("0.00", "1000.00"))

    def test_unsupported_charge_is_excluded_and_holds_the_statement(self):
        for bad in (dict(evidence=""), dict(lease_section=None), dict(beyond_normal_wear=False),
                    dict(beyond_normal_wear=None), dict(amount=-5), dict(amount="abc"), dict(type="misc")):
            r = m.account(charge(**bad))
            self.assertEqual(r["status"], "HOLD", bad)
            self.assertEqual(r["total_charges"], "0.00", bad)

    def test_rent_charge_needs_no_wear_finding(self):
        r = m.account(charge(type="rent", beyond_normal_wear=None))
        self.assertEqual(r["status"], "READY FOR REVIEW")

    def test_missing_deposit_possession_or_deadline_source_holds(self):
        for k in ("deposit_source", "possession_source", "return_days_source"):
            self.assertEqual(m.account(data(**{k: None}))["status"], "HOLD", k)
        r = m.account(data(possession_returned=None))
        self.assertEqual((r["status"], r["return_deadline"]), ("HOLD", None))
        r = m.account(data(deposit_held=None))
        self.assertEqual((r["status"], r["refund_due"]), ("HOLD", None))

    def test_blank_text_duplicate_and_explicit_wear_are_held(self):
        for bad in (dict(evidence="  "), dict(type="other", beyond_normal_wear=False)):
            self.assertEqual(m.account(charge(**bad))["status"], "HOLD", bad)
        r = m.account(data(charges=BASE["charges"] * 2))
        self.assertEqual((r["status"], r["total_charges"]), ("HOLD", "1200.50"))
        self.assertEqual(m.account(data(deposit_source=" "))["status"], "HOLD")

    def test_missing_charges_or_unknown_field_is_an_error(self):
        d = data()
        del d["charges"]
        for bad in (d, data(interest_owed=10), charge(amout=1)):
            with self.assertRaises(ValueError):
                m.account(bad)
        self.assertEqual(m.account(data(charges=[]))["refund_due"], "5000.00")


if __name__ == "__main__":
    unittest.main()
