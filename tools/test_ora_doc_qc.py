"""Tests for the shared QC runner, tools/ora_doc_qc.py."""
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ora_doc_qc  # noqa: E402


def _boom(ctx):
    raise ValueError("boom")


class RunChecksTests(unittest.TestCase):
    def severity(self, sev):
        [r] = ora_doc_qc.run_checks({}, [("X1", sev, "title", None, _boom)])
        self.assertIn("check error: boom", r["detail"])
        return r["severity"]

    def test_a_crashing_check_is_never_reported_below_its_own_severity(self):
        self.assertEqual(self.severity("BLOCK"), "BLOCK")
        self.assertEqual(self.severity("HIGH"), "HIGH")

    def test_a_crashing_low_check_is_still_raised_to_med(self):
        self.assertEqual(self.severity("LOW"), "MED")
        self.assertEqual(self.severity("MED"), "MED")

    def test_a_crash_does_not_hide_other_checks(self):
        rows = ora_doc_qc.run_checks({}, [("X1", "LOW", "a", None, _boom),
                                          ("X2", "BLOCK", "b", None, lambda c: True)])
        self.assertEqual([r["id"] for r in rows], ["X2", "X1"])


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def _t(text, tag="t"):
    return f"<w:r><w:{tag}>{text}</w:{tag}></w:r>"


class TrackedDeletionTests(unittest.TestCase):
    """Struck text is not in the document being signed, so no check may read it."""

    def extract(self, body, header="", footer=""):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "a.docx"
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("word/document.xml", f"<w:document {W}><w:body>{body}</w:body></w:document>")
                z.writestr("word/header1.xml", f"<w:hdr {W}>{header}</w:hdr>")
                z.writestr("word/footer1.xml", f"<w:ftr {W}>{footer}</w:ftr>")
            return ora_doc_qc.extract(str(path), min_words=0, want_footer=True)

    def test_deleted_and_moved_from_text_is_dropped(self):
        body = (f'<w:p>{_t("KEEP")}<w:del w:id="1">{_t("STRUCK", "delText")}</w:del>'
                f'<w:ins w:id="2">{_t("ADDED")}</w:ins><w:moveFrom w:id="3">{_t("MOVED")}</w:moveFrom>'
                f'<w:moveTo w:id="4">{_t("LANDED")}</w:moveTo></w:p>')
        text, meta = self.extract(body, header=body, footer=body)
        for part in (text, meta["headers"], meta["footer"]):
            self.assertEqual([w for w in ("KEEP", "STRUCK", "ADDED", "MOVED", "LANDED") if w in part],
                             ["KEEP", "ADDED", "LANDED"])
        self.assertEqual(meta["tracked_changes"], 2)

    def test_a_deleted_paragraph_mark_does_not_swallow_live_text(self):
        body = (f'<w:p><w:pPr><w:rPr><w:del w:id="1"/></w:rPr></w:pPr>{_t("LIVE")}</w:p>'
                f'<w:p><w:moveFromRangeStart w:id="5"/>{_t("ALSO")}<w:del w:id="2">{_t("STRUCK", "delText")}</w:del></w:p>')
        text, _ = self.extract(body)
        self.assertIn("LIVE", text)
        self.assertIn("ALSO", text)
        self.assertNotIn("STRUCK", text)

    def test_a_quoted_angle_bracket_does_not_open_a_span(self):
        text, _ = self.extract(f'<w:p><w:pPr><w:rPr><w:del w:id="1" w:author="A > B"/></w:rPr></w:pPr>{_t("LIVE")}</w:p>'
                               f'<w:p><w:del w:id="2">{_t("STRUCK", "delText")}</w:del></w:p>')
        self.assertIn("LIVE", text)

    def test_an_abbreviation_does_not_end_a_sentence(self):
        self.assertEqual(len(ora_doc_qc.sentences({"t": "Under Sec. 4 Sample Co. Inc. Shall pay. Owner agrees."})), 2)


class PeriodTests(unittest.TestCase):
    def days(self, text):
        return [p.days for p in ora_doc_qc.periods(text)]

    def test_periods_are_read_in_digits_and_words(self):
        for text, want in (("within 180 days", 180), ("a 180-day tail", 180), ("fourteen (14) days", 14),
                           ("one hundred eighty (180) days", 180), ("one hundred and twenty days", 120),
                           ("twenty-one (21) calendar days", 21), ("six (6) months", 180), ("two weeks", 14),
                           ("one year", 365), ("10 (ten) business days", 10), ("72 hours", 3), ("1,095 days", 1095), ("1.5 years", 547.5), ("six (6) full calendar months", 180),
                           ("a twelve-(12)-month period", 360), ("10 or more days", 10), ("ten (10) banking days", 10),
                           ("one thousand days", 1000), ("one or two years", 365), ("item 2 or 30 days", 30), ("June 1 to 30 days", 30)):
            self.assertEqual(self.days(text), [want], text)

    def test_other_numbers_are_not_periods(self):
        self.assertEqual(self.days("Section 180 applies. Ten units. Pay $30 daily."), [])


class HeaderFooterTextTests(unittest.TestCase):
    def text(self, header):
        return ora_doc_qc.header_footer_text({"headers": header, "footer": ""}).strip()

    def test_status_labels_are_dropped(self):
        for label in ("[DRAFT]", "[DRAFT 12-31-2026]", "[DRAFT - FOR DISCUSSION ONLY]", "[DRAFT V2]",
                      "[DRAFT \u2013 FOR REVIEW]", "[PRIVILEGED AND CONFIDENTIAL]", "[FINAL]",
                      "[SIGNATURES ON FOLLOWING PAGE]", "[THIS PAGE INTENTIONALLY LEFT BLANK]"):
            self.assertEqual(self.text(label), "", label)

    def test_unfilled_fields_are_kept(self):
        for token in ("[OWNER NAME]", "[DRAFT TENANT NAME]", "[FINAL RENT]", "[DATE]"):
            self.assertEqual(self.text(token), token)

    def test_odd_spaces_and_dashes_cannot_hide_a_field(self):
        self.assertEqual(self.text("[OWNER\u00a0NAME]"), "[OWNER NAME]")
        self.assertEqual(self.text("[OWNER \u2013 NAME]"), "[OWNER - NAME]")

    def test_long_dashed_or_dated_text_stays_fast(self):
        start = time.perf_counter()
        for text in ("[DRAFT " + "-" * 400 + " X]", "[DRAFT " + "12-31-2026 " * 60 + "X]"):
            self.assertEqual(self.text(text), text)
        self.assertLess(time.perf_counter() - start, 2)


if __name__ == "__main__":
    unittest.main()
