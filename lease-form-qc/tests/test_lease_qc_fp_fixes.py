"""v2.11.3 false-positive fixes for A1, F21 and F25 (2026-12-10).

On the two most recent executed-quality v3.0 leases all three checks fired and
none was a defect:
  A1  counted every ZIP in the document (tenant home addresses, the property
      manager's office) instead of the premises address only;
  F21 was anchored to the v2.7 late-signing wording and failed a fixed or
      "later of [date] and the Effective Date" Commencement Date;
  F25 looked only for "Exhibit B", so Rules and Regulations attached as
      Exhibit A failed.

The two positive fixtures are sanitized copies of those leases (parties,
addresses, e-mails, parcel and economics replaced with generic stand-ins). Every
check keeps at least one negative case that must still FAIL.

Run: python -I -B -m pytest lease-form-qc/tests/test_lease_qc_fp_fixes.py
"""
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
FIX = HERE / "fixtures"
sys.path.insert(0, str(SCRIPTS))
import lease_qc as q  # noqa: E402
from ora_doc_qc import norm, run_checks  # noqa: E402

LATER_OF = FIX / "v30_executed_lease_laterof_SANITIZED.txt"
FIXED = FIX / "v30_executed_lease_fixeddate_SANITIZED.txt"
TARGET = {"A1", "F21", "F25"}


def _read(p):
    return p.read_text(encoding="utf-8")


def scan_text(body, declared="v3.0", name="lease.docx"):
    """{id: detail} of failures, planned exactly as the CLI plans a --form run."""
    meta = {"footer": "", "format": "docx", "words": len(body.split())}
    plan = q.plan_from_text(body, meta, declared)
    ctx = {"t": norm(body), "raw": body, "meta": meta, "name": name,
           "allow_tokens": False, "is_template": "_TEMPLATE" in name.upper()}
    return {f["id"]: f["detail"] for f in run_checks(ctx, plan["checks"])}


def sub(body, old, new):
    assert body.count(old) >= 1, f"anchor missing: {old!r}"
    return body.replace(old, new)


class TestExecutedLeasesPass(unittest.TestCase):
    def test_later_of_lease_has_no_a1_f21_f25(self):
        fails = scan_text(_read(LATER_OF))
        self.assertEqual(TARGET & set(fails), set(), fails)

    def test_fixed_date_lease_has_no_a1_f21_f25(self):
        fails = scan_text(_read(FIXED))
        self.assertEqual(TARGET & set(fails), set(), fails)

    def test_fixtures_still_carry_the_zips_that_used_to_trip_a1(self):
        # Guard against a fixture edit quietly removing the false-positive trigger.
        for p in (LATER_OF, FIXED):
            body = _read(p)
            self.assertIn("43215", body)                     # property manager
            self.assertTrue(any(z in body for z in ("43064", "43081", "43026")))


