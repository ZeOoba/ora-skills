#!/usr/bin/env python3
"""Rent-schedule cases from the 2026-12-22 re-review: wrong rent that still exited 0, and correct
paper that was blocked. Every figure, name and address is invented. Each case is a real DOCX run
through the command line. Run: python lease-addendum/tests/test_rent_schedule.py"""

import sys
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_addendum_qc as base  # noqa: E402

# Column headings, and rows: A = year 1, B = year 2 at 3%, X = a wrong year 2, F = a flat year 2.
H, LY = ("Lease Period", "Monthly Rent", "Annual Rent"), ("Lease Year", "Monthly", "Annual")
A = ("1/2026-12/2026", "$1,000.00", "$12,000.00")
B = ("1/2027-12/2027", "$1,030.00", "$12,360.00")
X = ("1/2027-12/2027", "$1,500.00", "$18,000.00")
F = ("1/2027-12/2027", "$1,000.00", "$12,000.00")
L1, L2, LX = ("Lease Year 1", *A[1:]), ("Lease Year 2", *B[1:]), ("Lease Year 2", *X[1:])
S = "Base Rent shall be payable in accordance with the following schedule"
R3 = S + ", escalating at 3.00% annually:"
NO_RATE, WRONG, UNSURE, CLAUSE = "no escalation rate", "does not compound", "could NOT be verified", "rent clause"

FREE = "no clause abates"
Z12 = [("1/2025-12/2025", "$0.00", "$0.00")]            # a year, and a quarter, before row A with no rent
Z3 = [("10/2025-12/2025", "$0.00", "$0.00")]


def house(annual="$12,000.00", monthly="$1,000.00", start="January 1, 2026", up="January 1, 2027",
          rate="three percent (3%)", tail=", as set forth in the rent schedule below"):
    """The Base Rent clause build_addendum_docx.py writes."""
    return (f"Commencing {start}, Tenant shall pay base rent in the amount of {annual} per year, payable in equal "
            f"monthly installments of {monthly}. Beginning on {up}, and on each anniversary thereafter, the Annual Base "
            f"Rent shall automatically increase by {rate} over the Annual Base Rent payable for the immediately preceding "
            f"Lease Year{tail}.")


def term(date):
    return f"Lease Termination will now be {date}."


TITLE = [("RENT SCHEDULE - ADDENDUM TO LEASE", "", ""),
         ("1 Sample Road, Suite 1 | Tenant: Sample Tenant LLC | New Rent Commencement: January 1, 2026 | "
          "Term through 12/31/2027", "", "")]

