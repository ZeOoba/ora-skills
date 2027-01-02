"""Regression tests for pma_qc.py, run against the shipped fixtures.

The expected check ids are the recorded behaviour of the 34-check registry.
If a deliberate rule change moves them, update the sets in the same commit.
"""
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "pma_qc.py"
FEE_STACK = HERE.parent / "scripts" / "fee_stack.py"


def make_docx(path, body, header="", footer=""):
    def part(tag, text):
        paras = "".join(f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>" for t in text.splitlines() if t)
        return (f'<w:{tag} xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                f"{paras}</w:{tag}>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", part("document", body))
        z.writestr("word/header1.xml", part("hdr", header))
        z.writestr("word/footer1.xml", part("ftr", footer))
    return path


def fee_stack(*args):
    p = subprocess.run([sys.executable, str(FEE_STACK), "--json", *args],
                       capture_output=True, text=True, encoding="utf-8")
    return json.loads(p.stdout)


def run(path, *flags):
    p = subprocess.run([sys.executable, str(SCRIPT), str(path), "--json", *flags],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p


def failed_ids(p):
    data = json.loads(p.stdout)
    doc = data[0] if isinstance(data, list) else data
    rows = doc.get("failures") or doc.get("findings") or doc.get("results")
    return {r["id"] for r in rows}


class PmaQcTests(unittest.TestCase):
    def test_defective_form_blocks(self):
        p = run(HERE / "pm19_defective_fixture.txt")
        self.assertEqual(p.returncode, 1)
        ids = failed_ids(p)
        self.assertEqual(len(ids), 23)
        self.assertTrue({"P1", "P3", "P6", "P32", "P33"} <= ids, ids)

    def test_pm19_language_clears_both_pm19_checks(self):
        ids = failed_ids(run(HERE / "pm19_remediated_fixture.txt"))
        self.assertFalse({"P32", "P33"} & ids, ids)

    def test_remediated_form_fails_only_p33(self):
        # The fixture predates P33 and has no Owner countersignature threshold.
        p = run(HERE / "remediated_fixture.txt")
        self.assertEqual(failed_ids(p), {"P33"})
        self.assertEqual(p.returncode, 1)

    def test_unfilled_token_blocks_unless_allowed(self):
        text = (HERE / "remediated_fixture.txt").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "agreement.txt"
            f.write_text(text + "\nThe fee is [FEE AMOUNT] per month.\n", encoding="utf-8")
            self.assertIn("P5", failed_ids(run(f)))
            self.assertNotIn("P5", failed_ids(run(f, "--allow-tokens")))

    def test_unfilled_token_in_header_or_footer_blocks(self):
        body = "The Manager shall manage the property for the Owner under this Agreement. " * 20
        with tempfile.TemporaryDirectory() as d:
            clean = make_docx(Path(d) / "clean.docx", body, "Management Agreement", "Page 1")
            self.assertNotIn("P5", failed_ids(run(clean)))
            labels = make_docx(Path(d) / "labels.docx", body, "[DRAFT]", "[SIGNATURE PAGE FOLLOWS]")
            self.assertNotIn("P5", failed_ids(run(labels)))
            more = make_docx(Path(d) / "more.docx", body, "[INTENTIONALLY OMITTED]", "[SIGNATURES FOLLOW]")
            self.assertNotIn("P5", failed_ids(run(more)))
            for part in ("header", "footer"):
                f = make_docx(Path(d) / f"{part}.docx", body, **{part: "Prepared for [OWNER NAME]"})
                self.assertIn("P5", failed_ids(run(f)), part)

    def test_token_wrapped_or_with_ampersand_in_body_blocks(self):
        body = "The Manager shall manage the property for the Owner under this Agreement. " * 20
        with tempfile.TemporaryDirectory() as d:
            for i, token in enumerate(("[OWNER\nNAME]", "[OWNER NAME & ADDRESS]")):
                f = Path(d) / f"body{i}.txt"
                f.write_text(body + f"The Owner is {token} here.", encoding="utf-8")
                self.assertIn("P5", failed_ids(run(f)), token)

    FILL = "The Manager shall manage the property for the Owner under this Agreement. " * 20

    def ids_for(self, text):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "agreement.txt"
            f.write_text(text + "\n" + self.FILL, encoding="utf-8")
            return failed_ids(run(f))

    def test_token_with_punctuation_blocks(self):
        for token in ("[CITY, STATE]", "[OWNER'S NAME]", "[OWNER\u2019S NAME]", "[OWNER ENTITY, LLC]", "[NO. OF UNITS]"):
            self.assertIn("P5", self.ids_for(f"The Owner is {token} here."), token)

    SUE = "Agent may institute and prosecute actions and settle, compromise, and release such actions. "

    def test_settlement_authority_needs_its_own_approval(self):
        for extra in ("", "Agent shall not replace a roof without Owner's prior written approval.",
                      "Agent shall not incur any expense or hire staff without Owner's prior written approval.",
                      "Agent shall not institute any suit without Owner's prior written approval.",
                      "Owner shall select counsel."):
            self.assertIn("P6", self.ids_for(self.SUE + extra), extra)

    def test_settlement_authority_with_approval_passes(self):
        for extra in ("Agent shall not commence, settle, compromise or release any action without Owner's prior written approval.",
                      "No settlement or release binds Owner without Owner's prior written approval."):
            self.assertNotIn("P6", self.ids_for(self.SUE + extra), extra)
        self.assertNotIn("P6", self.ids_for(
            "Agent may sue for in the name of the Owner and recover rents. Agent shall not institute any suit "
            "without Owner's prior written approval."))

    def test_an_approval_on_another_subject_does_not_clear(self):
        for extra in ("Agent shall not release any security deposit without Owner's prior written approval.",
                      "Agent may settle, compromise, and release such actions without Owner's prior written approval."):
            self.assertIn("P6", self.ids_for(self.SUE + extra), extra)
        self.assertNotIn("P6", self.ids_for(
            self.SUE + "Agent shall take none of the foregoing actions without Owner's prior written approval."))
        self.assertNotIn("P6", self.ids_for("Agent may institute and prosecute actions for rent. Agent shall not file any "
                                            "eviction without Owner's prior written approval."))
        binds = "This Agreement binds the successors and assigns of the Agent. "
        for extra in ("Personnel assigned to the Property shall not be changed without Owner's prior written consent.",
                      "Agent may assign this Agreement without Owner's prior written consent.",
                      "Agent shall not assign staff to the Property without Owner's prior written consent."):
            self.assertIn("P15", self.ids_for(binds + extra), extra)
        self.assertNotIn("P15", self.ids_for(
            binds + "Agent shall not transfer this Agreement without Owner's prior written consent."))

    def test_second_review_cases(self):
        binds = "This Agreement binds the successors and assigns of the Agent. "
        for extra in ("keys to tenants", "leases", "additional staff to the Property"):
            self.assertIn("P15", self.ids_for(f"{binds}Agent shall not assign {extra}."), extra)
        for extra in ("or transfer this Agreement", "its rights under this Agreement", "without consent"):
            self.assertNotIn("P15", self.ids_for(f"{binds}Agent shall not assign {extra}."), extra)
        self.assertNotIn("P6", self.ids_for(
            self.SUE + "Agent may not exercise this authority without Owner's prior written approval."))

    def test_assignment_needs_its_own_consent(self):
        binds = "This Agreement binds the successors and assigns of the Agent. "
        self.assertIn("P15", self.ids_for(binds + "Agent shall not paint without Owner's prior written consent."))
        self.assertIn("P15", self.ids_for(
            "This Agreement binds the successors and assigns of the Agent and no sign is hung without Owner's prior written consent."))
        self.assertNotIn("P15", self.ids_for(binds + "No assignment is valid without Owner's prior written consent."))
        self.assertNotIn("P15", self.ids_for(binds + "Agent may not assign this Agreement."))

    def test_missing_file_is_an_error_not_clean(self):
        self.assertEqual(run(HERE / "does_not_exist.txt").returncode, 2)


class FeeStackTests(unittest.TestCase):
    BASE = ("--mgmt-pct", "4", "--mgmt-floor", "500", "--properties", "3")

    def test_no_sensitivity_when_the_percentage_governs_either_way(self):
        # 4% of 480,000 = 19,200, above both floors (6,000 and 18,000).
        self.assertEqual(fee_stack("--collections", "480000", *self.BASE)["floor_sensitivity"], 0)

    def test_sensitivity_is_the_change_in_the_fee_charged(self):
        # 4% of 300,000 = 12,000; the per-property floor lifts the fee to 18,000.
        self.assertEqual(fee_stack("--collections", "300000", *self.BASE)["floor_sensitivity"], 6000)

    def test_sensitivity_does_not_depend_on_the_floor_flag(self):
        self.assertEqual(
            fee_stack("--collections", "300000", *self.BASE, "--floor-per-property")["floor_sensitivity"], 6000)

    def test_the_maximum_covers_uneven_collections(self):
        # One building collects everything: 19,200 + 6,000 + 6,000 against 19,200 pooled.
        r = fee_stack("--collections", "480000", *self.BASE)
        self.assertEqual((r["floor_sensitivity"], r["floor_sensitivity_max"]), (0, 12000))

    def test_an_undefined_base_counts_insurance_proceeds_toward_the_percentage(self):
        # 4% of 600,000 = 24,000, above both floors; the overlap is what the proceeds add to the fee.
        r = fee_stack("--collections", "300000", *self.BASE, "--floor-per-property",
                      "--insurance-billings", "300000", "--undefined-base")
        self.assertEqual(r["floor_sensitivity"], 0)
        self.assertEqual(r["overlap_total"], 6000)  # 24,000 less the 18,000 floor already charged

    def test_the_total_is_the_fee_owed(self):
        # 19,200 + 4,800 capex + 30,000 casualty + 12,000 management fee on the proceeds. The restoration
        # overlap (4,800) is already in the capex and casualty layers, so it is shown but not added again.
        r = fee_stack("--collections", "480000", *self.BASE, "--capex", "120000",
                      "--insurance-billings", "300000", "--undefined-base")
        self.assertEqual(r["total"], 66000)
        self.assertIn(4800, [o["amount"] for o in r["overlaps"]])

    def test_both_floors_governing_gives_the_full_floor_difference(self):
        self.assertEqual(fee_stack("--collections", "1000", *self.BASE)["floor_sensitivity"], 12000)


if __name__ == "__main__":
    unittest.main()