class TestA1PremisesScope(unittest.TestCase):
    def test_wrong_premises_zip_in_bli_fails(self):
        # Regression case: premises written as 43213; the building line says 43232.
        body = sub(_read(FIXED), "Demised Premises: 202 Sample Road, Columbus, Ohio 43232",
                   "Demised Premises: 202 Sample Road, Columbus, Ohio 43213")
        fails = scan_text(body)
        self.assertIn("A1", fails)
        self.assertIn("43213", fails["A1"])

    def test_wrong_zip_in_section_1_premises_fails(self):
        body = (
            "BASIC LEASE INFORMATION\n"
            "Demised Premises: 202 Sample Road, Columbus, Ohio 43232\n"
            "Commencement Date: January 1, 2027\n"
            "Monthly Rent: $1,000.00\n\n"
            "DEMISED PREMISES.  Landlord leases to Tenant the building situated at 202 Sample Road, "
            "Columbus, Ohio 43213, together with its parking areas.\n"
            "TERM.  The Lease Term begins on the Commencement Date.\n")
        self.assertIn("A1", scan_text(body, declared="v2.7"))

    def test_section_1_vs_operating_cost_building_zip_conflict_fails(self):
        # Shape of the Morrison Road long-form leases: Sec.1 says 43213, the
        # proportionate-share clause describes the building at 43232.
        body = (
            "DEMISED PREMISES.  Landlord leases to Tenant approximately 1,000 square feet of rentable area in "
            "the building situated at 300 Sample Road, Columbus, Ohio, 43213 (the \"Demised Premises\").\n"
            "TERM.  The term commences on January 1, 2027 (the \"Commencement Date\").\n"
            "OPERATING COSTS.  Tenant's Proportionate Share is the ratio the rentable square footage of the "
            "Premises bears to the total rentable square footage of the building with addresses of "
            "284 - 320 Sample Road Columbus, Ohio 43232.\n")
        self.assertIn("A1", scan_text(body, declared="v2.7"))

    def test_old_form_recital_vs_description_conflict_fails(self):
        # Shape of the pre-ORA Sepich template: description says 43213, recital 43219.
        body = ("Being approximately 1,000 square feet of space, consisting of offices and parking area at "
                "300 Sample Ave., Columbus, OH 43213\n"
                "WHEREAS, Tenant desires to lease the premises at 300 Sample Ave. Columbus, Ohio 43219\n")
        self.assertIn("A1", scan_text(body, declared="v2.7"))

    def test_party_address_after_a_building_locator_is_not_swept_in(self):
        body = (
            "DEMISED PREMISES.  The building situated at 300 Sample Road, Columbus, Ohio 43213, leased to Tenant "
            "whose office is at 3 Home Street, Westerville, Ohio 43081.\n"
            "TERM.  The term commences on January 1, 2027 (the \"Commencement Date\").\n")
        # Only the premises address in Sec.1 counts, not a party's office named there.
        self.assertNotIn("A1", scan_text(body, declared="v2.7"))
        body2 = ("Tenant may park at the building located at 300 Sample Road, Columbus, Ohio 43213; "
                 "notices to Landlord, 1 Landlord Way, Potomac, MD 20854.\n")
        self.assertNotIn("A1", scan_text(body2, declared="v2.7"))

    def test_single_sentence_building_and_premises_conflict_fails(self):
        body = ("The Building is at 10 Main Street, Columbus, Ohio 43004, and the Premises at "
                "20 Main Street, Columbus, Ohio 43017.\n")
        self.assertIn("A1", scan_text(body, declared="v2.7"))

    def test_all_caps_state_is_read(self):
        body = ("BASIC LEASE INFORMATION\n"
                "Demised Premises: 202 SAMPLE ROAD, COLUMBUS, OHIO 43213\n"
                "Building / Project: 200-226 Sample Road, Columbus, Ohio 43232\n\n")
        self.assertIn("A1", scan_text(body))

    def test_property_and_address_of_premises_bli_keys_are_read(self):
        for key in ("Property", "Address of Premises"):
            body = ("BASIC LEASE INFORMATION\n"
                    f"{key}: 202 Sample Road, Columbus, Ohio 43213\n"
                    "Building / Project: 200-226 Sample Road, Columbus, Ohio 43232\n\n")
            self.assertIn("A1", scan_text(body), key)

    def test_alternative_notice_address_and_broker_office_are_ignored(self):
        base = _read(FIXED)
        for extra in ("Notices to Tenant may also be delivered at the Premises or at 3 Home Street, "
                      "Westerville, Ohio 43081.",
                      "Landlord shall pay the Broker, whose office space is located at 2 Manager Street, "
                      "Columbus, OH 43215, its commission."):
            self.assertNotIn("A1", scan_text(base + "\n" + extra + "\n"), extra)

    def test_notice_signature_and_broker_zips_are_ignored(self):
        body = (
            "BASIC LEASE INFORMATION\n"
            "Demised Premises: 202 Sample Road, Columbus, Ohio 43232\n"
            "Building / Project: 200-226 Sample Road, Columbus, Ohio 43232\n"
            "Commencement Date: January 1, 2027\n\n"
            "DEMISED PREMISES.  Landlord leases to Tenant the Demised Premises.\n"
            "BROKER.  Sample Brokerage, 2 Manager Street, Columbus, OH 43215.\n"
            "COPY TO:  Individual One\n3 Home Street\nWesterville, Ohio 43081\n"
            "[Signature Page to Lease -- 202 Sample Road, Hilliard, Ohio 43026]\n")
        self.assertNotIn("A1", scan_text(body))

    def test_conflicting_building_and_premises_zips_fail_on_the_v2_line(self):
        body = (
            "BASIC LEASE INFORMATION\n"
            "Demised Premises: 20 Main Street, Columbus, Ohio 43017\n"
            "Building / Project: 10 Main Street, Columbus, Ohio 43004\n"
            "Commencement Date: January 1, 2027\n\n"
            "DEMISED PREMISES.  Landlord leases to Tenant the Demised Premises.\n")
        self.assertIn("A1", scan_text(body, declared="v2.7"))