# (name, document parts, expected check id or None for a pass, text in the output). A list is a table.
CASES = [
    # 1: a table with periods and amounts is never dropped without a message
    *[(f"1 '{words}' above the table, {kind}", [R3, words, [LY, A, row]], check, text)
      for words in ("Insurance: unchanged.", "Late fees are unchanged.", "Security Deposit: unchanged.",
                    "Tenant also pays its share of taxes and insurance.", "Effective with the fees below:")
      for kind, row, check, text in (("wrong", X, "3", WRONG), ("correct", B, None, ""))],
    ("1 cost title, no rent table anywhere", [R3, "Estimated Operating Costs and Taxes", [LY, A, X]], "3", UNSURE),
    ("1 cost headings, no rent table anywhere", [R3, [("Lease Year", "Monthly Share", "Annual Share"), A, X]], "3", UNSURE),
    ("1 cost estimate beside a rent table", [R3, [H, A, B], "Estimated Operating Costs and Taxes",
     [("Year", "Monthly", "Annual"), ("2026", "$200.00", "$2,400.00")]], None, "not read as rent"),
    # 2: every rent amount in the clause, with or without a table
    ("2 clause correct", [house(), [H, A, B]], None, ""),
    ("2 clause monthly wrong", [house(monthly="$1,500.00"), [H, A, B]], "3", CLAUSE),
    ("2 clause annual wrong", [house(annual="$21,000.00"), [H, A, B]], "3", CLAUSE),
    ("2 clause both wrong", [house("$18,000.00", "$1,500.00"), [H, A, B]], "3", CLAUSE),
    ("2 no table, x12 wrong", [house(monthly="$1,500.00", tail="")], "3", "a month x 12"),
    ("2 no table, correct", [house(tail="")], None, ""),
    ("2 no table, unreadable amount", ["Effective January 1, 2026 through December 31, 2026, the Annual Base Rent shall be "
     "the sum of $12,000.00 per annum, payable monthly, at a rate of $1.000.00 per month."], "3", UNSURE),
    ("2 undated clause amount is not row 1", ["Tenant shall pay Base Rent of $1,030.00 per month. " + R3, [H, A, B]], "3", CLAUSE),
    ("2 per-SF rate and area give the rent", ["Base Rent starts at $12.00 per rentable square foot per year on 1,000 "
     "rentable square feet. " + R3, [H, A, B]], None, ""),
    ("2 per-SF rate does not give the rent", ["Base Rent starts at $14.00 per rentable square foot per year on 1,000 "
     "rentable square feet. " + R3, [H, A, B]], "3", UNSURE),
    # 3: rents by period in prose, no table
    ("3 lease years, wrong", ["Base Rent escalates 3% annually. For Lease Year 1, Base Rent is $1,000.00 per month. For "
     "Lease Year 2, Base Rent is $1,500.00 per month."], "3", WRONG),
    ("3 lease years, correct", ["Base Rent escalates 3% annually. For Lease Year 1, Base Rent is $1,000.00 per month. For "
     "Lease Year 2, Base Rent is $1,030.00 per month."], None, ""),
    ("3 one sentence, wrong", ["Base Rent, increasing 3% annually, shall be $1,000.00 per month for Lease Year 1 and "
     "$1,500.00 per month for Lease Year 2."], "3", WRONG),
    ("3 two dates, no rate", ["Effective January 1, 2026, monthly rent shall be $1,000.00. Beginning January 1, 2027, "
     "monthly rent shall be $1,500.00."], "3", NO_RATE),
    ("3 first and second year, no rate", ["During the first year Tenant shall pay annual rent of $12,000.00 in equal monthly "
     "payments of $1,000.00. During the second year Tenant shall pay annual rent of $18,000.00 in equal monthly payments of "
     "$1,500.00."], "3", NO_RATE),
    ("3 ranges after the amounts, correct", ["The rent shall be $12,000.00 annually and $1,000.00 monthly from January 1, 2026 "
     "through December 31, 2026, and shall be $12,360.00 annually and $1,030.00 monthly from January 1, 2027 through December "
     "31, 2027. Annual Rent shall escalate 3% each year."], None, ""),
    ("3 same start, two rents", ["Effective January 1, 2026, monthly rent shall be $1,000.00. Effective January 1, 2026, "
     "monthly rent shall be $1,500.00."], "3", UNSURE),
    ("3 a rent with no period", ["Base Rent is $1,000.00 per month. Beginning January 1, 2027, Base Rent is $1,500.00 per "
     "month."], "3", UNSURE),
    ("3 typed lines without the word rent", [R3, "From January 1, 2026 through December 31, 2026, the sum of $1,000.00 per "
     "month", "From January 1, 2027 through December 31, 2027, the sum of $1,500.00 per month"], "3", WRONG),
    ("3 one rent and a rate", ["Effective January 1, 2026, and subject to adjustments as otherwise provided in the Prime Lease, "
     "the monthly rent shall be $1,000.00. Beginning January 1, 2027, and on every lease anniversary thereafter, Rent shall "
     "escalate 3% annually."], None, ""),
    # 4: "fixed" counts only when it describes Base Rent steps
    ("4 CAM is fixed", [S + ":", "CAM is payable in fixed monthly amounts.", [H, A, X]], "3", NO_RATE),
    ("4 utilities are fixed, in a rent paragraph", ["Base Rent is due monthly. Utilities are payable in fixed amounts. " + S +
     ":", [H, A, X]], "3", NO_RATE),
    ("4 one fixed rent is not a step", ["Base Rent is a fixed amount. " + S + ":", [H, A, X]], "3", NO_RATE),
    ("4 rent steps are fixed", ["Base Rent increases in fixed steps. " + S + ":", [H, A, X]], None, ""),
    # 5: increases with no single number
    ("5 words, flat table", ["Base Rent shall increase by three percent annually. " + S + ":", [H, A, F]], "3", WRONG),
    ("5 words, correct", ["Base Rent shall increase by three percent annually. " + S + ":", [H, A, B]], None, ""),
    ("5 two and one-half percent", ["Base Rent shall increase by two and one-half percent annually. " + S + ":",
     [H, A, ("1/2027-12/2027", "$1,025.00", "$12,300.00")]], None, ""),
    ("5 words and figure disagree", ["Base Rent shall increase by three percent (4%) annually. " + S + ":", [H, A, B]], "3", UNSURE),
    ("5 defined-term rate", ['"Escalation Factor" means 3%. ' + S + ". Base Rent shall be multiplied by the Escalation Factor "
     "each year.", [H, A, F]], "3", UNSURE),
    ("5 CPI", ["Base Rent shall increase each year by CPI. " + S + ":", [H, A, F]], "3", UNSURE),
    ("5 greater of", ["Base Rent shall increase annually by the greater of 3% or the increase in CPI. " + S + ":", [H, A, B]],
     "3", UNSURE),
    ("5 rent does not increase", ["Base Rent is not subject to annual increases. " + S + ":", [H, A, F]], None, ""),
    # 6: the clause start, the rows and the termination date agree
    ("6 clause starts a year before the table", [house(start="January 1, 2025"), [H, A, B]], "3", "starts"),
    ("6 table stops before the term does", [term("December 31, 2028"), house(), [H, A, B]], "3", "ends"),
    ("6 table runs past the term", [term("December 31, 2026"), house(), [H, A, B]], "3", "ends"),
    ("6 dates agree", [term("December 31, 2027"), house(), [H, A, B]], None, ""),
    ("6 old date beside the new one", ["The Term, which would otherwise expire on December 31, 2025, is extended from January "
     "1, 2026 through December 31, 2027.", house(), [H, A, B]], None, ""),
    ("6 no termination date is a note", [house(), [H, A, B]], None, "no new termination date"),
    ("6 lease years against the term", [term("December 31, 2028"), house(), [LY, L1, L2]], "3", "ends"),
    ("6 stub in the clause, table starts after it", ["Base rent for the period October 1, 2025 through December 31, 2025 shall "
     "continue at the existing rate of $950.00 per month. " + house(), [H, A, B]], None, ""),
    ("6 prose period past the term", [term("June 30, 2026"), "Effective January 1, 2026 through December 31, 2026, the Annual "
     "Base Rent shall be the sum of $12,000.00 per annum, payable at a rate of $1,000.00 per month."], "3", "ends"),
    # 7: Lease Year labels
    ("7 clause differs from Lease Year 1", [house("$18,000.00", "$1,500.00"), [LY, L1, L2]], "3", CLAUSE),
    ("7 clause monthly differs", [house(monthly="$1,500.00"), [LY, L1, L2]], "3", CLAUSE),
    ("7 correct", [house(), [LY, L1, L2]], None, ""),
    ("7 wrong second year", [house(), [LY, L1, LX]], "3", WRONG),
    # P: layouts found in signed paper that were blocked
    ("P title rows inside the table", [house(), [*TITLE, H, A, B]], None, ""),
    ("P title rows, wrong step", [house(), [*TITLE, H, A, X]], "3", WRONG),
    ("P installments as set forth below", ["During the Extension Term, Tenant shall pay Base Rent in equal monthly installments "
     "as set forth below. Base Rent increases by 3% on each January 1 beginning January 1, 2027.", [H, A, B]], None, ""),
    ("P payable as follows", ["Tenant shall pay Base Rent for the Premises as follows, increasing 3% annually:", [H, A, B]], None, ""),
    ("P clause states the rent, no pointer", [house(tail=""), [H, A, B]], None, ""),
    ("P no pointer, stub row with no clause", [house(tail=""), [H, ("10/2025-12/2025", "$900.00", "$2,700.00"), A, B]], "2",
     "starts before the rent clause"),
    ("P abated cell with a cross-reference", ["Base Rent for January 2026 is abated. Commencing February 1, 2026, " + R3,
     [H, ("1/2026-1/2026", "Abated", "Abated (see \u201cRent Abatement\u201d)"), ("2/2026-1/2027", *A[1:]),
      ("2/2027-1/2028", *B[1:])]], None, ""),
    ("P option years after the term", [term("December 31, 2026"), "Base Rent, commencing January 1, 2026, shall be $12,000.00 "
     "annually and $1,000.00 monthly.", "Tenant has an option to extend the Term. Effective January 1, 2027, and each subsequent "
     "lease anniversary, monthly rent shall escalate 3% from the prior year.", [("Option Year", "Base Monthly Rent",
     "Base Annual Rent"), B, ("1/2028-12/2028", "$1,060.90", "$12,730.80")]], None, ""),
    ("P option years, wrong first step", [term("December 31, 2026"), "Base Rent, commencing January 1, 2026, shall be $12,000.00 "
     "annually and $1,000.00 monthly.", "Tenant has an option to extend the Term. Effective January 1, 2027, and each subsequent "
     "lease anniversary, monthly rent shall escalate 3% from the prior year.", [("Option Year", "Base Monthly Rent",
     "Base Annual Rent"), X, ("1/2028-12/2028", "$1,545.00", "$18,540.00")]], "3", WRONG),
    ("P clause broken over two paragraphs", ["Commencing January 1, 2026 the monthly Base Rent, increasing 3% annually, shall be "
     "paid by", "Tenant in accordance with the following schedule:", [H, A, B]], None, ""),
    ("P one period in one sentence", [term("December 31, 2026"), "Rent: Effective January 1, 2026 through December 31, 2026, the "
     "Annual Base Rent shall be the sum of $12,000.00 per annum, payable at a rate of $1,000.00 per month."], None, ""),
    ("P open-ended last row", [house(), [H, A, B, ("Lease Year 3 and thereafter, if the Expiration Date is adjusted beyond "
     "December 31, 2028, whichever is later", "Prior Lease Year x 1.03", "Prior Lease Year x 1.03")]], "3", UNSURE),
    ("P tabs inside the clause", ["The rent shall be $12,000.00 annually and $1,500.00\t\t\tmonthly from January 1,\t\t2026 through "
     "December 31, 2026."], "3", "a month x 12"),
    ("P subject to adjustments, two dates", ["Effective January 1, 2026, and subject to adjustments as otherwise provided in the "
     "Prime Lease, the monthly rent shall be $1,000.00. Beginning January 1, 2027, monthly rent shall be $1,500.00."], "3", NO_RATE),
    ("P past-due rent is not Base Rent", ["As of July 15, 2025, Tenant was indebted to Landlord in the amount of $6,000.00 for past "
     "due rent. " + house(tail="")], None, ""),
    ("P annual rent restated without a date", ["Effective January 1, 2026, monthly Rent shall equal $1,000.00. Tenant agrees to pay "
     "the total Annual Rent of $12,000.00 in advance."], None, ""),
    ("P amount after the schedule wording", ["Tenant shall pay Base Annual Rent in equal monthly installments of Base Monthly Rent in "
     "accordance with the following schedule: $12,000.00 beginning January 1, 2026, increasing by three percent (3%) over the prior "
     "year's Base Annual Rent on each January 1 thereafter.", [H, A, B]], None, ""),
    ("P market rent in an option paragraph", [R3, [H, A, B], "Option to Renew: Tenant has one option to extend the Term. The Renewal "
     "Term is on the terms of the Lease, except that Base Rent shall increase to Fair Market Rent."], None, ""),
    ("P renewal term defined by the option, used in the next paragraph", [R3, [H, A, B], "Tenant has one option to extend the Term for "
     "five years (the \u201cRenewal Term\u201d).", "The Renewal Term is on the terms of the Lease, except that Base Rent shall increase "
     "to Fair Market Rent."], None, ""),
    ("P one rent and its yearly increase in one sentence", ["Commencing January 1, 2026 and continuing through December 31, 2028, Base "
     "Rent shall be $1,000.00 per month and shall increase at the rate of three percent (3%) per annum."], None, ""),
    ("3 one sentence, second year repeats the first", ["Rent shall be $1,000.00 monthly from January 1, 2026 through December 31, "
     "2026, and shall be $1,000.00 monthly from January 1, 2027 through December 31, 2027. Base Rent shall escalate 3% annually."],
     "3", WRONG),
    ("6 listed prose periods stop before the term does", [term("December 31, 2028"), "Rent shall be $1,000.00 monthly from January 1, "
     "2026 through December 31, 2026, and shall be $1,030.00 monthly from January 1, 2027 through December 31, 2027. Base Rent shall "
     "escalate 3% annually."], "3", "ends"),
    ("P one flat rent for three years beside a separate increase", ["Base Rent shall increase 3% each year. " + S + ":",
     [H, ("1/2026-12/2028", *A[1:])]], "3", "one row per lease year"),
    ("P Base Rent shall be as follows", ["Base Rent shall be as follows, escalating at 3% annually:", [H, A, B]], None, ""),
    ("P stated figure contradicts the rate", ["Base Rent for Lease Year 2 is $1,500.00 per month. " + R3, [LY, L1, LX]], "3",
     "which governs"),
    ("P defined-term rate in one sentence with the schedule", ['"Escalation Factor" means 3%. ' + S + ": Base Rent shall be "
     "multiplied by the Escalation Factor each year.", [H, A, F]], "3", UNSURE),
    # W: unplanned wording that carried wrong rent past the first version of these checks
    ("W rent stated together with other charges", ["Base Rent, plus Tenant's share of taxes, shall be $1,500.00 per month. " + R3,
     [H, A, B]], "3", CLAUSE),
    ("W wrong rent beside a deposit", ["Commencing January 1, 2026, Tenant shall pay Base Rent of $1,500.00 per month and a security "
     "deposit of $1,000.00. " + R3, [H, A, B]], "3", CLAUSE),
    ("W right rent beside a deposit", ["Commencing January 1, 2026, Tenant shall pay Base Rent of $1,000.00 per month and a security "
     "deposit of $1,500.00. " + R3, [H, A, B]], None, ""),
    ("W deposit equal to a later month's rent", [R3, [H, A, B], "Tenant shall increase the security deposit to equal the last month's "
     "Base Rent of $1,030.00."], None, ""),
    ("W wrong rent after an abated month", ["Base Rent for December 2025 is abated and commencing January 1, 2026 Base Rent shall be "
     "$1,500.00 per month. " + R3, [H, A, B]], "3", CLAUSE),
    ("W abated amount is not a rent", [R3, [H, A, B], "Base Rent in the amount of $500.00 for December 2025 is abated."], None, ""),
    ("W annual and monthly in two sentences, wrong", ["Base Rent shall be $12,000.00 per year. Monthly installments shall be "
     "$1,500.00."], "3", "a month x 12"),
    ("W annual and monthly in two sentences, right", ["Base Rent shall be $12,000.00 per year. Monthly installments shall be "
     "$1,000.00."], None, ""),
    *[(f"W {words}", [f"Base Rent shall {words}. {S}:", [H, A, B]], "3", UNSURE) for words in (
        "increase by 3% every two years", "increase 3% biennially", "decrease by 3% annually")],
    ("W increase from the second anniversary", ["Beginning on the second anniversary, Base Rent shall increase by 3% each year. " + S
     + ":", [H, A, B]], "3", UNSURE),
    ("W increase from the third Lease Year", ["Commencing with the third Lease Year, Base Rent shall increase by 3% annually. " + S
     + ":", [H, A, B]], "3", UNSURE),
    ("W increase from the second Lease Year", ["Commencing on the first day of the second Lease Year and on the first day of each "
     "Lease Year thereafter, the Annual Base Rent shall increase 3% per year. " + S + ":", [H, A, B]], None, ""),
    ("W the only rate is for an option term", [S + ":", [H, A, B], "If Tenant exercises its option, Base Rent shall increase 3% "
     "annually during the option term."], "3", NO_RATE),
    ("W exercising an option at a stated rate", ["Tenant exercises its option to extend the Term, and Base Rent shall increase 3% "
     "annually. " + S + ":", [H, A, B]], None, ""),
    ("W clause starts mid-month, amounts", [house(start="January 15, 2026"), [H, A, B]], "3", "starts"),
    ("W clause starts mid-month, pointer", ["Commencing January 15, 2026, " + R3, [H, A, B]], "3", "starts"),
    ("W title row gives another end of term", [term("December 31, 2027"), house(), [
        TITLE[0], (TITLE[1][0].replace("12/31/2027", "12/31/2028"), "", ""), H, A, B]], "3", "title"),
    ("W annual escalations by a defined term", ["Base Rent is subject to annual escalations equal to the Escalator. " + S + ":",
     [H, A, F]], "3", UNSURE),
    ("W increase by a rate to a stated rent, right", ["Commencing January 1, 2026, Base Rent shall be $1,000.00 per month. On January "
     "1, 2027, Base Rent shall increase by 3% to $1,030.00 per month."], None, ""),
    ("W increase by a rate to a stated rent, wrong", ["Commencing January 1, 2026, Base Rent shall be $1,000.00 per month. On January "
     "1, 2027, Base Rent shall increase by 3% to $1,500.00 per month."], "3", WRONG),
    ("W term extended for years, ending on a date", ["The Term is extended for a period of five (5) years, ending December 31, 2030.",
     house(), [H, A, B]], "3", "ends"),
    *[(f"W Lease Year rows, term dated by its own clause, {kind}", [words, R3, [LY, L1, L2]], check, text)
      for kind, words, check, text in (
          ("right", "The Term is extended from January 1, 2026 through December 31, 2027.", None, ""),
          ("wrong", "The Term is extended from January 1, 2026 through December 31, 2028.", "3", "ends"),
          ("old expiry, right", "The Lease, which would otherwise expire on December 31, 2025, is extended through December 31, 2027.",
           None, ""),
          ("old expiry, wrong", "The Lease, which would otherwise expire on December 31, 2025, is extended through December 31, 2028.",
           "3", "ends"))],
    ("W guaranty cap is not a rent",[house(), [H, A, B], "Guarantor's liability is limited to twelve months of Base Rent, or "
     "$12,360.00."], None, ""),
    ("W reimbursement is not a rent", [house(), [H, A, B], "Tenant shall reimburse Landlord $2,500.00 for repairs with the next "
     "payment of Rent."], None, ""),
    # R4-1: only explicit reset wording lets a stated rent differ from the stated rate
    *[(f"R4 step of 50% beside '{words}'", [f"Beginning January 1, 2027, monthly Base Rent shall be $1,500.00, {words}.",
       "Commencing January 1, 2026, " + R3, [H, A, X]], check, text)
      for words, check, text in (
          ("payable by ACH instead of check", "3", "which governs"), ("payable during the extension", "3", "which governs"),
          ("payable on renewal", "3", "which governs"), ("payable monthly except on holidays", "3", "which governs"),
          ("payable in lieu of notice", "3", "which governs"), ("notwithstanding any notice", "3", "which governs"),
          ("which is a reset of the rent", None, "confirm the reset is agreed"),
          ("notwithstanding the increase stated below", None, "confirm the reset is agreed"),
          ("in lieu of the annual increase", None, "confirm the reset is agreed"))],
    # R4-2: an abatement must be about rent and cover the row that shows no rent
    *[(f"R4 zero row, '{words}'", [words, R3, [H, *zero, A, B]], check, text)
      for zero, words, check, text in (
          (Z12, "Each party waives trial by jury.", "3", FREE), (Z12, "Landlord waives late fees on Rent.", "3", FREE),
          (Z12, "Base Rent is abated for one month.", "3", FREE), (Z12, "Base Rent is abated for January 2025.", "3", FREE),
          (Z12, "Operating Costs are abated from January 1, 2025 through December 31, 2025.", "3", FREE),
          (Z12, "Rent is payable without abatement from January 1, 2025 through December 31, 2025.", "3", FREE),
          (Z12, "Base Rent is abated from January 1, 2025 through December 31, 2025.", None, ""),
          (Z12, "Base Rent is abated for the first twelve (12) months.", None, ""),
          (Z12, "Landlord waives Base Rent for 2 months.", "3", FREE),
          (Z12, "No Base Rent is due for the period from January 2025 to December 2025.", None, ""),
          (Z3, "Base Rent is abated for October, November and December 2025.", None, ""),
          (Z3, "Base Rent is abated for October and November 2025.", "3", FREE),
          (Z3, "Tenant shall have three (3) months of free rent beginning October 1, 2025.", None, ""),
          (Z3, "Tenant shall have three (3) months of free rent beginning September 1, 2025.", "3", FREE),
          (Z3, "Base Rent is abated October 1 through December 31, 2025.", None, ""))],
    *[(f"R4 zero Lease Year, abated for Lease Year {n}", [f"Base Rent is abated for Lease Year {n}.", R3, [
        LY, ("Lease Year 1", "$0.00", "$0.00"), ("Lease Year 2", *A[1:]), ("Lease Year 3", *B[1:])]], check, text)
      for n, check, text in ((1, None, ""), (2, "3", FREE))],
    # R4-3: a cost word in the headings of the only table
    *[(f"R4 only table headed '{head}'", [R3, [("Lease Period", head, "Annual"), A, X]], "3", UNSURE)
      for head in ("Monthly (incl. CAM)", "Monthly Installment (excl. taxes)")],
    ("R4 cost-headed table, no schedule named", ["Tenant shall pay Base Rent monthly.", [
        ("Lease Period", "Monthly (incl. CAM)", "Annual"), A, X]], "3", UNSURE),
    ("R4 cost-headed table beside a rent table", [R3, [H, A, B], "Estimates:", [("Lease Period", "Monthly CAM", "Annual CAM"), A]],
     None, "not read as rent"),
    # R4-4: ordinary wording that was not read
    ("R4 in lieu of the existing rent, wrong", ["In lieu of the existing rent, Tenant shall pay Base Rent of $1,500.00 per month, "
     "being $12,000.00 per year."], "3", "a month x 12"),
    ("R4 in lieu of the existing rent, against the table", ["In lieu of the existing rent, Tenant shall pay Base Rent of $1,500.00 "
     "per month. " + R3, [H, A, B]], "3", CLAUSE),
    ("R4 in lieu of the existing rent, right", ["In lieu of the existing rent of $950.00 per month, Tenant shall pay Base Rent of "
     "$1,000.00 per month. " + R3, [H, A, B]], None, ""),
    ("R4 existing rent replaced with a new one", ["The existing Base Rent of $950.00 per month is replaced with $1,500.00 per month. "
     + R3, [H, A, B]], "3", CLAUSE),
    *[(f"R4 '{amount}' is read, {kind}", [f"Tenant shall pay Base Rent of {amount} per month. " + R3, [H, A, B]], check, text)
      for kind, check, text, amounts in (("wrong", "3", CLAUSE, ("USD 1,500", "1,500 dollars", "US$1,500")),
                                         ("right", None, "", ("USD 1,000", "1,000 dollars")))
      for amount in amounts],
    ("R4 cents over 100 are not an amount", ["Tenant shall pay Base Rent of One Thousand and 00/100 Dollars ($1,000.00) per month. "
     + R3, [H, A, B]], None, "in words"),
    *[(f"R4 '{words}' in the next sentence, {kind}", [f"Tenant shall pay Base Rent of $1,000.00 per month. {words}{amount}."],
       check, text)
      for words in ("The annual total is ", "This totals ", "Total annual rent: ")
      for kind, amount, check, text in (("wrong", "$18,000.00 per year", "3", "a month x 12"),
                                        ("right", "$12,000.00 per year", None, ""))],
    *[(f"R4 '{words}', {kind}", [f"Base Rent {words}. {S}:", [H, A, row]], check, text)
      for words in ("rises by 3% each year", "shall rise 3% annually", "goes up by 3% each year",
                    "for each Lease Year shall be 103% of the prior year's Base Rent")
      for kind, row, check, text in (("wrong", X, "3", WRONG), ("flat", F, "3", WRONG), ("right", B, None, ""))],
    ("R4 goes up by the CPI change", [f"Base Rent goes up by the CPI change each year. {S}:", [H, A, F]], "3", UNSURE),
    ("R4 a percentage that cannot be placed", [f"Base Rent for each Lease Year is 97% of the published index rent. {S}:", [H, A, F]],
     None, "97%"),
    ("R4 'give rise to' is not an increase", [R3, [H, A, B], "Nonpayment of Rent may give rise to a default."], None, ""),
    ("R4 holdover rent is not an escalation", [R3, [H, A, B], "If Tenant holds over, Base Rent shall increase to 150% of the Base "
     "Rent then payable."], None, ""),
    ("R4 holdover increase is not a second rate", [R3, [H, A, B], "If Tenant holds over, Base Rent shall increase by 50%."], None, ""),
    # R4-4: what was not compared is counted on the last line
    ("R4 last line, nothing outstanding", [term("December 31, 2027"), house(), [H, A, B]], None,
     "0 of 16 failed, 0 items NOT compared"),
    ("R4 last line, one note", [house(), [H, A, B]], None, "0 of 16 failed, 1 item NOT compared"),
    ("R4 last line, two notes", [R3, [LY, L1, L2], term("December 31, 2027"), "Tenant has one option to renew at Base Rent of "
     "$2,000.00 per month."], None, "0 of 16 failed, 2 items NOT compared"),
    ("R4 last line of a failed report", [house(), [H, A, X]], "3", "1 item NOT compared"),
    ("R4 difference inside the USD 1.00 tolerance", [term("December 31, 2027"), R3, [H, (A[0], A[1], "$12,000.90"), B]],
     None, "$0.90"),
    # N: wording that must not bind a schedule
    ("N address set forth below", ["Tenant shall pay Base Rent to the address set forth below.", [LY, A]], "2", "no clause binds"),
    ("N costs follow the schedule", ["Operating Costs are payable in accordance with the following schedule:", [H, A]], "2",
     "no clause binds"),
]


