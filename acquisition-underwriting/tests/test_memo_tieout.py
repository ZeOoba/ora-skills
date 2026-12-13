"""stdlib unittest suite for memo_tieout (synthetic fixtures only — no firm data)."""
import hashlib
import sys
import tempfile
import unittest
import zipfile
from unittest import mock
from pathlib import Path
from xml.sax.saxutils import escape

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import memo_tieout as mt  # noqa: E402
import ora_memo_kit as kit  # noqa: E402
import ora_memo_v3 as v3  # noqa: E402


def make_docx(path: Path, paragraphs):
    body = "".join(f'<w:p><w:r><w:t xml:space="preserve">{escape(p)}</w:t></w:r></w:p>' for p in paragraphs)
    doc = ('<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/'
           f'wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", doc)


def make_xlsx(path: Path, rows, pct_cells=(), formula_only=False):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Summary"
    for r, (label, value) in enumerate(rows, start=1):
        ws.cell(row=r, column=1, value=label)
        c = ws.cell(row=r, column=2, value=("=1+1" if formula_only else value))
        if label in pct_cells:
            c.number_format = "0.00%"
    wb.save(path)


MODEL = [("Purchase Price", 1150000), ("Year 1 NOI", 96432.18), ("Going-in Cap Rate", 0.08386),
         ("DSCR", 1.3167), ("LTV", 0.60), ("Levered IRR", 0.1412), ("Rentable SF", 24500),
         ("Equity Multiple", 2.08)]
PCT = ("Going-in Cap Rate", "LTV", "Levered IRR")


class TieOutTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.model = self.tmp / "ORA_IRR_Test_v1.0.xlsx"
        make_xlsx(self.model, MODEL, PCT)

    def _run(self, paras, memo_name="Test_ICMemo_v1.0.docx"):
        memo = self.tmp / memo_name
        make_docx(memo, paras)
        return mt.run(memo, self.model)

    def status(self, results):
        return [(r.claim.text, r.status) for r in results]

    def test_rounded_display_ties(self):
        res, _, warn = self._run(["Bid of $1.15M at a 8.39% cap rate, DSCR 1.32x, 60% LTV, IRR 14.1%."])
        self.assertEqual({s for _, s in self.status(res)}, {"TIED"}, self.status(res))
        self.assertEqual(warn, [])

    def test_full_digit_money_and_sf(self):
        res, _, _ = self._run(["NOI of $96,432 on 24,500 SF."])
        self.assertEqual([s for _, s in self.status(res)], ["TIED", "TIED"])
        self.assertEqual(res[1].claim.kind, "sf")

    def test_conflict_on_labelled_metric(self):
        res, _, _ = self._run(["The deal clears a DSCR of 1.45x."])
        self.assertEqual(res[0].status, "CONFLICT")
        self.assertEqual(res[0].cell, "Summary!B4")

    def test_untied_unlabelled(self):
        res, _, _ = self._run(["Closing costs of $37,250 were assumed."])
        self.assertEqual(res[0].status, "UNTIED")

    def test_near_is_reported_not_tied(self):
        # $96,600 is within 0.5% of 96,432 but outside $0.5 rounding of a full-digit figure.
        res, _, _ = self._run(["NOI of $96,600."])
        self.assertEqual(res[0].status, "NEAR")

    def test_scale_suffixes(self):
        res, _, _ = self._run(["Price $1,150K", "Price $1.15 million"])
        self.assertEqual([r.status for r in res], ["TIED", "TIED"])
        self.assertEqual(res[1].claim.value, 1_150_000)

    def test_pct_rounding_precision(self):
        # 8.4% (1 decimal) ties 0.08386; 8.40% (2 decimals) must not.
        res, _, _ = self._run(["cap rate 8.4%", "cap rate 8.40%"])
        self.assertEqual(res[0].status, "TIED")
        self.assertNotEqual(res[1].status, "TIED")

    def test_version_mismatch_warning(self):
        _, _, warn = self._run(["Bid $1.15M"], memo_name="Test_ICMemo_v2.0.docx")
        self.assertTrue(any("version mismatch" in w for w in warn))

    def test_ignore_pattern(self):
        memo = self.tmp / "m.docx"
        make_docx(memo, ["Bid $1.15M and 2026 vacancy of 5%"])
        res, _, _ = mt.run(memo, self.model, ignore=[r"^5%$"])
        self.assertEqual([r.claim.text for r in res], ["$1.15M"])

    def test_uncached_formulas_refuse(self):
        bad = self.tmp / "uncached.xlsx"
        make_xlsx(bad, MODEL, formula_only=True)
        memo = self.tmp / "m.docx"
        make_docx(memo, ["Bid $1.15M"])
        with self.assertRaises(RuntimeError):
            mt.run(memo, bad)
        self.assertEqual(mt.main([str(memo), str(bad)]), 2)

    def test_exit_codes(self):
        memo = self.tmp / "ok.docx"
        make_docx(memo, ["Bid $1.15M, DSCR 1.32x"])
        out = self.tmp / "r.md"
        self.assertEqual(mt.main([str(memo), str(self.model), "--out", str(out)]), 0)
        self.assertIn("PASS", out.read_text(encoding="utf-8"))
        make_docx(memo, ["DSCR 1.60x"])
        self.assertEqual(mt.main([str(memo), str(self.model), "--out", str(out)]), 1)
        self.assertIn("FAIL", out.read_text(encoding="utf-8"))
        self.assertEqual(mt.main([str(self.tmp / "missing.docx"), str(self.model)]), 2)

    def test_transposition_hint(self):
        # Model NOI 96,432.18 -> memo "$96,342" is a two-digit swap.
        res, _, _ = self._run(["NOI of $96,342."])
        self.assertNotEqual(res[0].status, "TIED")
        self.assertIn("transposition", res[0].note)
        self.assertIn("Summary!B2", res[0].note)

    def test_range_endpoint_never_conflict(self):
        res, _, _ = self._run(["market DSCR band 1.40x–1.60x"])
        self.assertEqual([r.status for r in res], ["UNTIED", "UNTIED"])
        self.assertTrue(all("range endpoint" in r.note for r in res))

    def test_approximate_figure_never_conflict(self):
        res, _, _ = self._run(["NOI leakage of ~$100K and DSCR of approximately 1.50x"])
        self.assertEqual([r.status for r in res], ["UNTIED", "UNTIED"])
        self.assertTrue(all(r.claim.approx for r in res))

    def test_table_cell_borrows_previous_label(self):
        res, _, _ = self._run(["DSCR", "1.45x"])
        self.assertEqual(res[0].claim.metric, "dscr")
        self.assertEqual(res[0].status, "CONFLICT")

    # ---- adversarial-review regressions (RE-4.47-1 refute pass) ----
    def _model(self, rows, pct=()):
        path = self.tmp / f"m{len(list(self.tmp.iterdir()))}.xlsx"
        make_xlsx(path, rows, pct)
        return path

    def _memo(self, paras):
        path = self.tmp / f"memo{len(list(self.tmp.iterdir()))}.docx"
        make_docx(path, paras)
        return path

    def test_threshold_cell_never_ties_a_result_claim(self):
        model = self._model([("Min DSCR", 1.25), ("Max LTV", 0.65), ("DSCR", 1.10), ("LTV", 0.72)],
                            ("Max LTV", "LTV"))
        res, _, _ = mt.run(self._memo(["The deal runs a DSCR of 1.25x at 65% LTV."]), model)
        self.assertEqual([r.status for r in res], ["CONFLICT", "CONFLICT"], [(r.claim.text, r.cell) for r in res])

    def test_threshold_claim_may_tie_threshold_cell(self):
        model = self._model([("Min DSCR", 1.25), ("DSCR", 1.10)])
        res, _, _ = mt.run(self._memo(["The DSCR floor of 1.25x is breached."]), model)
        self.assertEqual(res[0].status, "TIED")

    def test_labelled_claim_ignores_unlabelled_coincidence(self):
        model = self._model([("Going-in Cap Rate", 0.075), ("Base Rent $/SF", 8.40),
                             ("Year 1 NOI", 310000), ("Total Opex", 250000)], ("Going-in Cap Rate",))
        res, _, _ = mt.run(self._memo(["cap rate of 8.40%", "NOI of $250,000"]), model)
        self.assertEqual([r.status for r in res], ["CONFLICT", "CONFLICT"])

    def test_unlabelled_claims_skip_count_and_year_cells(self):
        model = self._model([("Tenant count", 12), ("Analysis year", 2000), ("Hold (years)", 5)])
        res, _, _ = mt.run(self._memo(["Leased 12% today, about $2K reserve, 5x return."]), model)
        self.assertNotIn("TIED", [r.status for r in res], [(r.claim.text, r.cell) for r in res])

    def test_pct_div100_path_needs_percent_label(self):
        model = self._model([("Base Rent $/SF", 8.40), ("Rent growth (%)", 3.0)])
        res, _, _ = mt.run(self._memo(["a figure of 8.40% and growth of 3%"]), model)
        self.assertEqual([r.status for r in res], ["UNTIED", "TIED"])

    def test_any_uncached_formula_refuses_unless_allowed(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        for r, (k, v) in enumerate([("Price", 1150000), ("NOI", 96000), ("DSCR", "=B2/80000")], 1):
            ws.cell(row=r, column=1, value=k)
            ws.cell(row=r, column=2, value=v)
        p = self.tmp / "partial.xlsx"
        wb.save(p)
        memo = self._memo(["Bid $1.15M"])
        with self.assertRaises(RuntimeError):
            mt.run(memo, p)
        res, uncached, _ = mt.run(memo, p, allow_uncached=True)
        self.assertEqual(uncached, 1)
        self.assertEqual(mt.main([str(memo), str(p)]), 2)

    def test_unreadable_memo_is_input_error(self):
        bad = self.tmp / "badxml.docx"
        with zipfile.ZipFile(bad, "w") as z:
            z.writestr("word/document.xml", "<w:document")
        nodoc = self.tmp / "nodoc.docx"
        with zipfile.ZipFile(nodoc, "w") as z:
            z.writestr("x.txt", "hi")
        renamed = self.tmp / "renamed.docx"
        renamed.write_bytes(self.model.read_bytes())
        empty = self._memo(["No figures in this memo at all."])
        for memo in (bad, nodoc, renamed, empty):
            self.assertEqual(mt.main([str(memo), str(self.model)]), 2, memo.name)

    def test_out_path_never_overwrites_inputs(self):
        memo = self._memo(["Bid $1.15M"])
        before = memo.read_bytes()
        self.assertEqual(mt.main([str(memo), str(self.model), "--out", str(memo)]), 2)
        self.assertEqual(mt.main([str(memo), str(self.model), "--json", str(self.model)]), 2)
        self.assertEqual(memo.read_bytes(), before)

    def test_more_range_and_estimate_forms(self):
        res, _, _ = self._run(["Price range $1.1M–$1.2M", "DSCR between 1.40x and 1.60x",
                               "DSCR estimated at 1.50x"])
        self.assertNotIn("CONFLICT", [r.status for r in res], [(r.claim.text, r.status) for r in res])

    def test_sf_variants_sign_and_false_multiples(self):
        res, _, _ = self._run(["24,500 RSF and 24.5K SF and 24,500 s.f. and 24,500-SF",
                               "a loss of ($50,000) and -$50K", "a 50x100 lot with 10 x 20 bays"])
        kinds = [(r.claim.kind, r.claim.value) for r in res]
        self.assertEqual(kinds, [("sf", 24500.0)] * 4 + [("money", -50000.0)] * 2, kinds)

    def test_years_and_plain_numbers_ignored(self):
        claims = mt.extract_claims(["Built in 1985, acquired 2026, 3 buildings."], [])
        self.assertEqual(claims, [])

    def test_large_value_under_year_header_still_ties(self):
        model = self._model([("Exit Year Price", 11000000)])
        res, _, _ = mt.run(self._memo(["Target $11.0M"]), model)
        self.assertEqual(res[0].status, "TIED")

    def test_keyword_owned_by_earlier_figure_does_not_bind(self):
        claims = mt.extract_claims(["Debt at LTV 65%, 6.0% coupon."], [])
        self.assertEqual([c.metric for c in claims], ["ltv", None])
        claims = mt.extract_claims(["Debt at 65% LTV, 6.0% coupon."], [])
        self.assertEqual([c.metric for c in claims], ["ltv", None])
        claims = mt.extract_claims(["Year 1 DSCR of 1.25x"], [])
        self.assertEqual(claims[0].metric, "dscr")

    # ---- second refute pass ----
    def test_year_prefixed_metric_never_ties_unrelated_cell(self):
        model = self._model([("Opex reimbursement factor", 1.25), ("Total Opex", 250000),
                             ("Year 1 DSCR", 1.10), ("Year 1 NOI", 310000)])
        res, _, _ = mt.run(self._memo(["Year 1 DSCR of 1.25x; Year 1 NOI of $250,000."]), model)
        self.assertNotIn("TIED", [r.status for r in res], [(r.claim.text, r.cell) for r in res])

    def test_distant_metric_keyword_never_ties_unrelated_cell(self):
        model = self._model([("Opex reimbursement factor", 1.25), ("DSCR", 1.10)])
        res, _, _ = mt.run(self._memo(["The DSCR, after reserves and the lender stress, is 1.25x."]), model)
        self.assertNotEqual(res[0].status, "TIED")

    def test_metric_with_no_usable_cell_is_untied(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws["A1"], ws["B1"] = "Opex reimbursement factor", 1.25
        ws["A2"], ws["B2"] = "DSCR", "#DIV/0!"
        p = self.tmp / "err.xlsx"
        wb.save(p)
        res, _, _ = mt.run(self._memo(["DSCR of 1.25x"]), p)
        self.assertEqual(res[0].status, "UNTIED")

    def test_distant_threshold_word_does_not_open_threshold_cells(self):
        model = self._model([("Min DSCR covenant", 1.25), ("Max LTV", 0.65), ("DSCR", 1.10), ("LTV", 0.72)],
                            ("Max LTV", "LTV"))
        res, _, _ = mt.run(self._memo(["Against the lender's minimum, DSCR is 1.25x and LTV is 65%."]), model)
        self.assertNotIn("TIED", [r.status for r in res], [(r.claim.text, r.cell) for r in res])

    def test_lender_test_label_competes_and_fails(self):
        model = self._model([("Lender DSCR Test", 1.25), ("DSCR", 1.10)])
        res, _, _ = mt.run(self._memo(["DSCR of 1.25x"]), model)
        self.assertEqual(res[0].status, "AMBIGUOUS")

    # ---- fourth refute pass ----
    def test_lender_cells_compete_for_ambiguity(self):
        model = self._model([("Stabilized DSCR", 1.25), ("Lender DSCR", 1.10),
                             ("LTV at stabilized value", 0.65), ("Lender LTV", 0.72)],
                            ("LTV at stabilized value", "Lender LTV"))
        res, _, _ = mt.run(self._memo(["DSCR of 1.25x and LTV of 65%"]), model)
        self.assertNotIn("TIED", [r.status for r in res], [(r.claim.text, r.cell) for r in res])

    def test_qualifier_does_not_leak_from_previous_figure(self):
        model = self._model([("Going-in Cap Rate", 0.075), ("Exit Cap Rate", 0.08)],
                            ("Going-in Cap Rate", "Exit Cap Rate"))
        res, _, _ = mt.run(self._memo(["Exit cap rate 8.0%; going-in cap rate 8.0%"]), model)
        self.assertEqual([r.status for r in res], ["TIED", "CONFLICT"])

    def test_vague_next_word_is_not_threshold(self):
        model = self._model([("Min DSCR", 1.25), ("DSCR", 1.10)])
        res, _, _ = mt.run(self._memo(["DSCR of 1.25x lender-underwritten"]), model)
        self.assertEqual(res[0].status, "CONFLICT")

    def test_interest_rate_cap_is_not_cap_rate(self):
        model = self._model([("Interest rate cap strike", 0.08), ("Going-in yield", 0.075)],
                            ("Interest rate cap strike", "Going-in yield"))
        res, _, _ = mt.run(self._memo(["Going-in cap rate of 8.0%"]), model)
        self.assertNotEqual(res[0].status, "TIED")

    # ---- fifth refute pass ----
    def test_whole_percent_model_still_flags_ambiguity(self):
        model = self._model([("Going-in Cap Rate (%)", 7.5), ("Exit Cap Rate (%)", 8.0),
                             ("LTV (%)", 72), ("Stabilized LTV (%)", 65)])
        res, _, _ = mt.run(self._memo(["The cap rate is 8.0% and LTV of 65%."]), model)
        self.assertEqual([r.status for r in res], ["AMBIGUOUS", "AMBIGUOUS"], [(r.claim.text, r.cell) for r in res])

    def test_zero_value_competes(self):
        model = self._model([("Pro forma cash-on-cash", 0.02), ("Actual cash-on-cash", 0.0)],
                            ("Pro forma cash-on-cash", "Actual cash-on-cash"))
        res, _, _ = mt.run(self._memo(["cash-on-cash of 2.0%"]), model)
        self.assertEqual(res[0].status, "AMBIGUOUS")

    def test_typed_sf_ties_only_same_area_type(self):
        model = self._model([("Land area SF", 24500), ("Rentable SF", 23800)])
        res, _, _ = mt.run(self._memo(["Rentable area of 24,500 SF"]), model)
        self.assertNotEqual(res[0].status, "TIED")

    def test_year_specific_cell_preferred(self):
        model = self._model([("Year 1 DSCR", 1.10), ("Year 5 DSCR", 1.25)])
        res, _, _ = mt.run(self._memo(["Year 1 DSCR of 1.25x"]), model)
        self.assertEqual(res[0].status, "CONFLICT")
        res, _, _ = mt.run(self._memo(["DSCR of 1.25x"]), model)
        self.assertEqual(res[0].status, "AMBIGUOUS")  # two DSCR cells, memo names no year
        self.assertIn("ambiguous", res[0].note)

    # ---- third refute pass ----
    def test_trailing_policy_word_is_not_a_threshold_statement(self):
        model = self._model([("DSCR policy minimum", 1.25), ("Max LTV", 0.65), ("DSCR", 1.10), ("LTV", 0.72)],
                            ("Max LTV", "LTV"))
        res, _, _ = mt.run(self._memo(["DSCR of 1.25x meets policy.", "LTV of 65% within limit.",
                                       "Lender DSCR: 1.25x"]), model)
        self.assertNotIn("TIED", [r.status for r in res], [(r.claim.text, r.cell) for r in res])

    def test_year_claim_with_calendar_year_columns_is_untied(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws["A1"] = "DSCR"
        for i, (yr, v) in enumerate([(2026, 1.10), (2027, 1.15), (2030, 1.25)]):
            ws.cell(row=1, column=2 + i, value=v)
        p = self.tmp / "cal.xlsx"
        wb.save(p)
        res, _, _ = mt.run(self._memo(["Year 1 DSCR of 1.25x"]), p)
        self.assertNotEqual(res[0].status, "TIED")

    def test_qualifier_selects_going_in_vs_exit(self):
        model = self._model([("Going-in Cap Rate", 0.075), ("Exit Cap Rate", 0.08)],
                            ("Going-in Cap Rate", "Exit Cap Rate"))
        res, _, _ = mt.run(self._memo(["Going-in cap rate of 8.0%", "exit cap rate of 8.0%"]), model)
        self.assertEqual([r.status for r in res], ["CONFLICT", "TIED"])

    def test_coverage_and_leverage_vocabulary(self):
        model = self._model([("Opex reimbursement factor", 1.25), ("Expense recovery", 0.65), ("DSCR", 1.10)],
                            ("Expense recovery",))
        res, _, _ = mt.run(self._memo(["Debt coverage ratio of 1.25x", "DCR 1.25x", "Leverage of 65%"]), model)
        self.assertNotIn("TIED", [r.status for r in res], [(r.claim.text, r.cell) for r in res])

    def test_incompatible_intervening_figure_does_not_steal_metric(self):
        claims = mt.extract_claims(["DSCR on the $820K loan comes in at 1.25x"], [])
        self.assertEqual(claims[1].metric, "dscr")

    def test_period_cell_is_a_count(self):
        model = self._model([("Analysis Period", 2026)])
        res, _, _ = mt.run(self._memo(["A reserve of $2K is held."]), model)
        self.assertEqual(res[0].status, "UNTIED")

    def test_hardlink_ads_and_missing_dir_outputs_refused(self):
        import os
        memo = self._memo(["Bid $1.15M"])
        link = self.tmp / "link.md"
        try:
            os.link(memo, link)
        except OSError:
            link = None
        before = memo.read_bytes()
        if link:
            self.assertEqual(mt.main([str(memo), str(self.model), "--out", str(link)]), 2)
        self.assertEqual(mt.main([str(memo), str(self.model), "--out", str(self.model) + ":ads"]), 2)
        self.assertEqual(mt.main([str(memo), str(self.model), "--out", str(self.tmp / "nodir" / "r.md")]), 2)
        self.assertEqual(memo.read_bytes(), before)

    def test_dollar_paren_negative(self):
        claims = mt.extract_claims(["a loss of $(50,000) this year"], [])
        self.assertEqual(claims[0].value, -50000.0)

    def test_figure_at_paragraph_start_is_positive(self):
        claims = mt.extract_claims(["$10.5M  (open)"], [])
        self.assertEqual(claims[0].value, 10_500_000)

    def test_range_dash_is_not_a_negative_sign(self):
        claims = mt.extract_claims(["band $9.00-$9.60 and $1.1M-$1.2M"], [])
        self.assertTrue(all(c.value > 0 for c in claims), [(c.text, c.value) for c in claims])


    # ---- v4.72: memos built with ora_memo_kit print source tags as superscript letters
    RIGHT = ("Purchase price of $1,150,000", "DSCR of 1.32x", "Rentable area of 24,500 SF", "Levered IRR of 14.1%", "Equity multiple of 2.08x")
    WRONG = ("Purchase price of $1,385,000", "DSCR of 1.92x", "Rentable area of 26,000 SF", "Levered IRR of 18.1%", "Equity multiple of 2.91x")

    def _kit(self, lines, tag):
        memo = self.tmp / "Kit_ICMemo_v1.0.docx"
        kit.start("h")
        for ln in lines:
            kit.para(f"{ln}{tag}.")
        kit.table(["Metric", "Value"], [["DSCR", lines[1].split()[-1] + tag]], [2, 2])
        kit.save(str(memo))
        return [(r.claim.text, r.claim.value, r.status) for r in mt.run(memo, self.model)[0]]

    def test_source_tags_of_the_memo_kit_do_not_change_the_result(self):
        for lines in (self.RIGHT, self.WRONG):
            plain = self._kit(lines, "")
            self.assertEqual(len(plain), 6, plain)
            self.assertEqual(all(s == "TIED" for _, _, s in plain), lines is self.RIGHT, plain)
            for tag in (" [EST]", " [FORECAST]", " [DATA-GAP]", " [UNVERIFIED]", " [SPECULATIVE]", " [EST: broker] [UNVERIFIED]"):
                self.assertEqual(self._kit(lines, tag), plain, tag)

    def test_only_superscript_source_letters_are_left_out(self):
        memo = self.tmp / "m.docx"
        run = lambda t, sup=False: ("<w:r>" + ('<w:rPr><w:vertAlign w:val="superscript"/></w:rPr>' if sup else "") + f'<w:t xml:space="preserve">{t}</w:t></w:r>')
        sub = '<w:r><w:rPr><w:vertAlign w:val="subscript"/></w:rPr><w:t>E</w:t></w:r>'
        body = run("Suite ") + run("E") + run(" on the 4") + run("th", True) + run(" floor") + run("EU", True) + run(" NOI") + sub
        with zipfile.ZipFile(memo, "w") as z:
            z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                       f"<w:body><w:p>{body}</w:p></w:body></w:document>")
        self.assertEqual(mt.read_docx_paragraphs(memo), ["Suite E on the 4th floor NOIE"])

    def test_a_superscript_footnote_digit_run_is_left_out(self):   # v4.73: "1.32x" + superscript "1" read as "1.32x1" hid the figure
        memo = self.tmp / "m.docx"
        run = lambda t, sup=False: ("<w:r>" + ('<w:rPr><w:vertAlign w:val="superscript"/></w:rPr>' if sup else "") + f'<w:t xml:space="preserve">{t}</w:t></w:r>')
        body = run("Returns 1.92x") + run("12", True) + run(" – DSCR.")
        with zipfile.ZipFile(memo, "w") as z:
            z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                       f"<w:body><w:p>{body}</w:p></w:body></w:document>")
        self.assertEqual(mt.read_docx_paragraphs(memo), ["Returns 1.92x – DSCR."])
        model = self.tmp / "ORA_IRR_Coincide_v1.0.xlsx"
        make_xlsx(model, self.COINCIDING, ("Occupancy", "LTV"))
        self.assertEqual([r.status for r in mt.run_reader(memo, model)[0]], ["UNTIED"])


    # ---- v4.72 gate round 12 (F-152): format v3 memos keep the tags inline as written
    def _v3(self, lines, tag):
        memo = self.tmp / "V3_ICMemo_v1.0.docx"
        v3.start()
        v3.kpi_grid([("DSCR", lines[1].split()[-1] + tag, "base case", False)] * 4)
        for ln in lines:
            v3.para(f"{ln}{tag}.", lead="Reading.")
        v3.table(["Metric", "Value"], [["DSCR", lines[1].split()[-1] + tag]], [2, 2])
        v3.save(str(memo))
        return [(r.claim.text, r.claim.value, r.status) for r in mt.run(memo, self.model)[0]]

    def test_inline_source_tags_of_a_v3_memo_do_not_change_the_result(self):
        for lines in (self.RIGHT, self.WRONG):
            plain = self._v3(lines, "")
            self.assertGreaterEqual(len(plain), 6, plain)
            self.assertEqual(all(s == "TIED" for _, _, s in plain), lines is self.RIGHT, plain)
            for tag in (" [EST]", " [FORECAST]", " [DATA-GAP]", " [UNVERIFIED]", " [SPECULATIVE]", " [EST: broker] [UNVERIFIED]", " [SPECULATIVE: seller] [SPECULATIVE]"):
                self.assertEqual([(v, s) for _, v, s in self._v3(lines, tag)], [(v, s) for _, v, s in plain], tag)


    def test_a_tag_between_a_figure_and_its_metric_word_keeps_the_binding(self):   # gate round 13
        base = self.status(self._run(["The loan is sized at 8.39% LTV on the purchase."])[0])
        self.assertEqual([s for _, s in base], ["CONFLICT"], base)
        for tag in (" [EST]", " [FORECAST]", " [DATA-GAP]", " [UNVERIFIED]", " [SPECULATIVE]", " [EST: broker OM, page 4]"):
            got = self.status(self._run([f"The loan is sized at 8.39%{tag} LTV on the purchase."])[0])
            self.assertEqual([s for _, s in got], [s for _, s in base], tag)


    def test_a_metric_word_after_a_full_stop_does_not_bind_the_figure_before_it(self):   # v4.72 gate
        for tag in ("", " [FORECAST]", " [EST: broker]"):
            got = self.status(self._run([f"Equity multiple of 1.32x{tag}. DSCR of 1.32x."])[0])
            self.assertEqual([s for _, s in got], ["CONFLICT", "TIED"], (tag, got))
            got = self.status(self._run([f"Equity multiple of 2.08x{tag}; DSCR of 1.32x."])[0])
            self.assertEqual([s for _, s in got], ["TIED", "TIED"], (tag, got))
        for text in ("The loan is 65% LTV.", "The loan is 65%-LTV.", "The loan is 65% (LTV)."):   # bound: 65% against 60%
            got = self.status(self._run([text])[0])
            self.assertEqual([s for _, s in got], ["CONFLICT"], (text, got))
        for tag in ("", " [EST]"):                                              # a percent figure, then LTV
            got = self.status(self._run([f"Levered IRR of 60%{tag}. LTV is 60%."])[0])
            self.assertEqual([s for _, s in got], ["CONFLICT", "TIED"], (tag, got))

    def test_a_kit_memo_metric_word_after_a_full_stop_does_not_bind_either(self):   # superscript tags (format v2 kit)
        for p in ("Equity multiple of 1.32x [FORECAST]. DSCR of 1.32x.", "Equity multiple of 1.32x. DSCR of 1.32x.",
                  "Levered IRR of 60% [EST]. LTV is 60%."):
            memo = self.tmp / "KitStop_ICMemo_v1.0.docx"
            kit.start("h"); kit.para(p); kit.save(str(memo))
            got = [r.status for r in mt.run(memo, self.model)[0]]
            self.assertEqual(got, ["CONFLICT", "TIED"], (p, got))


    # v4.72 gate, second re-review: a wrong figure in the next clause must not tie because the figure before it
    # still "owns" the metric word (C3), and a spaced dash, an en dash or a bracket holding its own figure starts
    # a new clause (C2). Model: equity multiple 2.08x, DSCR 1.3167, LTV 60%.
    CLAUSE_CASES = [
        ("Equity multiple of 1.92x [FORECAST]. DSCR of 1.92x.", ["CONFLICT", "CONFLICT"]),
        ("Equity multiple of 1.92x. DSCR of 1.92x.", ["CONFLICT", "CONFLICT"]),
        ("Equity multiple of 1.92x; DSCR of 1.92x.", ["CONFLICT", "CONFLICT"]),
        ("Levered IRR of 65% [EST]. LTV is 65%.", ["CONFLICT", "CONFLICT"]),
        ("Equity multiple of 1.32x - DSCR of 1.32x.", ["CONFLICT", "TIED"]),
        ("Equity multiple of 1.32x [FORECAST] – DSCR of 1.32x.", ["CONFLICT", "TIED"]),
        ("Levered IRR of 60% [EST] – LTV is 60%.", ["CONFLICT", "TIED"]),
        ("Equity multiple of 1.32x [FORECAST] (DSCR 1.32x).", ["CONFLICT", "TIED"]),
        ("Equity multiple of 1.32x (DSCR 2.08x).", ["CONFLICT", "CONFLICT"]),   # 2.08x must not tie to the multiple
        ("Equity multiple of 2.08x - DSCR of 1.32x.", ["TIED", "TIED"]),
        ("The loan is 60% (LTV) at 1.32x DSCR.", ["TIED", "TIED"]),
        ("The loan is 65% (LTV).", ["CONFLICT"]),
        ("The loan is 65%-LTV.", ["CONFLICT"]),
        ("The loan is 65% – LTV.", ["UNTIED"]),   # an en dash joins clauses: left unbound, never tied to LTV
    ]

    def test_a_figure_in_the_next_clause_is_checked_against_its_own_metric(self):
        for text, want in self.CLAUSE_CASES:
            got = [s for _, s in self.status(self._run([text])[0])]
            self.assertEqual(got, want, text)

    def test_a_kit_memo_figure_in_the_next_clause_is_checked_against_its_own_metric(self):   # superscript tags
        for text, want in self.CLAUSE_CASES:
            memo = self.tmp / "KitClause_ICMemo_v1.0.docx"
            kit.start("h"); kit.para(text); kit.save(str(memo))
            got = [r.status for r in mt.run(memo, self.model)[0]]
            self.assertEqual(got, want, text)


    # v4.72 gate, third re-review: a figure with a metric word right after it that the binding rule rejects
    # must fail closed (UNTIED), never tie by value to an unrelated cell. The model holds coinciding values:
    # an equity multiple equal to the wrong DSCR, and an occupancy equal to the wrong LTV.
    COINCIDING = [("Occupancy", 0.65), ("DSCR", 1.3167), ("LTV", 0.60), ("Equity Multiple", 1.92)]
    HELD_CASES = [
        ("The loan runs 1.92x – DSCR.", ["UNTIED"]),
        ("The loan runs 1.92x — DSCR.", ["UNTIED"]),
        ("1.92x (DSCR basis)", ["UNTIED"]),
        ("1.92x (DSCR, lender)", ["UNTIED"]),
        ("65% (LTV, gross)", ["UNTIED"]),
        ("65% – LTV", ["UNTIED"]),
        ("65% — LTV", ["UNTIED"]),
        ("1.92x  DSCR", ["CONFLICT"]),
        ("1.92x	DSCR", ["CONFLICT"]),
        ("1.92x [FORECAST]  DSCR", ["CONFLICT"]),
        ("65%  LTV", ["CONFLICT"]),
        ("Equity multiple of 1.92x. DSCR of 1.32x.", ["TIED", "TIED"]),
        ("Occupancy is 65%. LTV is 60%.", ["TIED", "TIED"]),
        ("The loan is 60% (LTV).", ["TIED"]),
        # round-4 review: held forms the suite did not cover
        ("Returns 1.92x ... (DSCR).", ["UNTIED"]),
        ("LTV 60% vs 65% – LTV.", ["TIED", "UNTIED"]),
        ("Equity multiple over the full hold is 1.92x – DSCR.", ["UNTIED"]),
        # v4.73 R4: a metric word longer than the old 16-character window still binds the figure
        ("Returns 1.32x (equity multiple).", ["CONFLICT"]),
        ("Returns 1.92x (debt service coverage).", ["CONFLICT"]),
        ("Returns 1.92x (debt service coverage ratio).", ["UNTIED"]),   # bracket holds more than the word: held
        ("Returns 1.92x (equity multiple).", ["TIED"]),
        # v4.73: a named metric further on in the same sentence fails the figure closed
        ("Returns 1.92x — the DSCR.", ["UNTIED"]),
        ("Returns 1.92x (on a DSCR basis).", ["UNTIED"]),
        ("Returns 1.92x, which is the DSCR.", ["UNTIED"]),
        ("Returns 1.92x (see DSCR).", ["UNTIED"]),
        ("Returns 1.92x — i.e. DSCR.", ["UNTIED"]),
        ("Returns 65% – i.e. LTV.", ["UNTIED"]),
        ("Returns 65%, the loan-to-value at close.", ["UNTIED"]),
        # ...but not a metric word that leads its own figure, sits in the next sentence, or repeats the figure's metric
        ("Returns of 1.92x clear the DSCR test at 1.32x.", ["TIED", "TIED"]),
        ("Returns 1.92x and DSCR of 1.32x.", ["TIED", "TIED"]),
        ("Returns 1.92x. The DSCR is 1.32x.", ["TIED", "TIED"]),
        ("Returns 1.92x. The DSCR clears the floor.", ["TIED"]),
        ("DSCR over the ten-year hold is 1.32x, the DSCR at close.", ["TIED"]),
        ("The asset is 65% occupied, with the rent roll attached.", ["TIED"]),
        # v4.74: a tag with a ';' or ',' body is ordinary words, so the metric word after it holds the figure; a
        # superscript footnote digit does not hide the metric word (v4.73)
        ("Returns 1.92x [FORECAST; lender] – DSCR.", ["UNTIED"]),
        ("Returns 65% [EST: broker] LTV.", ["CONFLICT"]),
        ("Returns 1.92x¹ – DSCR.", ["UNTIED"]),
        ("Returns 65%² LTV.", ["CONFLICT"]),
        # v4.73: qualifier words between a figure and its metric word bind it ("1.92x levered DSCR" tied the equity multiple)
        ("Returns 1.92x levered DSCR.", ["CONFLICT"]),
        ("Returns 65% going-in LTV.", ["CONFLICT"]),
        ("Returns 1.92x (levered DSCR).", ["CONFLICT"]),
        ("Returns 1.92x stabilized DSCR, which clears.", ["CONFLICT"]),
        ("Returns 1.92x – levered DSCR.", ["UNTIED"]),
        ("Returns 1.92x (levered DSCR basis).", ["UNTIED"]),
        ("Returns 1.32x levered DSCR.", ["TIED"]),
        ("Returns 60% going-in LTV.", ["TIED"]),
        # v4.73 Opus review: one metric word on each side of a figure, naming different metrics: fail closed
        ("Leverage is 65% stabilized occupancy.", ["UNTIED"]),
        ("Leverage is 65% occupancy.", ["UNTIED"]),
        # a named metric followed by a limit word binds the figure as that metric; "vs." does not end the sentence
        ("We underwrite 1.92x, well above the equity multiple hurdle.", ["TIED"]),
        ("It runs at 1.92x against a DSCR floor of 1.25x.", ["UNTIED", "UNTIED"]),
        ("Returns 1.92x vs. the DSCR.", ["UNTIED"]),
        ("At 60% LTV the loan clears the 65% maximum LTV.", ["TIED", "UNTIED"]),   # no Max LTV cell: a limit ties only a limit cell
    ]

    # v4.73 Opus review A1-A3: a figure that binds a metric word across qualifier words must not take that word from
    # the next figure, which was then left with no metric and tied by value to an unrelated cell (exit 0).
    def test_a_qualified_figure_does_not_strip_the_next_figure_of_its_metric(self):
        for rows, pct, text, want in (
                ([("Year 1 DSCR", 1.45), ("Year 5 DSCR", 1.60), ("Equity Multiple", 1.92)], (),
                 "A 1.45x Year 1 DSCR rising to 1.92x by stabilization.", ["TIED", "CONFLICT"]),
                ([("Levered IRR", 0.141), ("Unlevered IRR", 0.095), ("Cash-on-Cash Return", 0.102)],
                 ("Levered IRR", "Unlevered IRR", "Cash-on-Cash Return"),
                 "The 14.1% levered IRR compares with 10.2% unlevered.", ["TIED", "CONFLICT"]),
                ([("Going-in Cap Rate", 0.0839), ("Exit Cap Rate", 0.095), ("Interest Rate", 0.09)],
                 ("Going-in Cap Rate", "Exit Cap Rate", "Interest Rate"),
                 "We buy at an 8.39% going-in cap rate and sell at 9.0%.", ["TIED", "CONFLICT"]),
                ([("LTV", 0.60), ("Max LTV", 0.65), ("Occupancy", 0.65)], ("LTV", "Max LTV", "Occupancy"),
                 "At 60% LTV the loan clears the 65% maximum LTV.", ["TIED", "TIED"]),
                ([("LTV", 0.60), ("Target LTV", 0.65), ("Occupancy", 0.65)], ("LTV", "Target LTV", "Occupancy"),
                 "The loan is sized to a 65% target LTV.", ["TIED"])):   # a limit word in the gap: ties the limit cell
            model = self._model(rows, pct)
            res = mt.run(self._memo([text]), model)[0]
            self.assertEqual([r.status for r in res], want, text)
            memo = self.tmp / "KitA_ICMemo_v1.0.docx"
            kit.start("h"); kit.para(text); kit.save(str(memo))
            self.assertEqual([r.status for r in mt.run(memo, model)[0]], want, ("kit", text))

    # v4.73 Opus re-review N1/N2: in run-on text the qualifier words after a figure may open the next clause, and a
    # qualifier after a $ figure belongs to the next figure. Wrong figures must fail; correct ones tie as on main.
    RUN_ON = [
        ([("Year 1 DSCR", 1.3167), ("Year 3 DSCR", 1.45)], (), [
            ("Year 1 DSCR 1.45x Year 3 DSCR 1.45x", ["CONFLICT", "TIED"]),
            ("Year 1 DSCR\t1.45x\tYear 3 DSCR\t1.45x", ["CONFLICT", "TIED"]),
            ("Year 1 DSCR of 1.45x-Year 3 DSCR of 1.45x", ["CONFLICT", "TIED"]),
            ("We show a Year 1 DSCR of 1.45x Year 3 DSCR detail in Exhibit B.", ["CONFLICT"]),
            ("Year 1 DSCR 1.32x Year 3 DSCR 1.45x", ["TIED", "TIED"])]),
        ([("Going-in Cap Rate", 0.0839), ("Exit Cap Rate", 0.09)], ("Going-in Cap Rate", "Exit Cap Rate"), [
            ("The going-in cap rate is 9.0% exit cap rate expansion of 50 bps assumed.", ["CONFLICT"]),
            ("Going-in cap rate 8.39% exit cap rate 9.0%", ["TIED", "TIED"])]),
        ([("Base IRR", 0.141), ("Bear IRR", -0.01)], ("Base IRR", "Bear IRR"), [
            ("Bear IRR 14.1% base IRR 14.1%", ["CONFLICT", "TIED"]),
            ("We pay $1,150,000 bear IRR is 14.1%.", ["UNTIED", "CONFLICT"])]),
        ([("Levered IRR", 0.141), ("Unlevered IRR", 0.102)], ("Levered IRR", "Unlevered IRR"), [
            ("Unlevered IRR 10.2% levered IRR 14.1%", ["TIED", "TIED"])]),
        ([("LTV", 0.60), ("Max LTV", 0.65)], ("LTV", "Max LTV"), [
            ("Our LTV is 65% target LTV.", ["CONFLICT"])]),
    ]

    def test_run_on_qualifier_words_do_not_rebind_a_figure(self):
        for rows, pct, cases in self.RUN_ON:
            model = self._model(rows, pct)
            for text, want in cases:
                res = mt.run(self._memo([text]), model)[0]
                self.assertEqual([r.status for r in res], want, text)
                memo = self.tmp / "KitRun_ICMemo_v1.0.docx"
                kit.start("h"); kit.para(text); kit.save(str(memo))
                self.assertEqual([r.status for r in mt.run(memo, model)[0]], want, ("kit", text))

    # v4.73 Opus re-review round 3. A $, % or tagged figure between two figures used to let the second take the next
    # clause's metric (C3/C4); a leading limit word was not read as a limit (C4d); correct prose with two metrics
    # failed (round-3 item 4). (text, plain statuses, kit statuses): kit prints the tag as a superscript mark.
    ROUND3 = [
        ([("Year 3 Occupancy", 0.65), ("Year 1 DSCR", 1.3167), ("Year 3 DSCR", 1.45), ("Base Equity Multiple", 1.92)],
         ("Year 3 Occupancy",), [
            ("Year 1 DSCR 1.32x Year 3 DSCR at 65% stabilized occupancy 1.92x base equity multiple 1.92x",
             ["TIED", "TIED", "UNTIED", "TIED"], None)]),
        ([("Year 1 NOI", 96432), ("Year 1 DSCR", 1.3167), ("Year 3 DSCR", 1.45), ("Year 5 DSCR", 1.60),
          ("Year 3 Occupancy", 0.65)], ("Year 3 Occupancy",), [
            ("Year 1 DSCR 1.32x Year 3 DSCR on $96,432 Year 1 NOI 1.60x Year 5 DSCR 1.60x",
             ["TIED", "TIED", "UNTIED", "TIED"], None),
            ("Year 1 DSCR 1.32x Year 3 DSCR [EST: 65% stabilized occupancy] 1.60x Year 5 DSCR 1.60x",
             ["TIED", "TIED", "CONFLICT", "TIED"], ["TIED", "CONFLICT", "TIED"]),
            ("Year 1 DSCR 1.32x Year 3 DSCR on $96,432 Year 1 NOI 1.45x Year 5 DSCR 1.60x",
             ["TIED", "TIED", "UNTIED", "TIED"], None)]),
        ([("Year 1 NOI", 96432), ("Year 1 DSCR", 1.3167), ("LTV", 0.60), ("Levered IRR", 0.141), ("Min DSCR", 1.25),
          ("Max LTV", 0.65), ("Target IRR", 0.15)], ("LTV", "Levered IRR", "Max LTV", "Target IRR"), [
            ("15.0% target IRR on $96,432 Year 1 NOI, 1.32x minimum DSCR", ["TIED", "TIED", "UNTIED"], None),
            ("15.0% target IRR on $96,432 Year 1 NOI, 1.25x minimum DSCR", ["TIED", "TIED", "TIED"], None),
            ("15.0% target IRR, max LTV 60%", ["TIED", "UNTIED"], None),
            ("Max LTV 65%", ["TIED"], None),
            ("Max LTV 60%", ["UNTIED"], None),
            ("The lender's minimum DSCR is 1.25x", ["TIED"], None),
            ("Target IRR 15.0%", ["TIED"], None),
            ("LTV 60% against a max LTV of 65%", ["TIED", "TIED"], None),
            # a limit word belongs to the figure its metric word is bound to, not the next or previous one
            ("65% max LTV 15.0% IRR", ["TIED", "CONFLICT"], None),
            ("IRR 15.0% max LTV 65%", ["CONFLICT", "TIED"], None),
            ("IRR 14.1% max LTV 65%", ["TIED", "TIED"], None),
            ("1.25x minimum DSCR 65% LTV", ["TIED", "CONFLICT"], None),
            ("IRR 15.0% minimum DSCR 1.25x", ["CONFLICT", "TIED"], None)]),
        # Each guard of the qualifier-tail exception on its own (mutations M23, M25, M32): the word before the figure
        # must be the tail's word itself, the tail must be the figure right before, and only that figure's tail is cut.
        ([("Purchase Price", 1150000), ("Year 1 DSCR", 1.3167), ("Year 3 DSCR", 1.45), ("Year 5 DSCR", 1.60)], (), [
            ("1.32x Year 1 DSCR and Year 3 DSCR 1.60x Year 5 DSCR 1.60x", ["TIED", "CONFLICT", "TIED"], None),
            ("1.32x Year 1 DSCR $1,150,000 1.60x Year 5 DSCR", ["TIED", "TIED", "CONFLICT"], None)]),
        ([("Base DSCR", 1.3167), ("Bear DSCR", 1.60), ("Occupancy", 0.65)], ("Occupancy",), [
            ("1.32x base DSCR; bear DSCR [EST: 65% stabilized occupancy] 1.32x", ["TIED", "TIED", "CONFLICT"],
             ["TIED", "CONFLICT"]),
            ("1.32x base DSCR¹; bear DSCR 1.32x", ["TIED", "CONFLICT"], None)]),   # a footnote mark in the tail
        ([("Going-in Cap Rate", 0.0839), ("Exit Cap Rate", 0.09), ("LTV", 0.60), ("Levered IRR", 0.141),
          ("Occupancy", 0.65)], ("Going-in Cap Rate", "Exit Cap Rate", "LTV", "Levered IRR", "Occupancy"), [
            ("8.39% going-in cap rate, 60% LTV", ["TIED", "TIED"], None),
            ("We buy at an 8.39% going-in cap rate and a 60% LTV.", ["TIED", "TIED"], None),
            ("8.39% going-in cap rate; 65% occupancy", ["TIED", "TIED"], None),
            ("Going-in cap rate of 8.39% levered IRR of 14.1%", ["TIED", "TIED"], None),
            ("Going-in cap rate 8.39%\tlevered IRR 14.1%", ["TIED", "TIED"], None),
            # the word right after 8.39% binds it (two-character rule), so the memo still fails, as on main
            ("Going-in cap rate of 8.39% IRR of 9.0%", ["UNTIED", "TIED"], None),
            ("Leverage is 60% occupancy", ["UNTIED"], None),
            ("Going-in cap rate of 9.0% levered IRR of 14.1%", ["CONFLICT", "TIED"], None),
            ("8.39% going-in cap rate, 65% LTV", ["TIED", "CONFLICT"], None)]),
    ]

    def test_a_table_cell_and_a_result_keep_the_earlier_figures_words(self):   # round-3 fuzz
        model = self._model([("Going-in Cap Rate", 0.0839), ("LTV", 0.60), ("Year 1 NOI", 96432),
                             ("Year 1 DSCR", 1.3167), ("Year 3 DSCR", 1.45), ("Max LTV", 0.65)],
                            ("Going-in Cap Rate", "LTV", "Max LTV"))
        for paras, want in ((["8.39% going-in cap rate", "60% LTV"], ["TIED", "TIED"]),
                            (["max LTV", "65%"], ["TIED"]),
                            (["max LTV", "60%"], ["UNTIED"]),
                            (["8.39% going-in cap rate", "65% LTV"], ["TIED", "CONFLICT"]),
                            (["8.39% going-in cap rate on $96,432 Year 1 NOI, 1.32x DSCR"], ["TIED", "TIED", "TIED"])):
            res = mt.run_reader(self._memo(paras), model)[0]
            self.assertEqual([r.status for r in res], want, paras)

    def test_a_table_cell_owns_only_a_tail_the_previous_cell_figure_bound(self):   # round-4 review C1, C3
        dscr = self._model([("Year 1 DSCR", 1.3167), ("Year 3 DSCR", 1.45), ("Year 5 DSCR", 1.60)])
        caps = self._model([("Going-in Cap Rate", 0.0839), ("Exit Cap Rate", 0.09), ("Levered IRR", 0.141)],
                           ("Going-in Cap Rate", "Exit Cap Rate", "Levered IRR"))
        ltv = self._model([("LTV", 0.60), ("Max LTV", 0.65)], ("LTV", "Max LTV"))
        for model, paras, want in (
                (dscr, ["Year 1 DSCR 1.32x Year 3 DSCR", "1.60x Year 5 DSCR"], ["TIED", "CONFLICT"]),
                (dscr, ["1.32x Year 1 DSCR", "1.60x Year 5 DSCR"], ["TIED", "TIED"]),
                (caps, ["going-in cap rate 8.39% exit cap rate", "14.1% levered IRR"], ["TIED", "UNTIED"]),
                (caps, ["8.39% going-in cap rate", "14.1% levered IRR"], ["TIED", "TIED"]),
                # the 60% stays a result (round 4 read "Max LTV /" as its limit); the 65% binds nothing, as on main
                (ltv, ["LTV / Max LTV", "60% / 65%"], ["TIED", "UNTIED"]),
                (ltv, ["Max LTV", "65%"], ["TIED"]),
                (ltv, ["LTV 65% max LTV", "65%"], ["CONFLICT", "TIED"]),   # the limit word labels the next cell
                (ltv, ["LTV 60% max LTV", "65%"], ["TIED", "TIED"]),
                (dscr, ["Year 1 DSCR 1.32x [EST: 1.45x Year 3 DSCR]", "1.60x Year 5 DSCR"],   # M36: a tagged figure's
                 ["TIED", "TIED", "CONFLICT"])):                                            # tail is not carried
            res = mt.run_reader(self._memo(paras), model)[0]
            self.assertEqual([r.status for r in res], want, paras)

    def test_a_limit_written_after_its_metric_word_is_a_limit(self):   # round-5 review R1-R3, C5
        dscr = self._model([("Year 1 DSCR", 1.3167), ("Year 3 DSCR", 1.45), ("Min DSCR", 1.25),
                            ("Bear Equity Multiple", 1.32)])
        irr = self._model([("Levered IRR", 0.141), ("Target IRR", 0.15)], ("Levered IRR", "Target IRR"))
        ltv = self._model([("LTV", 0.60), ("Max LTV", 0.65)], ("LTV", "Max LTV"))
        for model, paras, want in (
                # R1: the floor is the limit, not the Year 3 result the earlier figure named
                (dscr, ["Year 3 DSCR 1.45x [FORECAST: lender]; 1.45x DSCR floor."], ["TIED", "UNTIED"]),
                (dscr, ["Year 3 DSCR 1.45x [FORECAST: lender]; 1.25x DSCR floor."], ["TIED", "TIED"]),
                # R2: "DSCR covenant" labels the second figure, which must not tie the 1.32x multiple by value
                (dscr, ["Year 1 DSCR 1.32x [EST: lender] DSCR covenant 1.32x."], ["TIED", "UNTIED"]),
                (dscr, ["Year 1 DSCR 1.32x [EST: lender] DSCR covenant 1.25x."], ["TIED", "TIED"]),
                (dscr, ["1.25x DSCR covenant"], ["TIED"]),
                # R3: the first cell's own figure bound the limit words; the next cell is not that limit
                (dscr, ["1.25x minimum DSCR", "1.25x"], ["TIED", "CONFLICT"]),
                (irr, ["15.0% target IRR", "15.0%"], ["TIED", "CONFLICT"]),
                # C5: a word before the figure in its own cell keeps it from being the label cell's limit
                (ltv, ["Max LTV", "Actual 60%"], ["TIED"])):
            res = mt.run_reader(self._memo(paras), model)[0]
            self.assertEqual([r.status for r in res], want, paras)
        one = self._model([("DSCR", 1.3167), ("Min DSCR", 1.25), ("Equity Multiple", 1.92)])
        mixed = self._model([("Exit Cap Rate", 0.09), ("DSCR", 1.3167), ("Min DSCR", 1.25)], ("Exit Cap Rate",))
        for model, paras, want in (
                # the limit words lead the 1.25x, so the 1.32x stays the result (M41)
                (one, ["DSCR 1.32x DSCR covenant 1.25x."], ["TIED", "TIED"]),
                # "DSCR covenant" before a figure bound to DSCR makes it the limit (M46)
                (mixed, ["Exit cap rate 9.0%, DSCR covenant 1.25x."], ["TIED", "TIED"]),
                (mixed, ["Exit cap rate 9.0%, DSCR covenant = 1.32x."], ["TIED", "UNTIED"]),
                # the DSCR went to the 1.32x before it; "DSCR covenant" still makes the second figure that limit, so a
                # wrong covenant never ties the DSCR result by value (M42; v4.72 tied it)
                (one, ["1.32x DSCR covenant 1.32x."], ["TIED", "UNTIED"]),
                # a figure with its own DSCR before it does not take the DSCR that leads the next figure, tagged
                # or not, so a wrong 1.92x is checked as a DSCR and never ties the equity multiple by value
                (one, ["DSCR 1.32x [EST: lender] DSCR 1.92x."], ["TIED", "CONFLICT"]),
                (one, ["DSCR 1.32x DSCR 1.92x."], ["TIED", "CONFLICT"])):
            res = mt.run_reader(self._memo(paras), model)[0]
            self.assertEqual([r.status for r in res], want, paras)
        lim = self._model([("LTV", 0.60), ("Max LTV", 0.65), ("Levered IRR", 0.141), ("Target IRR", 0.15),
                           ("DSCR", 1.3167), ("Min DSCR", 1.25)], ("LTV", "Max LTV", "Levered IRR", "Target IRR"))
        for model, paras, want in (
                # "LTV max" may be the limit or the result: held, never tied to the Max LTV cell (round-5 fuzz)
                (lim, ["A 60% LTV vs. 65% LTV max."], ["TIED", "UNTIED"]),
                # a limit word that opens the next metric's clause is not this figure's
                (lim, ["15.0% IRR minimum DSCR 1.25x"], ["CONFLICT", "TIED"]),
                (lim, ["1.25x DSCR target IRR 15.0%"], ["CONFLICT", "TIED"]),
                (lim, ["14.1% IRR minimum DSCR 1.25x"], ["TIED", "TIED"]),
                # a limit that inherits an earlier figure's year is checked against the limit cell, never that
                # year's result cell (round-5 fuzz)
                (dscr, ["Year 3 DSCR 1.45x [FORECAST: lender]; Min DSCR: 1.45x."], ["TIED", "UNTIED"]),
                (dscr, ["Year 3 DSCR 1.45x [FORECAST: lender]; Min DSCR: 1.25x."], ["TIED", "TIED"])):
            res = mt.run_reader(self._memo(paras), model)[0]
            self.assertEqual([r.status for r in res], want, paras)

    def test_a_semicolon_or_comma_tag_does_not_join_the_words_around_it(self):   # round 5: Gabriel's call, narrow tags
        model = self._model([("Year 1 NOI", 96432), ("Purchase Price", 1150000), ("Loan Amount", 690000),
                             ("LTV", 0.60), ("Exit Cap Rate", 0.09)], ("LTV", "Exit Cap Rate"))
        for text, want in (("Year 1 NOI: $96,432 [FORECAST; lender], price: $690,000.", ["TIED", "CONFLICT"]),
                           ("Year 1 NOI: $96,432 [EST, OM], price: $1,150,000.", ["TIED", "TIED"]),
                           ("Exit cap rate 9.0% [FORECAST; lender] LTV 9.0%.", ["TIED", "CONFLICT"]),
                           # plain text only: the format v2 kit prints the tag as a superscript mark, which is dropped
                           ("Returns 9.0% [EST, broker] LTV.", ["UNTIED"])):
            res = mt.run(self._memo([text]), model)[0]
            self.assertEqual([r.status for r in res], want, text)

    def test_a_limit_noun_belongs_to_the_metric_before_it(self):   # round 5: "DSCR floor", never "floor LTV"
        model = self._model([("LTV", 0.60), ("Max LTV", 0.65), ("DSCR", 1.3167), ("Min DSCR", 1.25)], ("LTV", "Max LTV"))
        for paras, want in ((["1.32x DSCR floor LTV 65%"], ["UNTIED", "CONFLICT"]),   # both wrong
                            (["1.25x DSCR floor LTV 60%"], ["TIED", "TIED"]),
                            (["1.25x DSCR floor LTV", "65%"], ["TIED", "CONFLICT"]),
                            (["DSCR floor LTV", "65%"], ["CONFLICT"]),
                            (["covenant LTV 65%"], ["TIED"])):
            res = mt.run_reader(self._memo(paras), model)[0]
            self.assertEqual([r.status for r in res], want, paras)

    def test_a_limit_keeps_the_year_and_case_in_its_own_words(self):   # round-5 fuzz (1.13M and table-cell sets)
        model = self._model([("Year 1 DSCR", 1.3167), ("Min DSCR", 1.25), ("Levered IRR", 0.141), ("Target IRR", 0.15),
                             ("Going-in Cap Rate", 0.0839), ("Year 1 NOI", 96432)],
                            ("Levered IRR", "Target IRR", "Going-in Cap Rate"))
        for paras, want in ((["Levered IRR is 15.0% minimum DSCR detail follows."], ["UNTIED"]),
                            (["Going-in cap rate 8.39% Year 1 DSCR / 1.25x minimum DSCR"], ["TIED", "UNTIED"]),
                            (["Going-in cap rate 8.39% Year 1 DSCR", "1.25x minimum DSCR"], ["TIED", "UNTIED"]),
                            (["Year 1 DSCR 1.32x, minimum DSCR 1.25x"], ["TIED", "TIED"]),   # not the 1.32x's year
                            (["Year 1 DSCR 1.32x, minimum DSCR 1.32x"], ["TIED", "UNTIED"]),
                            (["$96,432 (Year 1 NOI) vs. a DSCR covenant of 1.32x"], ["TIED", "UNTIED"]),
                            (["$96,432 (Year 1 NOI) vs. a DSCR covenant of 1.25x"], ["TIED", "TIED"]),
                            (["$96,432 Year 1 NOI, 1.32x DSCR"], ["TIED", "TIED"])):   # a result keeps it
            res = mt.run_reader(self._memo(paras), model)[0]
            self.assertEqual([r.status for r in res], want, paras)

    def test_a_tag_that_splits_a_figure_does_not_cut_the_next_qualifiers(self):   # round-4 review C2 (M23)
        model = self._model([("Going-in Cap Rate", 0.0839), ("Exit Cap Rate", 0.09)],
                            ("Going-in Cap Rate", "Exit Cap Rate"))
        res = mt.run(self._memo(["Buy at 8.39% going-in cap rate, 5 [EST] x exit cap rate 9.0%."]), model)[0]
        self.assertEqual([(r.claim.text, r.status) for r in res], [("8.39%", "TIED"), ("9.0%", "TIED")])

    def test_a_figure_between_two_figures_ends_the_qualifier_exception(self):
        for rows, pct, cases in self.ROUND3:
            model = self._model(rows, pct)
            for text, want, want_kit in cases:
                res = mt.run_reader(self._memo([text]), model)[0]
                self.assertEqual([r.status for r in res], want, text)
                memo = self.tmp / "KitR3_ICMemo_v1.0.docx"
                kit.start("h"); kit.para(text); kit.save(str(memo))
                self.assertEqual([r.status for r in mt.run_reader(memo, model)[0]], want_kit or want, ("kit", text))

    def test_a_superscript_digit_inside_a_number_is_kept(self):   # v4.73 Opus review C4
        run = lambda t, sup=False: ("<w:r>" + ('<w:rPr><w:vertAlign w:val="superscript"/></w:rPr>' if sup else "") + f'<w:t xml:space="preserve">{t}</w:t></w:r>')
        for body, want in ((run("DSCR of 1.3") + run("8", True) + run("x."), "DSCR of 1.38x."),
                           (run("Returns 1") + run(",9", True) + run("2x."), "Returns 1,92x."),
                           (run("Returns 1.92x") + run("3", True) + run(" and 65%") + run("4", True) + run("."), "Returns 1.92x and 65%.")):
            memo = self.tmp / "sup.docx"
            with zipfile.ZipFile(memo, "w") as z:
                z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                           f"<w:body><w:p>{body}</w:p></w:body></w:document>")
            self.assertEqual(mt.read_docx_paragraphs(memo), [want])

    def test_qualifier_words_after_a_figure_bind_and_select_the_cell(self):   # v4.73
        model = self._model([("Going-in Cap Rate", 0.0839), ("Exit Cap Rate", 0.09), ("Levered IRR", 0.141),
                             ("Unlevered IRR", 0.102), ("Capex Reserve", 40000), ("Year 1 NOI", 96432)],
                            ("Going-in Cap Rate", "Exit Cap Rate", "Levered IRR", "Unlevered IRR"))
        for text, want in (("We buy at an 8.39% going-in cap rate and sell at a 9.0% exit cap rate.", ["TIED", "TIED"]),
                           ("The 14.1% levered IRR and the 10.2% unlevered IRR both clear.", ["TIED", "TIED"]),
                           ("The 10.2% levered IRR clears.", ["CONFLICT"]),
                           ("A $40,000 capex reserve covers the roof, which keeps NOI intact.", ["TIED"])):
            res = mt.run_reader(self._memo([text]), model)[0]
            self.assertEqual([r.status for r in res], want, text)
            memo = self.tmp / "KitQual_ICMemo_v1.0.docx"   # and as an ora_memo_kit memo
            kit.start("h"); kit.para(text); kit.save(str(memo))
            self.assertEqual([r.status for r in mt.run_reader(memo, model)[0]], want, ("kit", text))

    # Round 6: wrong figures this version's reader ties and v4.72 fails. The gate needs both readers to pass.
    V472_ONLY = (["DSCR", "Min DSCR", "1.25x", "1.32x"], ["Levered IRR", "Target IRR", "15.0%", "14.1%"],
                 ["LTV", "Max LTV", "65%", "65%"], ["LTV and Max LTV", "65%"], ["Returns are on target - IRR 15.0%."],
                 ["Leverage is under the limit - LTV 65%."], ["65% LTV - limit not breached."],
                 ["Within covenant DSCR is 1.25x."], ["LTV: 60% max - DSCR: 1.25x min"], ["60% LTV max - DSCR 1.25x"])

    def _gate_model(self):
        return self._model([("Year 1 DSCR", 1.3167), ("Min DSCR", 1.25), ("LTV", 0.60), ("Max LTV", 0.65),
                            ("Levered IRR", 0.141), ("Target IRR", 0.15), ("Stabilized Occupancy", 0.65), ("Loan Amount", 690000)],
                           ("LTV", "Max LTV", "Levered IRR", "Target IRR", "Stabilized Occupancy"))

    def test_a_memo_the_v472_reader_fails_does_not_pass(self):
        model = self._gate_model()
        for paras in self.V472_ONLY:
            memo = self._memo(paras)
            new, gate = mt.run_reader(memo, model)[0], mt.run(memo, model)[0]
            self.assertFalse(any(r.status in mt.FAILING for r in new), ("the reader alone passes it", paras))
            self.assertEqual(len(gate), len(new), paras)   # one row per figure, not two
            self.assertTrue(any(r.status in mt.FAILING and "v4.72 reading" in r.note for r in gate), paras)
            self.assertEqual(mt.main([str(memo), str(model), "--out", str(self.tmp / "r.md")]), 1, paras)

    def test_limit_words_and_the_next_figure(self):   # round 6: branches no test covered
        model = self._gate_model()
        for paras, want in ((["LTV 60% max loan amount $690,000"], ["TIED", "TIED"]),
                            (["LTV 60% maximum LTV", "65% of purchase price on the loan amount at closing"],
                             ["UNTIED", "TIED"])):   # the 65% is not "maximum LTV"; it ties the occupancy value
            res = mt.run_reader(self._memo(paras), model)[0]
            self.assertEqual([r.status for r in res], want, paras)

    def test_a_memo_this_reader_fails_does_not_pass(self):   # v4.72 passes each of these
        model = self._model([("DSCR", 1.3167), ("Equity Multiple", 1.92)])
        memo = self._memo(["Returns 1.32x (equity multiple)."])
        self.assertFalse(any(r.status in mt.FAILING for r in mt.v472.run(memo, model)[0]))
        self.assertEqual([r.status for r in mt.run(memo, model)[0]], ["CONFLICT"])

    def test_a_figure_only_the_v472_reader_fails_is_never_dropped(self):
        claim = dict(text="65%", kind="pct", value=0.65, half_unit=0.005, context="", metric="ltv", paragraph=2)
        new = [mt.Result(mt.Claim(**claim), "TIED", "S!B1")]
        old = [mt.v472.Result(mt.v472.Claim(**claim), "TIED"), mt.v472.Result(mt.v472.Claim(**claim), "UNTIED"),
               mt.v472.Result(mt.v472.Claim(**{**claim, "text": "9%"}), "CONFLICT", note="n"),
               mt.v472.Result(mt.v472.Claim(**{**claim, "paragraph": 3}), "AMBIGUOUS")]
        self.assertEqual([r.status for r in mt.both_pass(new, old, {2, 3})], ["TIED", "UNTIED", "CONFLICT", "AMBIGUOUS"])
        self.assertEqual([r.status for r in mt.both_pass(new, [], {2, 3})], ["TIED"])
        self.assertEqual([(r.claim.text, r.status) for r in mt.both_pass(new, old[2:3], {2, 3})],   # one figure each, not the same
                         [("65%", "TIED"), ("9%", "CONFLICT")])
        new.append(mt.Result(mt.Claim(**{**claim, "paragraph": 3}), "TIED", "S!B1"))   # the failure lands on its own row
        self.assertEqual([(r.claim.paragraph, r.status) for r in mt.both_pass(new, old[3:], {2, 3})], [(2, "TIED"), (3, "AMBIGUOUS")])

    def _footnoted(self, paras):
        """a memo whose "^1^" parts are superscript runs; a list of parts is one paragraph."""
        memo = self.tmp / "m.docx"
        run = lambda t: ("<w:r>" + ('<w:rPr><w:vertAlign w:val="superscript"/></w:rPr>' if t[0] == "^" else "")
                         + f'<w:t xml:space="preserve">{t.strip("^")}</w:t></w:r>')
        body = "".join("<w:p>" + "".join(map(run, p)) + "</w:p>" for p in paras)
        with zipfile.ZipFile(memo, "w") as z:
            z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                       f"<w:body>{body}</w:body></w:document>")
        return memo

    def test_a_v472_failure_is_never_put_on_another_figures_row(self):   # round 7, F1
        model = self._gate_model()
        fails = "Within covenant DSCR is 1.25x."   # only the v4.72 reader fails this 1.25x
        # v4.72 reads "1.25x" + superscript "1" as "1.25x1", not a figure, so its first 1.25x is this reader's second one
        for first, want in (("DSCR floor of 1.25x", "TIED"), ("Year 1 DSCR 1.25x", "CONFLICT")):
            memo = self._footnoted([[first, "^1^", ". " + fails]])
            self.assertEqual([r.status for r in mt.run_reader(memo, model)[0]], [want, "TIED"], first)
            self.assertEqual([r.status for r in mt.v472.run(memo, model)[0]], ["CONFLICT"], first)
            res = mt.run(memo, model)[0]
            self.assertEqual([r.status for r in res], [want, "TIED", "CONFLICT"], first)
            self.assertIn("do not read this memo's paragraphs alike", res[2].note, first)
            self.assertIn("covenant DSCR is 1.25x", res[2].claim.context, first)
        # a paragraph that is only a footnote mark is left out by this reader, so the two number the paragraphs differently
        memo = self._footnoted([["^1^"], [fails], ["DSCR floor of 1.25x."]])
        res = mt.run(memo, model)[0]
        self.assertEqual([r.status for r in res], ["TIED", "TIED", "CONFLICT"])
        self.assertIn("covenant DSCR is 1.25x", res[2].claim.context)
        memo = self._footnoted([["^1^"], [fails], [fails]])   # alike, but v4.72's paragraph 2 is this reader's paragraph 1
        self.assertEqual([r.status for r in mt.run(memo, model)[0]], ["TIED", "TIED", "CONFLICT", "CONFLICT"])

    def test_two_figures_hidden_by_two_footnotes_are_not_taken_for_one(self):   # round 8
        # the "1" hides the first 1.25x from v4.72; "* 2026" hides the second from this reader. Each lists one 1.25x.
        model = self._model([("Min DSCR", 1.25), ("Year 1 DSCR", 1.40), ("Year 3 DSCR", 1.45)], ())
        for first, year, want in (("Minimum DSCR", None, "TIED"), ("Year 3 DSCR", "3", "CONFLICT")):
            memo = self._footnoted([[f"{first} 1.25x", "^1^", ". Year 1 DSCR 1.25x", "^*^", " 2026 budget."]])
            self.assertEqual([(r.claim.year, r.status) for r in mt.run_reader(memo, model)[0]], [(year, want)], first)
            self.assertEqual([(r.claim.year, r.status) for r in mt.v472.run(memo, model)[0]], [("1", "CONFLICT")], first)
            self.assertEqual([(r.claim.year, r.status) for r in mt.run(memo, model)[0]],
                             [(year, want), ("1", "CONFLICT")], first)

    def test_a_v472_failure_outranks_near(self):   # round 7, F2
        memo, model = self._memo(["Returns are on target - IRR 15.05%."]), self._gate_model()
        self.assertEqual([r.status for r in mt.run_reader(memo, model)[0]], ["NEAR"])
        self.assertIn(mt.run(memo, model)[0][0].status, mt.FAILING)
        self.assertEqual(mt.main([str(memo), str(model), "--out", str(self.tmp / "r.md")]), 1)

    def test_a_memo_the_v472_reader_cannot_read_is_an_input_error(self):
        with mock.patch.object(mt.v472, "run", side_effect=ValueError("no figures")):
            self.assertEqual(mt.main([str(self._memo(["DSCR of 1.32x"])), str(self._gate_model())]), 2)

    def test_the_v472_reader_gets_the_same_options(self):
        memo, model = self._memo(["DSCR of 1.32x"]), self._gate_model()
        with mock.patch.object(mt.v472, "run", wraps=mt.v472.run) as old:
            mt.run(memo, model, 0.7, ["^9%$"], True)
        self.assertEqual(old.call_args.args, (memo, model, 0.7, ["^9%$"], True))

    def test_the_v472_reader_is_the_released_file(self):
        """memo_tieout_v472.py is v4.72 (bce42bf) byte for byte, line endings aside. Never edit it."""
        src = Path(mt.v472.__file__).read_bytes().replace(b"\r\n", b"\n")
        self.assertEqual(hashlib.sha256(src).hexdigest(),
                         "5307cdc8a4426766262fca94e46939f61d0a31cb70f879fcf9d3b7fdc347eda5")

    def _coinciding_model(self):
        path = self.tmp / "ORA_IRR_Coincide_v1.0.xlsx"
        make_xlsx(path, self.COINCIDING, ("Occupancy", "LTV"))
        return path

    def test_a_metric_word_the_rule_rejects_fails_the_figure_closed(self):
        model = self._coinciding_model()
        for text, want in self.HELD_CASES:
            res = mt.run(self._memo([text]), model)[0]
            self.assertEqual([r.status for r in res], want, text)
            if want == ["UNTIED"]:
                self.assertIn("not tied by value", res[0].note, text)

    def test_a_kit_memo_metric_word_the_rule_rejects_fails_the_figure_closed(self):   # superscript tags
        model = self._coinciding_model()
        for text, want in self.HELD_CASES:
            memo = self.tmp / "KitHeld_ICMemo_v1.0.docx"
            kit.start("h"); kit.para(text); kit.save(str(memo))
            self.assertEqual([r.status for r in mt.run(memo, model)[0]], want, text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