class TestF21Commencement(unittest.TestCase):
    def _f21(self, lines, declared="v3.0"):
        return "F21" in scan_text("\n".join(lines) + "\n", declared)

    def test_fixed_date_passes(self):
        self.assertFalse(self._f21(["BASIC LEASE INFORMATION",
                                    "Commencement Date: January 1, 2027", ""]))

    def test_fixed_date_in_body_passes(self):
        self.assertFalse(self._f21(["The term of this Lease shall be five (5) years, commencing on "
                                    "January 1, 2025 (the “Commencement Date”)."]))

    def test_later_of_effective_date_passes(self):
        self.assertFalse(self._f21(["BASIC LEASE INFORMATION",
                                    "Commencement Date: the later of March 11, 2027 and the Effective Date",
                                    ""]))

    def test_later_of_full_execution_passes(self):
        self.assertFalse(self._f21(["The Commencement Date is the later of March 1, 2027 and the date "
                                    "of full execution of this Lease."]))

    def test_commencement_equal_to_effective_date_passes(self):
        self.assertFalse(self._f21(["BASIC LEASE INFORMATION",
                                    "Commencement Date: the Effective Date (see the Term section)", ""]))

    def test_late_signing_clause_still_passes(self):
        self.assertFalse(self._f21([
            "The Commencement Date shall be the 1st day of the month after signing.  If this Lease has not "
            "been fully executed and delivered by Landlord and Tenant on or before the fifteenth (15th) day "
            "of the calendar month preceding the month in which the Commencement Date occurs, then the "
            "Commencement Date shall instead be the first day of the first full calendar month."]))

    def test_blank_commencement_date_fails(self):
        self.assertTrue(self._f21(["BASIC LEASE INFORMATION",
                                   "Commencement Date: ____________________", ""]))

    def test_placeholder_commencement_date_fails(self):
        self.assertTrue(self._f21(["BASIC LEASE INFORMATION",
                                   "Commencement Date: [COMMENCEMENT DATE]", ""]))

    def test_placeholder_fails_even_with_the_late_signing_clause(self):
        self.assertTrue(self._f21([
            "BASIC LEASE INFORMATION", "Commencement Date: [COMMENCEMENT DATE]", "",
            "If this Lease has not been fully executed and delivered by Landlord and Tenant on or before "
            "the fifteenth (15th) day of the month, the Commencement Date moves."]))

    def test_blank_bli_fails_even_when_the_body_has_a_date(self):
        body = sub(_read(LATER_OF), "Commencement Date: the later of March 11, 2027 and the Effective Date",
                   "Commencement Date: ______________")
        self.assertIn("F21", scan_text(body))

    def test_date_mentioned_inside_a_non_date_value_fails(self):
        self.assertTrue(self._f21(["The Commencement Date shall be the date Landlord delivers possession, "
                                   "estimated to be June 1, 2026."]))
        self.assertTrue(self._f21(["BASIC LEASE INFORMATION",
                                   "Commencement Date: substantial completion of Landlord's Work (target January 1, 2027)",
                                   ""]))
        self.assertTrue(self._f21(["If the Commencement Date is later than June 1, 2026, rent is prorated."]))

    def test_bli_cross_reference_reads_the_body(self):
        self.assertFalse(self._f21(["BASIC LEASE INFORMATION", "Commencement Date: see the Term section", "",
                                    "TERM.  The Lease Term begins on January 1, 2027 (the Commencement Date)."]))

    def test_body_effective_date_passes(self):
        self.assertFalse(self._f21(["The Commencement Date shall be the Effective Date."]))

    def test_other_date_formats_pass(self):
        for d in ("Jan. 1, 2027", "1 January 2027", "2027-01-01", "the first day of January 2027"):
            self.assertFalse(self._f21([f"The Commencement Date shall be {d}."]), d)

    def test_no_determinable_date_fails(self):
        self.assertTrue(self._f21(["The Commencement Date shall be the date Landlord delivers the Premises."]))