def write_docx(path, parts):
    body = "".join(base._table_xml(p) if isinstance(p, list) else base._paras([p])
                   for p in [*parts, *base.TestRentDefectsStopTheDraft.OTHER, base._FILLER])
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", base._CONTENT_TYPES)
        z.writestr("_rels/.rels", base._RELS)
        z.writestr("word/document.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w='
                   f'"http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>')
    return str(path)


class TestReReviewCases(base.TempDirCase):
    def test_cases(self):
        for i, (name, parts, check, text) in enumerate(CASES):
            with self.subTest(name):
                rc, out = base.run_cli(write_docx(self.tmp / f"{i}.docx", parts))
                self.assertEqual(rc, 1 if check else 0, out)
                self.assertIn(text, out)
                if check:
                    self.assertRegex(out, rf"\[BLOCK\] {check} ")

    def test_a_crash_in_the_rent_checks_blocks(self):
        # run_checks() reports a check that raises as MED, which exits 0.
        import contextlib
        import io
        from unittest import mock
        import addendum_qc
        path = write_docx(self.tmp / "crash.docx", [R3, [H, A, B]])
        for target in ("arithmetic_problems", "clause_problems", "from_docx"):
            with self.subTest(target), mock.patch.object(addendum_qc.rent_schedule, target, side_effect=ValueError("x")):
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertIs(addendum_qc.scan(path), True)
                self.assertIn(UNSURE, out.getvalue())

    def test_builder_termination_date_must_match_the_last_row(self):
        import build_addendum_docx
        b = base.TestRentScheduleCases
        for date, code in (("September 30, 2028", 0), ("September 30, 2029", 1), ("September 30, 2027", 1)):
            with self.subTest(date):
                cfg = dict(b.BUILD, new_termination_date=date, rent=dict(b.RENT, schedule=[b.B1, b.B2]))
                rc, out = base.run_cli(build_addendum_docx.build_addendum(cfg, str(self.tmp / "b.docx")))
                self.assertEqual(rc, code, out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
