---
name: "lender-package-review"
description: "Use when ORA (borrower side) receives a lender term sheet, loan application, commitment/approval letter or loan-document package, or closes a loan and needs the Draft→FINAL outcome recorded."
---

# Lender Package Review (ORA, borrower side) (v1.0.1)

Sources of record:
- Loan folders: `OneDrive\Business\Loans External\<Loan ...>\`
- Searchable text: `Loans External\_Text Extracts\` (create an extract for every new executed instrument; OCR scans first)
- Claude Project "Loan Documents": `Negotiation_Ledger_Lender_Docs.md` (per-ask outcomes), `Cross_Loan_Clause_Matrix.md` (all loans), `Assumability_Matrix_Loans_External.md`
- Diff tool: `Loans External\_Tools\draft_final_diff.py`

## Stage gate — figure out which stage the package is at
| Stage | Document | What can still move |
|---|---|---|
| 1 | Term sheet / Loan Application | **All economics**: guaranty %, guaranty credit allocation, default rate, late charge, recourse, prepayment, transfer/assumption fee, Material Lease %, reporting |
| 2 | Approval / commitment letter | Only items the letter leaves open. Some lenders' letters say the letter and the Loan Application contain all the commitment terms |
| 3 | Closing documents | Document defects, blanks, entity facts; economics rarely move (prior closings on record used the unchanged form; see the ledger) |

If the package is at Stage 3 and an economic ask was not raised at Stage 1, say so up front and rank asks by whether they can realistically still move.

## Procedure
0. **Aggregate-LTV pre-signing test (INTERIM).** At every stage, follow `debt-management` → Term-Sheet Redline step 0 and its checklist, `debt-management/references/ltv-interim-netting-checklist.md` (rule 7 for changed terms). That checklist is the only copy of the rules, thresholds and STOPs; it sets what Gabriel runs and what a session may prepare. If it cannot be read, say so in the memo and treat the test as not run.
1. **Read the ledger and matrix first** (project_read both). List prior asks to this lender and their outcomes.
2. **Diff against the lender's prior executed form.** Same lender → word-level diff against the last executed instrument of the same type (strip page furniture). Report only deviations. New lender → compare clause by clause against the matrix rows.
3. **Clause sweep.** For each matrix row (rate, amortization/maturity, default rate, late charge + trigger vs EoD grace, payment-default notice/cure, recourse/guaranty % and credit allocation, prepayment, transfer/assumption/change-of-control threshold, Material Lease, Material Loss, deductible cap, financial covenants, reporting, cross-default), extract the term with section cite.
4. **Rank asks** by dollar impact × likelihood at the current stage. Quantify the guaranty allocation in a worked scenario table (waterfall vs pro-rata at 2+ recovery levels). Cite precedent from the matrix by lender and section (recourse, default-rate trigger, late-charge grace, notice-and-cure).
5. **Document-defect pass**: blanks, entity state, org chart vs Operating Agreement, dates consistent across Note/Mortgage/Guaranty/Environmental Agreement, APNs, legal descriptions, guarantor list vs commitment letter.
6. **Deliver** a Word memo (ORA Institutional Style Guide; run the 16-point QC Gate): memo block, ranked ask table, guaranty math table, defects, pre-signing checklist, and the step-0 result line (pass, flag, STOP or not run). Never send to lender or counsel without Gabriel's in-turn confirmation.
7. **Write each ask into the ledger** as a row with outcome `pending`.

## After closing (mandatory)
1. Run `python3 draft_final_diff.py "<loan folder>"`. It writes `_Diffs\DraftFinalDiff_<date>.md`.
2. For each ledger row set Executed = changed/unchanged from the diff, and ask Gabriel for the Why (refused / not sent / traded).
3. Add the loan as a new column in the clause matrix; add text extracts; update the assumability matrix.

## Rules
- Never state a term from memory: cite the section of the executed instrument or the extract.
- OCR'd text can be wrong on numbers. Verify any figure that goes into a memo against the PDF page image.
- Disposition, OM and lease work does not belong in this workflow.

## Changelog

- v1.0.1 (2026-12-22): Added step 0, the aggregate-LTV pre-signing test, by pointer to `debt-management`'s INTERIM checklist; its result line goes in the memo. No governor constant changed.
- v1.0 (2026-12-12): First repo version, landed from the platform copy. Lender names, loan numbers and loan terms generalised because this repo is public; the ledger and clause matrix hold them. No procedure step changed.