class TestF25RulesExhibit(unittest.TestCase):
    def test_rules_attached_as_exhibit_a_and_referenced_as_a_passes(self):
        self.assertNotIn("F25", scan_text(_read(FIXED)))

    def test_reference_letter_differs_from_attached_letter_fails(self):
        body = sub(_read(FIXED), "Rules and Regulations attached as Exhibit A",
                   "Rules and Regulations attached as Exhibit C")
        fails = scan_text(body)
        self.assertIn("F25", fails)
        self.assertIn("Exhibit C", fails["F25"])

    def test_bli_exhibit_line_letter_mismatch_fails(self):
        body = sub(_read(LATER_OF), "Exhibit: A — Rules and Regulations",
                   "Exhibit: B — Rules and Regulations")
        self.assertIn("F25", scan_text(body))

    def test_long_form_shape_referenced_c_attached_b_fails(self):
        rules = " ".join(["Tenant shall keep the Premises clean and orderly."] * 30)
        body = ("(a)  In addition to the terms and conditions set forth herein, Landlord and Tenant shall be "
                "bound by those certain Rules and Regulations, set forth on Exhibit \"C\", attached hereto.\n"
                "Exhibit \"A\":  Floor Plan\nExhibit “B”:  Rules and Regulations\n"
                "EXHIBIT \"B\"\n\n\tRULES AND REGULATIONS\n" + rules + "\n")
        fails = scan_text(body)
        self.assertIn("F25", fails)
        self.assertIn("Exhibit C", fails["F25"])

    def test_mismatch_wording_variants_fail(self):
        base = _read(FIXED)
        for ref in ("rules and regulations attached as Exhibit C",
                    "Rules & Regulations attached as Exhibit C",
                    "Rules and Regulations in Exhibit C",
                    "Rules and Regulations, which are Exhibit C"):
            body = sub(base, "Rules and Regulations attached as Exhibit A", ref)
            self.assertIn("F25", scan_text(body), ref)
        body = sub(base, "Exhibit: A — Rules and Regulations",
                   "Exhibits: B — Floor Plan; C — Rules and Regulations")
        self.assertIn("F25", scan_text(body))

    def test_another_exhibit_in_the_same_sentence_is_not_a_mismatch(self):
        base = _read(FIXED)
        for extra in ("Tenant shall observe the Rules and Regulations and the parking plan described in Exhibit C.",
                      "Exhibit C: Rules and Regulations for Signage"):
            self.assertNotIn("F25", scan_text(base + "\n" + extra + "\n"), extra)

    def test_no_rules_exhibit_attached_fails(self):
        body = _read(FIXED)
        body = body[:body.index("EXHIBIT A\nRULES AND REGULATIONS")]
        self.assertIn("F25", scan_text(body))

    def test_stub_rules_exhibit_fails(self):
        body = ("Tenant shall comply with the Rules and Regulations attached as Exhibit A.\n"
                "EXHIBIT A\nRULES AND REGULATIONS\nKeep it tidy.\n")
        self.assertIn("F25", scan_text(body))


