#!/usr/bin/env python3
"""Tests for parse_rent_roll.py: columns are found by header text, and doubt stops the run.

Run with `python rent-roll-reconciliation/tests/test_parse_rent_roll.py`. All data is invented.
"""
import datetime
import sys
import tempfile
import unittest
from pathlib import Path

import openpyxl

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

from parse_rent_roll import ColumnError, parse  # noqa: E402

ORDER = ["Property", "Tenant/Contact Name", "Unit", "Company", "Sq Ft", "Monthly Rent", "Rent / SF",
         "Lease Start", "Lease End", "Escalation Date", "Escalation %", "Status", "Vacant", "Annual Rent"]
ROW = {"Property": "1 Sample Way", "Tenant/Contact Name": "Pat Doe", "Unit": "A", "Company": "Sample Co",
       "Sq Ft": 5000, "Monthly Rent": 2500, "Rent / SF": 6, "Lease Start": datetime.datetime(2025, 1, 1),
       "Lease End": datetime.datetime(2027, 12, 31), "Escalation Date": datetime.datetime(2026, 1, 1),
       "Escalation %": 0.03, "Status": "Active", "Vacant": None, "Annual Rent": 30000}


class ParseRentRoll(unittest.TestCase):
    def sheet(self, headers, rows=None, lead=0, above=4):
        wb = openpyxl.Workbook()
        ws = wb.active
        for _ in range(above):
            ws.append(["Rent roll"])
        ws.append([None] * lead + headers)
        for row in rows or [ROW]:
            ws.append([None] * lead + [row.get(h) for h in headers])
        path = Path(tempfile.mkdtemp()) / "rr.xlsx"
        wb.save(path)
        return str(path)

    def check(self, rec):
        self.assertEqual((rec["property"], rec["contact"], rec["sf"], rec["monthly_rent"], rec["rent_psf"]),
                         ("1 Sample Way", "Pat Doe", 5000, 2500, 6))
        self.assertEqual((rec["lease_start"], rec["lease_end"], rec["escalation_date"]),
                         ("2025-01-01", "2027-12-31", "2026-01-01"))
        self.assertEqual((rec["escalation_pct"], rec["status"], rec["annual_rent"]), (0.03, "Active", 30000))

    def test_documented_order_with_and_without_a_leading_blank_column(self):
        for lead in (0, 1):
            self.check(parse(self.sheet(ORDER, lead=lead))[0])

    def test_any_order_extra_columns_and_header_row(self):
        moved = ORDER[7:] + ["Notice to Vacate"] + ORDER[:7]
        self.check(parse(self.sheet(moved, above=0))[0])

    def test_missing_required_column_stops(self):
        with self.assertRaisesRegex(ColumnError, "lease_end"):
            parse(self.sheet([h for h in ORDER if h != "Lease End"]))

    def test_two_matching_columns_stop(self):
        with self.assertRaisesRegex(ColumnError, "sf: 2 columns match"):
            parse(self.sheet(ORDER + ["Rentable SF"]))

    def test_no_tenant_column_stops(self):
        with self.assertRaisesRegex(ColumnError, "neither was found"):
            parse(self.sheet([h for h in ORDER if h not in ("Company", "Tenant/Contact Name")]))

    def test_unusual_header_needs_a_map_entry(self):
        headers = ["Leased Area" if h == "Sq Ft" else h for h in ORDER]
        path = self.sheet(headers, [{**ROW, "Leased Area": 5000}])
        with self.assertRaises(ColumnError):
            parse(path)
        self.check(parse(path, overrides={"sf": "Leased Area"})[0])
        with self.assertRaisesRegex(ColumnError, "no column found named"):
            parse(path, overrides={"sf": "Leased Area", "status": "Nope"})

    def test_required_column_cannot_be_mapped_away(self):
        with self.assertRaisesRegex(ColumnError, "required"):
            parse(self.sheet(ORDER), overrides={"lease_end": ""})

    def test_missing_optional_column_is_empty(self):
        self.assertIsNone(parse(self.sheet([h for h in ORDER if h != "Vacant"]))[0]["vacant"])

    def test_totals_row_skipped(self):
        self.assertEqual(len(parse(self.sheet(ORDER, [ROW, {"Property": "Portfolio Totals", "Sq Ft": 5000}]))), 1)

    def test_tables_below_the_portfolio_totals_are_not_tenants(self):
        below = [{"Property": "Portfolio Totals", "Sq Ft": 5000}, {"Property": "Move-Out Date", "Sq Ft": "Company"}]
        self.assertEqual(len(parse(self.sheet(ORDER, [ROW] + below))), 1)

    def test_text_in_the_square_footage_column_stops(self):
        with self.assertRaisesRegex(ColumnError, "row 7: square footage is 'Company'"):
            parse(self.sheet(ORDER, [ROW, {"Property": "Move-Out Date", "Sq Ft": "Company"}]))
        self.assertEqual(parse(self.sheet(ORDER, [{**ROW, "Sq Ft": "5,000"}]))[0]["sf"], "5,000")


if __name__ == "__main__":
    unittest.main()
