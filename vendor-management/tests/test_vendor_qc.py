"""Regression tests for vendor_qc.py V02, V03 and V06, and for the clean fixture.

Each defect is written several ways: the checks once matched only the seed form's wording, so the
same defect in other words passed. Synthetic text only. Run: python vendor-management/tests/test_vendor_qc.py
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "vendor_qc.py"
FILLER = "The parties shall perform the described paving work in a professional manner. " * 20


def failed(text):
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "contract.txt"
        f.write_text(text + "\n" + FILLER, encoding="utf-8")
        p = subprocess.run([sys.executable, str(SCRIPT), str(f), "--json"],
                           capture_output=True, text=True, encoding="utf-8")
    return {r["id"] for r in json.loads(p.stdout)[0]["failures"]}


class VendorQcTests(unittest.TestCase):
    def assert_each(self, cid, fires, texts):
        for t in texts:
            with self.subTest(t):
                (self.assertIn if fires else self.assertNotIn)(cid, failed(t))

    def test_remediated_fixture_is_clean(self):
        p = subprocess.run([sys.executable, str(SCRIPT), str(HERE / "remediated_fixture.txt"), "--json"],
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(json.loads(p.stdout)[0]["failures"], [])
        self.assertEqual(p.returncode, 0)

    def test_one_way_indemnity_fires_in_any_wording(self):
        self.assert_each("V06", True, [
            "Owner agrees to indemnify Contractor from all claims.",
            "Owner shall indemnify Contractor from all claims.",
            "Owner will indemnify Contractor from all claims.",
            "Customer hereby agrees to defend, indemnify and hold harmless Contractor.",
            "Purchaser shall, at its sole cost, defend and indemnify Contractor.",
            "Client must indemnify Contractor.",
            "Owner indemnifies Contractor against all losses.",
            "Owner shall indemnify Contractor. Contractor shall not be required to indemnify Owner, "
            "except to the extent caused by Contractor's own negligence.",
            "Owner shall indemnify Contractor. Contractor shall indemnify Owner except to the extent "
            "caused by Owner's own negligence.",
        ])

    def test_mutual_or_contractor_only_indemnity_passes(self):
        self.assert_each("V06", False, [
            "Contractor shall indemnify Owner from all claims.",
            "Owner shall be indemnified by Contractor from all claims.",
            "Owner shall notify Contractor of the claim and Contractor shall indemnify Owner.",
            "Owner shall indemnify Contractor except to the extent caused by Contractor's own negligence, "
            "and Contractor shall indemnify Owner for its negligence.",
        ])

    def test_beneficiary_bar_fires_without_an_owner_carve_out(self):
        bar = "No provision of this Agreement shall confer upon any other person or entity any remedy."
        self.assert_each("V02", True, [
            bar,
            bar + " There are no third-party beneficiaries of this Agreement.",
            "There are no third-party beneficiaries of this Agreement.",
            "There are no intended third party beneficiaries.",
            "This Agreement does not create rights in any third-party beneficiary.",
            bar + " Owner is not a third-party beneficiary.",
            bar + " Neither Owner nor any tenant shall be a third-party beneficiary.",
        ])

    def test_beneficiary_bar_with_an_owner_carve_out_passes(self):
        bar = "No provision of this Agreement shall confer upon any other person or entity any remedy"
        self.assert_each("V02", False, [
            bar + ", except that Owner is an express third-party beneficiary.",
            bar + ". Owner is an express third-party beneficiary of the warranty.",
            "There are no third-party beneficiaries other than Owner.",
            "The work is described in Exhibit A.",
        ])

    def test_any_defect_notice_period_under_30_days_fires(self):
        self.assert_each("V03", True, [
            "Owner shall give notice of any defect within five days after discovery.",
            "Owner shall give notice of any defect within 21 days after discovery.",
            "Owner shall give notice of any defect within fourteen (14) days of discovery.",
            "Owner must report defects within ten (10) business days from the date of discovery.",
            "Warranty claims are barred unless made within two weeks after Owner discovers the defect.",
            "Written notice of a defect must be delivered to Contractor within twenty-one (21) days.",
            "Owner shall notify Contractor of defective work no later than 29 calendar days after becoming aware of it.",
            "Defects must be reported within 72 hours of discovery.",
        ])

    def test_30_days_or_a_contractor_deadline_passes(self):
        self.assert_each("V03", False, [
            "Owner shall give notice of any defect within thirty (30) days after discovery.",
            "Owner shall give notice of any defect within 45 days after discovery.",
            "Owner shall give notice of any defect within one (1) month after discovery.",
            "Owner shall give notice of any defect promptly upon discovery.",
            "Upon written notice of a defect, Contractor shall begin repairs within ten (10) days.",
            "Contractor shall repair any defect within ten (10) days after written notice from Owner.",
        ])

    def test_indemnity_is_read_by_who_promises_what(self):
        own = "except to the extent caused by Contractor's own negligence"
        self.assert_each("V06", True, [
            "Owner agrees, to the fullest extent permitted by law, to indemnify Contractor.",
            f"Contractor shall perform the work and Owner shall indemnify Contractor from all claims, {own}.",
            "Purchaser agrees to indemnify and hold contractor harmless. Contractor shall in no event indemnify Owner "
            "except to the extent caused by contractor negligence.",
            "Contractor shall be indemnified and held harmless by Owner.",
            "Owner and its tenants, jointly and severally, shall indemnify Contractor.",
            "Owner shall, at its sole cost and expense and with counsel reasonably acceptable to the other party in each "
            "instance, defend and indemnify Contractor.",
            f"Owner shall indemnify Contractor, {own}. Contractor shall indemnify its own lender.",
        ])
        self.assert_each("V06", False, [
            "Owner shall indemnify Contractor except to the extent caused by the negligence of Contractor, and "
            "Contractor shall indemnify Owner for its negligence.",
            "Owner shall require each tenant to keep clear, and Contractor shall notify Owner and shall indemnify Owner.",
        ])

    def test_only_an_exception_to_the_bar_itself_is_a_carve_out(self):
        bar = "No provision of this Agreement shall confer upon any other person or entity any remedy"
        self.assert_each("V02", True, [
            bar + ". Contractor shall furnish all materials, except for Owner supplied water.",
            "There are no third-party beneficiaries of this Agreement. Contractor shall furnish all materials, except "
            "that Owner shall supply water.",
            "This Agreement shall not confer any rights on any other party, except for the owner's manager.",
            "No third party shall have any rights hereunder.",
            "Nothing herein shall create any rights in any third party.",
        ])
        self.assert_each("V02", False, [
            "There are no third-party beneficiaries except Owner.",
            "There are no third-party beneficiaries other than in favor of Owner.",
            bar + ". Owner is not a party but is an intended third-party beneficiary.",
            bar + ". The intended third-party beneficiary of this Agreement is Owner.",
            bar + ". Sample Property LLC is an express third-party beneficiary of this Agreement.",
            "Contractor shall not sublet or grant any right to third parties to use the site.",
        ])

    def test_defect_notice_wording_in_any_order(self):
        self.assert_each("V03", True, [
            "Owner shall notify Contractor within ten (10) days of any defect.",
            "Owner shall notify Contractor in writing within five (5) days of any defect in the work.",
            "Within ten days Owner must notify Contractor of any defect or the warranty is void.",
            "Owner shall have ten (10) days to notify Contractor of any defect.",
            "Absent notice of any defect, Contractor shall have no liability after ten (10) days.",
        ])
        self.assert_each("V03", False, [
            "If Owner gives notice of a defect, the repair shall be completed within 10 days.",
            "Warranty claims shall be answered by Contractor within 10 days.",
            "Contractor shall notify Owner of any defect in the substrate within 5 days of discovery.",
            "Contractor shall repair any defect within 10 days of discovery.",
            "Within 10 days after notice of a defect, Contractor shall begin repairs.",
        ])

    def test_second_review_cases(self):
        n = "notice of any defect"
        self.assert_each("V03", True, [
            f"Contractor shall provide the warranty only if it receives {n} within ten (10) days.",
            f"Contractor shall give a one-year warranty provided that {n} is received within ten (10) days.",
            f"Contractor will provide warranty service if {n} is given within ten (10) days.",
            "Notice of any defect must be completed in writing and received within ten (10) days.",
            "Written notice of any defect shall be returned to Contractor within ten (10) days.",
            f"Owner shall deliver {n} to be corrected within 7 days.",
        ])
        self.assert_each("V03", False, [
            "Upon Owner's claim of defective work, Contractor has 10 days to cure.",
            "Owner may terminate on 10 days written notice if Contractor performs defective work.",
            "Contractor shall furnish notice of completion and all warranties within 10 days of final payment.",
            "Any deficiency noted by the inspector shall be reported to Owner within 2 days by Contractor.",
            "Contractor shall within 5 days acknowledge notice of any defect.",
        ])
        bar = "No provision of this Agreement shall confer upon any other person or entity any right"
        self.assert_each("V02", True, [bar + tail for tail in (
            ", except as Owner may direct.", ", except to the extent Owner agrees in writing.", ", excluding claims against Owner.",
            ", except for payments due from Owner.", ", save for obligations of the Owner to pay.")]
            + ["This Agreement shall not confer any rights on any third party except subcontractors approved by Owner."])
        self.assert_each("V02", False, [
            bar + ", except that Owner may enforce the warranty.",
            "Owner may assign this Agreement and its rights to any third party.",
            "Warranty rights are transferable to any third party purchaser of the Property.",
            "There are no third-party beneficiaries of this Agreement except Sample Property LLC.",
            "There are no third-party beneficiaries other than Owner. No third party shall have any rights under this warranty.",
        ])
        self.assert_each("V06", True, [
            "Owner agrees to indemnify Contractor except to the extent caused by contractor negligence. Owner shall be "
            "indemnified by its insurer.",
        ])
        self.assert_each("V06", False, [
            "Owner shall have no obligation to indemnify Contractor.",
            "Owner shall be entitled to have Contractor indemnify Owner.",
        ])


if __name__ == "__main__":
    unittest.main()