class TestRoundTwoReviewFindings(unittest.TestCase):
    """Inputs from the second independent review (2026-12-10)."""

    def test_a1_premises_sentence_mentioning_notice_still_counts(self):
        base = _read(FIXED)   # BLI premises 43232
        for extra in ("The Premises are located at 202 Sample Road, Columbus, Ohio 43213 (the address for all "
                      "notices to Tenant).",
                      "The Building is situated at 202 Sample Road, Columbus, Ohio 43213; any notice of defect "
                      "shall be given to Landlord.",
                      "The zoning commission has approved the building located at 202 Sample Road, Columbus, "
                      "Ohio 43213."):
            self.assertIn("A1", scan_text(base + "\n" + extra + "\n"), extra)

    def test_a1_more_premises_shapes(self):
        base = _read(FIXED)
        for extra in ("PREMISES: 202 Sample Road, Columbus, Ohio 43213",
                      "The Premises, 202 Sample Road, Columbus, Ohio 43213, consist of one bay.",
                      "The office building located at 202 Sample Road, Columbus, Ohio 43213 is the Building.",
                      "The Premises are located at 202 Sample Road, Columbus, Oh. 43213."):
            self.assertIn("A1", scan_text(base + "\n" + extra + "\n"), extra)

    def test_a1_bli_premises_line_without_a_state(self):
        body = ("BASIC LEASE INFORMATION\n"
                "Demised Premises: 202 Sample Road, Columbus 43213 — 1,000 rentable square feet\n"
                "Building / Project: 200-226 Sample Road, Columbus, Ohio 43232\n\n")
        self.assertIn("A1", scan_text(body))

    def test_f21_later_of_without_a_date_fails(self):
        for v in ("the later of substantial completion of Landlord's Work and the Effective Date",
                  "the Effective Date or such later date as Landlord delivers the Premises",
                  "January 1, 2027, or such later date as Landlord delivers possession"):
            body = f"The Commencement Date shall be {v}.\n"
            self.assertIn("F21", scan_text(body), v)

    def test_f25_generic_rules_and_regulations_is_not_a_reference(self):
        base = _read(FIXED)   # Rules attached as Exhibit A
        for extra in ("Tenant shall comply with all laws, rules and regulations described in Exhibit C "
                      "(Environmental Disclosures).",
                      "Compliance with applicable rules and regulations is required, as is the Floor Plan at Exhibit C."):
            self.assertNotIn("F25", scan_text(base + "\n" + extra + "\n"), extra)

    def test_f25_the_rules_parenthetical_mismatch_fails(self):
        base = _read(FIXED)
        self.assertIn("F25", scan_text(base + "\nThe exhibits include Exhibit C (the Rules and Regulations).\n"))

    def test_long_whitespace_runs_do_not_hang(self):
        import time
        body = _read(FIXED) + "\nExhibit A" + (" " * 2000) + "x\nExhibit B" + ("\t" * 4000) + "x\n"
        t0 = time.perf_counter()
        scan_text(body)
        self.assertLess(time.perf_counter() - t0, 5.0)


