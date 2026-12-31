#!/usr/bin/env python3
"""Tests for parse_rent_roll.py: columns are found by header text, and doubt stops the run.

Run with `python rent-roll-reconciliation/tests/test_parse_rent_roll.py`. All data is invented.
"""
import contextlib
import datetime
import io
import subprocess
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
        with self.assertRaisesRegex(ColumnError, "row 7: sf is 'Company', not a number"):
            parse(self.sheet(ORDER, [ROW, {"Property": "Move-Out Date", "Company": "x", "Sq Ft": "Company"}]))

    def records(self, *rows, headers=ORDER, **kw):
        return parse(self.sheet(headers, list(rows)), **kw)

    def test_number_text_becomes_a_number(self):
        rec = self.records({**ROW, "Sq Ft": "5,000", "Monthly Rent": "$2,500.00", "Escalation %": "3%"})[0]
        self.assertEqual((rec["sf"], rec["monthly_rent"], rec["escalation_pct"]), (5000, 2500, 0.03))

    def test_amount_that_is_not_a_number_stops(self):
        for field, bad in (("Sq Ft", "nan"), ("Sq Ft", True), ("Monthly Rent", "see lease"), ("Annual Rent", "inf")):
            with self.assertRaisesRegex(ColumnError, "not a number", msg=bad):
                self.records({**ROW, field: bad})

    def test_date_text_is_read_or_stops(self):
        for text in ("January 1, 2025", "Jan 1, 2025", "1/1/2025", "01/01/25", "2025-01-01", "2025-01-01 00:00:00"):
            self.assertEqual(self.records({**ROW, "Lease Start": text})[0]["lease_start"], "2025-01-01", text)
        for bad in (45658, "see lease", "13/40/2025"):
            with self.assertRaisesRegex(ColumnError, "lease_start", msg=bad):
                self.records({**ROW, "Lease Start": bad})

    def test_placeholders_read_as_empty(self):
        rec = self.records({**ROW, "Lease End": "MTM", "Monthly Rent": "TBD", "Annual Rent": "-"})[0]
        self.assertEqual((rec["lease_end"], rec["monthly_rent"], rec["annual_rent"]), (None, None, None))

    def test_totals_rows_are_never_tenants_and_never_end_the_table(self):
        two = {**ROW, "Property": "2 Sample Way"}
        for label in ("Subtotal", "Sub-Total:", "Total", "Totals:", "1 Sample Way Total", "Total - 1 Sample Way"):
            got = self.records(ROW, {"Property": label, "Sq Ft": 5000}, {}, two)
            self.assertEqual([r["property"] for r in got], ["1 Sample Way", "2 Sample Way"], label)
        for column in ("Tenant/Contact Name", "Unit", "Company"):
            self.assertEqual(len(self.records(ROW, {column: "Total", "Sq Ft": 5000}, two)), 2, column)

    def test_grand_total_labels_end_the_table(self):
        for label in ("Portfolio Total", "PORTFOLIO TOTALS:", "Grand Total", "Grand Totals:"):
            self.assertEqual(len(self.records(ROW, {"Property": label, "Sq Ft": 5000}, ROW)), 1, label)

    def test_a_tenant_whose_name_contains_total_is_kept(self):
        for name in ("Total Sample Services LLC", "Sample Totally Clean"):
            self.assertEqual(self.records({**ROW, "Company": name})[0]["company"], name)

    def test_totals_above_the_tenants_stop(self):
        with self.assertRaisesRegex(ColumnError, "no tenant rows"):
            self.records({"Property": "Portfolio Totals", "Sq Ft": 5000}, ROW)

    def test_a_second_header_row_stops(self):
        with self.assertRaisesRegex(ColumnError, "second table"):
            self.records(ROW, {"Property": "Total", "Sq Ft": 5000},
                         {"Property": "Property", "Unit": "Suite", "Company": "Company"}, ROW)

    def test_sparse_tenant_rows_are_kept(self):
        vacant = {"Property": "1 Sample Way", "Unit": "B", "Vacant": "Y"}
        got = self.records(ROW, {}, vacant)
        self.assertEqual([r["unit"] for r in got], ["A", "B"])

    def test_merged_property_cell_covers_every_row(self):
        path = self.sheet(ORDER, [ROW, {**ROW, "Property": None, "Unit": "B"}])
        wb = openpyxl.load_workbook(path)
        wb.active.merge_cells("A6:A7")
        wb.save(path)
        self.assertEqual([r["property"] for r in parse(path)], ["1 Sample Way", "1 Sample Way"])

    def test_blank_property_on_a_tenant_row_stops(self):
        with self.assertRaisesRegex(ColumnError, "row 7: no property"):
            self.records(ROW, {**ROW, "Property": None})

    def test_formula_without_a_saved_value_stops(self):
        with self.assertRaisesRegex(ColumnError, "row 6: sf is a formula with no saved value"):
            self.records({**ROW, "Sq Ft": "=2500*2"})

    def test_dollar_and_percent_headers_are_not_confused(self):
        dollars = ["Escalation $" if h == "Escalation %" else h for h in ORDER]
        row = {**ROW, "Escalation $": 75}
        self.assertIsNone(self.records(row, headers=dollars)[0]["escalation_pct"])
        with self.assertRaisesRegex(ColumnError, "no column found named"):
            self.records(row, headers=dollars, overrides={"escalation_pct": "Escalation %"})
        with self.assertRaises(ColumnError):
            self.records({**ROW, "SF %": 0.4}, headers=["SF %" if h == "Sq Ft" else h for h in ORDER])
        money = ["Monthly Rent ($)" if h == "Monthly Rent" else h for h in ORDER]
        self.assertEqual(self.records({**ROW, "Monthly Rent ($)": 2500}, headers=money)[0]["monthly_rent"], 2500)

    def test_one_column_cannot_fill_two_fields(self):
        with self.assertRaisesRegex(ColumnError, "same column"):
            self.records(ROW, overrides={"sf": "Monthly Rent"})

    def test_a_field_mapped_twice_stops(self):
        out = Path(tempfile.mkdtemp()) / "o.json"
        run = subprocess.run([sys.executable, str(SCRIPTS / "parse_rent_roll.py"), self.sheet(ORDER), str(out),
                              "--map", "sf=Sq Ft", "--map", "sf=Monthly Rent"], capture_output=True, text=True)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("twice", run.stderr)
        self.assertFalse(out.exists())

    def test_other_sheets_are_named(self):
        path = self.sheet(ORDER)
        wb = openpyxl.load_workbook(path)
        wb.create_sheet("Building B").append(["x"])
        wb.save(path)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            parse(path)
        self.assertIn("Building B", err.getvalue())


if __name__ == "__main__":
    unittest.main()
