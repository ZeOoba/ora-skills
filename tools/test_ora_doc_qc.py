"""Tests for the shared QC runner, tools/ora_doc_qc.py."""
import sys
import time
import unittest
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