class TestRoundThreeReviewFindings(unittest.TestCase):
    """Inputs from the third independent review (2026-12-11)."""

    def _bli(self, premises, building="200-226 Sample Road, Columbus, Ohio 43232"):
        return ("BASIC LEASE INFORMATION\n"
                f"Demised Premises: {premises}\n"
                f"Building / Project: {building}\n\n")

    def test_a1_street_number_is_not_a_zip(self):
        for prem in ("29000 Information Lane, Easton (Suite B)",
                     "Suite 10200 at 202 Sample Road, Columbus 43232",
                     "Suite B, Building II, 10202 Sample Road, Columbus, Ohio 43232"):
            self.assertNotIn("A1", scan_text(self._bli(prem)), prem)

    def test_a1_bare_zip_after_city_still_counts(self):
        self.assertIn("A1", scan_text(self._bli("202 Sample Road, Columbus 43213")))

    def test_a1_other_party_addresses_ignored(self):
        base = _read(FIXED)
        for extra in ("Notices to Tenant shall be delivered to Tenant at the Premises, with a copy to Tenant's "
                      "counsel at 1 Law Street, Columbus, Ohio 43215.",
                      "Notices shall be sent to the Premises and to its guarantor at 3 Home Street, "
                      "Westerville, Ohio 43081.",
                      "Rent for the Premises is payable at 2 Manager Street, Columbus, OH 43215.",
                      "Tenant may park only in the Project. The property manager is located at 2 Manager "
                      "Street, Columbus, OH 43215."):
            self.assertNotIn("A1", scan_text(base + "\n" + extra + "\n"), extra)

    def test_f21_conditional_dates_fail(self):
        for v in ("February 1, 2028, or the date Landlord delivers possession, whichever is later",
                  "February 1, 2028, unless Landlord has not delivered possession",
                  "the later of February 1, 2028 and substantial completion, but not before the Effective Date"):
            self.assertIn("F21", scan_text(f"The Commencement Date shall be {v}.\n"), v)

    def test_f21_reversed_later_of_passes(self):
        body = "The Commencement Date shall be the later of the Effective Date and February 1, 2028.\n"
        self.assertNotIn("F21", scan_text(body))

    def test_f25_generic_rules_variants_pass(self):
        base = _read(FIXED)
        for extra in ("Tenant shall comply with all Laws, rules and regulations described in Exhibit C.",
                      "Tenant shall comply with codes, ordinances, rules and regulations described in Exhibit C.",
                      "Tenant shall comply with statutes, rules and regulations set forth in Exhibit C.",
                      "Tenant shall comply with federal rules and regulations in Exhibit C."):
            self.assertNotIn("F25", scan_text(base + "\n" + extra + "\n"), extra)

    def test_f25_boilerplate_and_caps_mismatch_fail(self):
        base = _read(FIXED)
        for extra in ("Tenant shall observe the Building Rules and Regulations attached hereto and made a part "
                      "hereof as Exhibit C.",
                      "TENANT SHALL OBSERVE THE RULES AND REGULATIONS ATTACHED AS EXHIBIT C."):
            self.assertIn("F25", scan_text(base + "\n" + extra + "\n"), extra)


class TestRoundFourReviewFindings(unittest.TestCase):
    """Regressions the fourth independent review found in the round-three changes (2026-12-11)."""

    def test_f21_term_sentence_unless_terminated_passes(self):
        bli = "BASIC LEASE INFORMATION\nCommencement Date: see the Term section\n\n"
        body = ("TERM.  The Commencement Date is February 1, 2028, and the Lease Term ends on January 31, 2029, "
                "unless terminated earlier under this Lease.\n")
        self.assertNotIn("F21", scan_text(bli + body))
        self.assertNotIn("F21", scan_text("The Commencement Date shall be February 1, 2028, unless sooner "
                                          "terminated.\n"))
        self.assertNotIn("F21", scan_text("BASIC LEASE INFORMATION\nCommencement Date: February 1, 2028 (Tenant "
                                          "may take possession earlier, unless an Event of Default exists)\n\n"))

    def test_a1_five_digit_suite_is_not_a_zip(self):
        for prem in ("202 Sample Road, Suite 10200, Columbus 43232", "202 Sample Road, Unit 10200, Columbus 43232",
                     "202 SAMPLE ROAD, SUITE 10200, COLUMBUS 43232"):
            body = ("BASIC LEASE INFORMATION\n"
                    f"Demised Premises: {prem}\n"
                    "Building / Project: 200-226 Sample Road, Columbus, Ohio 43232\n\n")
            self.assertNotIn("A1", scan_text(body), prem)

    def test_a1_premises_sentences_naming_other_parties_still_count(self):
        base = _read(FIXED)
        for extra in ("The Premises managed by Landlord's agent are located at 202 Sample Road, Columbus, Ohio 43213.",
                      "The Building, for which Landlord's property manager is responsible, is located at "
                      "202 Sample Road, Columbus, Ohio 43213.",
                      "The Premises, shown on a copy of the site plan, are located at 202 Sample Road, Columbus, "
                      "Ohio 43213.",
                      "The Premises for which Rent is paid are located at 202 Sample Road, Columbus, Ohio 43213.",
                      "The Building (Bldg. C) is located at 202 Sample Road, Columbus, Ohio 43213."):
            self.assertIn("A1", scan_text(base + "\n" + extra + "\n"), extra)

    def test_f25_such_any_other_rules_mismatch_fails(self):
        base = _read(FIXED)
        for extra in ("Tenant shall comply with such Rules and Regulations as are attached as Exhibit C.",
                      "Tenant shall comply with any Rules and Regulations set forth in Exhibit C.",
                      "Tenant shall comply with the other Rules and Regulations in Exhibit C."):
            self.assertIn("F25", scan_text(base + "\n" + extra + "\n"), extra)


