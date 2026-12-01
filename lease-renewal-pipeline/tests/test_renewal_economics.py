#!/usr/bin/env python3
"""Tests for lease-renewal-pipeline/references/renewal_economics.py (stdlib unittest)."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'references'))
import renewal_economics as re_

ARGS = dict(sf=1000, leakage=0, cap=0.0725, ltv=0.65, rate=0.07, amort=25, dscr=1.25, discount=0.08)

class RenewalEconomicsTests(unittest.TestCase):
    def test_flat_rent_no_concessions(self):
        r = re_.evaluate({'name': 'flat', 'rent': 10.0, 'term_months': 12}, **ARGS)
        self.assertAlmostEqual(r['gross'], 10000.0, places=6)
        self.assertAlmostEqual(r['ner'], 10.0, places=6)

    def test_free_months_spread_over_total_term(self):
        r = re_.evaluate({'name': 'free', 'rent': 10.0, 'term_months': 14, 'free_months': 2}, **ARGS)
        self.assertAlmostEqual(r['gross'], 10000.0, places=6)
        self.assertAlmostEqual(r['ner'], 10000 / (14 / 12) / 1000, places=6)

    def test_commission_reduces_ner(self):
        r = re_.evaluate({'name': 'c', 'rent': 10.0, 'term_months': 12, 'commission': 0.02}, **ARGS)
        self.assertAlmostEqual(r['ner'], 9.8, places=6)

    def test_escalation_steps_every_twelve_paid_months(self):
        r = re_.evaluate({'name': 'e', 'rent': 10.0, 'esc': 0.03, 'term_months': 25, 'free_months': 1}, **ARGS)
        self.assertAlmostEqual(r['gross'], 1000 / 12 * (12 * 10 + 12 * 10.3), places=4)
        self.assertAlmostEqual(r['last_rent'], 10.3, places=6)

    def test_loan_is_lesser_of_ltv_and_dscr(self):
        r = re_.evaluate({'name': 'l', 'rent': 10.0, 'term_months': 12}, **ARGS)
        ltv_loan = 0.65 * 10000 / 0.0725
        dscr_loan = 10000 / 1.25 / re_.debt_constant(0.07, 25)
        self.assertAlmostEqual(r['loan'], min(ltv_loan, dscr_loan), places=4)

    def test_all_free_rejected(self):
        with self.assertRaises(ValueError):
            re_.evaluate({'name': 'x', 'rent': 10.0, 'term_months': 2, 'free_months': 2}, **ARGS)

if __name__ == '__main__':
    unittest.main()