class TestRoundFiveReviewFindings(unittest.TestCase):
    """Inputs from the fifth independent review (2026-12-11)."""

    def test_f21_conditions_in_parentheses_or_after_semicolon_fail(self):
        for v in ("February 1, 2028 (or such later date as Landlord delivers possession)",
                  "February 1, 2028 (unless Landlord has not delivered possession)",
                  "February 1, 2028; or such later date as Landlord delivers possession",
                  "February 1, 2028, and, unless Landlord has delivered possession by then, the delivery date"):
            body = f"BASIC LEASE INFORMATION\nCommencement Date: {v}\n\n"
            self.assertIn("F21", scan_text(body), v)

    def test_a1_other_party_variants_ignored(self):
        base = _read(FIXED)
        addr = "202 Other Road, Columbus, Ohio 43213"
        for extra in (f"Rent for the Premises shall be paid at {addr}.",
                      f"Rent for the Premises is payable to Landlord at {addr}.",
                      f"Notices for the Premises go to Tenant, with a copy to Landlord's attorney, Sample LLP, at {addr}.",
                      f"Notices for the Premises are sent to Tenant's counsel, Sample LLP, located at {addr}.",
                      f"Notices for the Premises go to Landlord with a copy at {addr}.",
                      f"The Premises' broker is located at {addr}.",
                      f"The Building is owned by Sample Landlord, Inc. Landlord's office is located at {addr}.",
                      f"The Project is managed by Sample Management Co. Its office is located at {addr}."):
            self.assertNotIn("A1", scan_text(base + "\n" + extra + "\n"), extra)

    def test_f25_association_rules_under_another_exhibit_pass(self):
        base = _read(FIXED)
        for extra in ("Tenant shall comply with all rules and regulations of the Park Association, a copy of which "
                      "is attached as Exhibit D.",
                      "Tenant shall comply with any rules and regulations of the Owners Association attached as "
                      "Exhibit D.",
                      "Tenant shall comply with such other rules and regulations as are set forth in Exhibit E."):
            self.assertNotIn("F25", scan_text(base + "\n" + extra + "\n"), extra)


class TestRoundSixReviewFindings(unittest.TestCase):
    """Inputs from the sixth independent review (2026-12-11)."""

    def test_a1_premises_lead_in_naming_a_party_still_counts(self):
        base = _read(FIXED)
        addr = "100 Main Street, Columbus, Ohio 43213"
        for extra in (f"The Premises, guaranteed by Guarantor, are located at {addr}.",
                      f"The Premises, leased through Sample Realty as broker, are located at {addr}.",
                      f"The Premises, for which Broker earned a commission, are located at {addr}.",
                      f"The Premises, with a copy of the site plan attached as Exhibit B, are located at {addr}.",
                      f"The Premises, as reviewed by Tenant's counsel, are located at {addr}.",
                      f"The Premises (a copy to scale of which is Exhibit B) are located at {addr}."):
            self.assertIn("A1", scan_text(base + "\n" + extra + "\n"), extra)

    def test_f21_early_access_wording_passes(self):
        for v in ("the later of the Effective Date and February 1, 2028 (Tenant may take possession earlier, as "
                  "provided in the Term section)",
                  "February 1, 2028 (Tenant may occupy earlier, but not before delivering insurance certificates)",
                  "February 1, 2028 (early access permitted, but not before Tenant delivers the Security Deposit)"):
            body = f"BASIC LEASE INFORMATION\nCommencement Date: {v}\n\n"
            self.assertNotIn("F21", scan_text(body), v)

    def test_f25_capitalised_compliance_boilerplate_passes(self):
        base = _read(FIXED)
        for extra in ("Tenant shall comply with all applicable Laws, Rules and Regulations of the Association set "
                      "forth in Exhibit D.",
                      "Tenant shall comply with all Codes, Ordinances, Rules and Regulations referenced in Exhibit D.",
                      "TENANT SHALL COMPLY WITH ALL APPLICABLE LAWS, RULES AND REGULATIONS SET FORTH IN EXHIBIT D."):
            self.assertNotIn("F25", scan_text(base + "\n" + extra + "\n"), extra)


class TestRoundSevenReviewFindings(unittest.TestCase):
    """Inputs from the seventh independent review (2026-12-11)."""

    def test_f21_passive_and_tender_conditions_fail(self):
        for v in ("February 1, 2028, unless the Premises are not delivered by then",
                  "February 1, 2028, unless the Premises have not been delivered to Tenant by that date",
                  "February 1, 2028, but not before the date the Premises are delivered",
                  "February 1, 2028, unless delivery is delayed",
                  "February 1, 2028, but not before Landlord tenders possession of the Premises",
                  "February 1, 2028, unless Landlord has not tendered possession by then"):
            body = f"BASIC LEASE INFORMATION\nCommencement Date: {v}\n\n"
            self.assertIn("F21", scan_text(body), v)

    def test_a1_inline_copy_to_wording_ignored(self):
        base = _read(FIXED)
        addr = "50 Law Street, Columbus, Ohio 43215"
        for extra in (f"Notices shall be sent to the Premises, with a copy to the attention of its Legal Department at {addr}.",
                      f"Notices shall be sent to the Premises, with a copy to: Sample Law LLP at {addr}.",
                      f"NOTICES SHALL BE SENT TO THE PREMISES, WITH A COPY TO SAMPLE LAW LLP AT {addr.upper()}."):
            self.assertNotIn("A1", scan_text(base + "\n" + extra + "\n"), extra)


class TestMergeOntoV212(unittest.TestCase):
    """Wordings v2.12 already passed or ignored, pinned when v2.12.1 merged onto it (2026-12-11)."""

    def test_f21_execution_first_later_of_passes(self):
        for v in ("the later of the date this Lease is fully executed and January 1, 2027",
                  "the later of (a) the date this Lease is fully executed and (b) January 1, 2027",
                  "the later of January 1, 2027 and the date this Lease is fully executed and delivered",
                  "the later of January 1, 2027 and the date of mutual execution and delivery of this Lease"):
            self.assertNotIn("F21", scan_text(f"The Commencement Date shall be {v}.\n"), v)
            body = f"BASIC LEASE INFORMATION\nCommencement Date: {v}\n\n"
            self.assertNotIn("F21", scan_text(body), v)

    def test_a1_label_lines_in_party_blocks_ignored(self):
        base = _read(FIXED)
        for extra in ("NOTICES. Notices to Lender shall be sent to:\nSample Bank\nBuilding: 9 Bank Plaza, "
                      "Columbus, Ohio 43017",
                      "Certificate holder:\nSample Property Manager\nProperty Address: 2 Manager Street, Columbus, "
                      "OH 43215"):
            self.assertNotIn("A1", scan_text(base + "\n" + extra + "\n"), extra)

    def test_a1_label_lines_outside_party_blocks_still_count(self):
        body = ("Premises: 2802 Banwick Road, Columbus, Ohio 43213.\n"
                "Building: 2800-2826 Banwick Road, Columbus, Ohio 43232.\n")
        self.assertIn("A1", scan_text(body))


if __name__ == "__main__":
    unittest.main(verbosity=2)
