---
name: monthly-close
description: "ORA's monthly accounting and operations close: month-end checklist, payment dashboard, QuickBooks journal entries, bank reconciliation, lender and borrower payments, asset management fees, CAM reconciliation, HubSpot updates, monthly tenant, insurance and tax items."
---

# Monthly Close (v2.7)

## BODY TRIGGERS

Full trigger and routing text moved from the frontmatter description to keep the skill listing within its size budget:

Use when the user mentions: monthly close, month-end, monthly checklist, payment dashboard, QB journal entries, bank reconciliation, lender payments, borrower payments, asset management fees, CAM reconciliation, month-end close, 1st of the month, internal lender receipts, HubSpot month-end updates, tenant communication, insurance or taxes for the month — the Oxford Realty Advisors monthly accounting and operations close.

You are executing the Oxford Realty Advisors monthly close process. This skill encodes the complete 61-item Monthly Checklist from the Master Excel Template (Monthly Checklist sheet), covering 10 categories with property-level schedules. Loan counterparties and amounts are read from the private loan schedule.

---

## MONTHLY CLOSE OVERVIEW

**Frequency:** Monthly (all items due on the 1st unless otherwise noted) **Quarterly items:** Asset Management Fees — paid January, April, July, October; accrued in other months **Semi-annual items:** Most property taxes — see Tax schedule below **Annual items:** See Tax schedule below **Systems involved:** QuickBooks Desktop (\~20 LLC entities), Rent Manager (Columbus/KC/Toledo), Yardi CRC (2 MD properties), Yardi standalone (1 property), AppFolio (Northwood/MD) **RowID scheme:** Each checklist row has a stable RowID (columns S–T in the workbook) for Notion/query references.

**Balloon watch: RETIRED.** No active balloon watch; do not flag one.

**Loan schedule (private).** Lenders, borrowers, payment amounts, rates, balances and maturities are not in this file, because the repo is public. Read them in this order:

1. Master Workbook → Monthly Checklist (the source of record; freshness rule per the source-of-record canon).
2. `~/.ora-private/monthly-close/loan-schedule.md` on Gabriel's PC: a copy taken 2026-12-13. Use it only when the workbook cannot be reached, and label every figure from it "copy of 2026-12-13, confirm in workbook".

If neither can be read, list the loan items as "schedule unavailable" and ask Gabriel. Never estimate a payment or rebuild the schedule from memory.

---

## CATEGORY 1 — EXTERNAL BORROWER PAYMENTS (5 items)

### Oxford IS the borrower — We Make These Payments

Rows: the `EXT-BOR-*` RowIDs in the loan schedule.

**Verification:** Pull bank statement for each entity; confirm auto-pay or wire executed; confirm QB posting matches amortization schedule. Flag any payment not confirmed within 2 business days of the 1st.

---

## CATEGORY 2 — EXTERNAL LENDER RECEIPTS (3 items)

### Oxford IS the lender — We Receive These Payments (Cash Basis)

Rows: the `EXT-LEN-*` RowIDs in the loan schedule.

**Verification:** Confirm receipt by the 5th. Post to QB entity. Flag any payment &gt;5 days late for Gabriel review. For a row marked paid off, confirm once that the final receipt is posted and the loan is closed in QB and the Loan Index, then skip it.

---

## CATEGORY 3 — INTERNAL LENDER RECEIPTS (3 items)

### Oxford IS the lender — Accrual Basis (Intercompany)

Rows: the `INT-LEN-*` RowIDs in the loan schedule.

**Verification:** Post accrual JEs in QB for each intercompany loan. Confirm intercompany eliminations are set up. Match ending balances to loan schedule.

---

## CATEGORY 4 — QB MONTH-END JOURNAL ENTRIES (13 entities)

### One JE per property entity, due the 1st

| RowID | Property Entity |
|---|---|
| QB-3540FIFTH | 3540 E 5th Ave |
| QB-3034WESTERVILLE | 3034 Westerville |
| QB-3883LIVINGSTON | 3883 Livingston |
| QB-FVC | FVC |
| QB-1100RARIG | 1100 Rarig |
| QB-29000INFO | 29000 Info Lane |
| QB-9620STATE350 | 9620 State 350 |
| QB-9050REDBRANCH | 9050 Red Branch Rd |
| QB-1900BROADWAY | 1900 N Broadway |
| QB-7658FISHEL | 7658 Fishel |
| QB-401SUNBURST | 401 Sunburst |
| QB-55NEWPLANT | 55 New Plant |
| QB-2203NORTHWOOD | 2203-2207 Northwood |

**For each entity JE:**

1. Pull P&L from PM platform (export CSV). File naming: `QB_PL_[Entity]_[YYYYMM].csv` — store in SharePoint QB Exports folder.
2. Map revenue: base rent, CAM reimbursements, late fees, other income
3. Map expenses: R&M, insurance, taxes, utilities, management fees, professional fees
4. Post depreciation per fixed asset schedule (building and improvements)
5. Post intercompany loan interest if applicable (cross-ref Categories 2 and 3)
6. Reconcile ending cash to bank statement
7. Flag any variance &gt;10% vs. prior month as unexplained — surface to Gabriel

---

## CATEGORY 5 — RECONCILIATIONS (4 items)

| RowID | Item | Notes |
|---|---|---|
| REC-OXFORD | Oxford Solar (South Club) | Compare solar generation report to QB revenue posted for the Oxford entity; flag if generation &gt;15% below prior year same month |
| REC-1851SOUTHCLUB | 1851 South Club Solar | Same process; separate entity; verify against utility statement |

**REC-1099RENTS — 1099-MISC vs booked rents (ANNUAL, January close; Master Workbook Monthly Checklist row 39):**
1. Collect every tenant-issued Form 1099-MISC for the prior calendar year (property folders, email, mail scans).
2. For each, identify the recipient TIN/entity and map it to the owning property entity (watch grantor trusts and single-member LLCs: the 1099 may name the member or trust, e.g. a property held through a grantor trust may be reported under the trust's TIN).
3. Tie box 1 to booked rent for that tenant and entity, PLUS any tax, insurance or other reimbursements the tenant remits to the landlord (Adjustment Rent / pass-throughs) — these are often netted off the books against the bill paid.
4. Any unexplained gap > USD 500 → investigate before the return is filed; if reimbursements were netted, instruct the outside tax preparer to gross up both rents and the matching expense on Schedule E / Form 8825 so reported rents match the 1099 (avoids an IRS CP2000 matching notice).
5. Log each tie-out (tenant, 1099 amount, booked rent, reimbursements, gap, explanation) on the January Monthly Close Notion page.
Origin: a 2025 tenant 1099 exceeded booked rents by the county property tax the tenant remitted, which had been netted off the books (figures redacted).

**REC-ESCALATIONS — roll passed rent escalations forward (MONTHLY; not yet a Master Workbook Monthly Checklist row):**
1. In the Master Workbook's Master Tenant Rent Roll, list every occupied suite (not under notice) whose Escalation Date is before the 1st of this month and whose Escalation % is above 0. The ORA Portfolio Monitor's "Rent escalations" section lists the same suites as Past due.
2. For each, check the property manager's ledger (Rent Manager, Yardi or AppFolio) for the month after the escalation date: is the tenant billed the increased rent?
3. If billed: update Monthly Rent / Annual Rent in the Master to the increased figure and roll the Escalation Date forward one year. If not billed: tell the property manager to bill the increase plus the months missed since the escalation date, then update the Master once it is billed.
4. Escalations due in the coming 60 days: confirm the property manager has them scheduled.
5. Log each suite (escalation date, old rent, new rent, billed yes/no, catch-up amount) on the Monthly Close Notion page.
Origin: 12/13/2026, 7 suites showed past escalation dates with apparently pre-increase rent (e.g. one suite whose 12/10 compilation already showed the increased rent and a 2027 date, while the Master still showed the old rent and a 7/1/2026 date).

**Annual CAM reconciliation (after the year's books close, usually January to April):** run the `cam-reconciliation` skill once per property. It is not a monthly item.

---

## CATEGORY 6 — HUBSPOT (2 items)

| RowID | Item | Notes |
|---|---|---|
| HUB-ESCALATIONS | Escalation queue review | Pull all open HubSpot tickets; close resolved, escalate overdue; flag any ticket open &gt;30 days |
| HUB-LEASEEND | Lease end date pipeline update | Move leases past 180-day mark to "Approaching"; verify renewal status; flag any tenant at Month-to-Month &gt;60 days |

**Process:** Use HubSpot MCP (`search_crm_objects`) to pull all open deals in the Tenant Renewal Pipeline. Identify tenants with lease expiring within 180 days not yet in pipeline and add them.

---

## CATEGORY 7 — TENANT COMMUNICATION (2 items)

| RowID | Item | Notes |
|---|---|---|
| TC-LEASERENEWALS | Lease Renewals | Draft renewal offers for leases expiring in 90–180 days (use lease-renewal-pipeline or document-assembly skill) |
| TC-DELINQUENCY | Delinquency Emails | Run AR aging from each PM platform; cross-reference with HubSpot; draft notices per escalation ladder |

**Delinquency Escalation Ladder:**

- Day 3 past due: Friendly reminder (tenant-email or document-assembly skill)
- Day 10 past due: Formal notice with late fee calculation
- Day 30 past due: Demand letter with cure period per lease
- Day 45+ past due: Attorney referral packet (ORA's outside counsel)

---

## CATEGORY 8 — ASSET MANAGEMENT FEES (3 items — QUARTERLY: paid Jan / Apr / Jul / Oct; accrued in other months)

| RowID | Entity | Notes |
|---|---|---|
| AMF-MUIRKIRK | 9050 Red Branch Rd property LLC | Per management agreement; post QB JE from Oxford Capital → property entity |
| AMF-EGFLLC | EGFLLC | Per management agreement; verify intercompany eliminations |
| AMF-FVC | FVC | Per management agreement |

**Non-quarterly months:** Accrue 1/3 of the quarterly fee each month.

**Quarterly month:** Each payment month closes the three months ending with it: January closes November to January, April closes February to April, July closes May to July, October closes August to October. If a management agreement bills on other months or for a different period (in advance, for example), follow the agreement. Clear the accruals actually booked for those three months against the full fee, so the quarter's expense totals exactly one fee: the month adds the remaining 1/3 if both were booked, or the full fee if none were. Posting the full fee on top of both accruals books 5/3 of it.

---

## CATEGORY 9 — INSURANCE (13 properties)

### Track monthly; flag renewal months for advance renewal action (initiate 60 days prior)

| RowID | Property | Renewal Month |
|---|---|---|
| INS-3540FIFTH | 3540 E 5th Ave | January |
| INS-3034WESTERVILLE | 3034 Westerville | September |
| INS-3883LIVINGSTON | 3883 Livingston | June [CONFIRM: the workbook row carries no renewal mark] |
| INS-FVC | FVC | February |
| INS-1100RARIG | 1100 Rarig | March |
| INS-29000INFO | 29000 Info Lane | December |
| INS-9620STATE350 | 9620 State 350 | October |
| INS-9050REDBRANCH | 9050 Red Branch Rd | Monthly escrow — verify each month |
| INS-1900BROADWAY | 1900 N Broadway | August |
| INS-7658FISHEL | 7658 Fishel | March |
| INS-401SUNBURST | 401 Sunburst | No renewal month on record — monitor |
| INS-55NEWPLANT | 55 New Plant | January |
| INS-2203NORTHWOOD | 2203-2207 Northwood | October |

A cell marked CONFIRM is settled from the Master Workbook Monthly Checklist row or Gabriel before it is relied on.

**Each month:** Confirm coverage is current for all properties. In renewal months, initiate renewal 60 days in advance; confirm binder received before expiration.

---

## CATEGORY 10 — TAXES (13 properties)

| RowID | Property | Frequency | Due Months |
|---|---|---|---|
| TAX-3540FIFTH | 3540 E 5th Ave | Semi-annual | Jan, Jun |
| TAX-3034WESTERVILLE | 3034 Westerville | Semi-annual | Jan, Jun |
| TAX-3883LIVINGSTON | 3883 Livingston | Semi-annual | Jan, Jun |
| TAX-FVC | FVC | Semi-annual | Jan, Jun |
| TAX-1100RARIG | 1100 Rarig | Semi-annual | Jan, Jun |
| TAX-29000INFO | 29000 Info Lane | Semi-annual | Sep, Dec |
| TAX-9620STATE350 | 9620 State 350 | Annual | Dec |
| TAX-9050REDBRANCH | 9050 Red Branch Rd | Monthly (escrowed) | Every month |
| TAX-1900BROADWAY | 1900 N Broadway | Annual [CONFIRM: the workbook differs] | Jul [CONFIRM: the workbook differs] |
| TAX-7658FISHEL | 7658 Fishel | Semi-annual | Jan, Jun |
| TAX-401SUNBURST | 401 Sunburst | Semi-annual | Sep, Dec |
| TAX-55NEWPLANT | 55 New Plant | Annual | Sep |
| TAX-2203NORTHWOOD | 2203-2207 Northwood | Semi-annual | Sep, Dec |

For the CONFIRM cells, read the Master Workbook Monthly Checklist row every month until this table is corrected; do not skip the property because July is not the current month.

**Each month:** Verify 9050 Red Branch escrow is current. In tax due months, confirm payment processed and post QB expense entry. Flag any outstanding tax bill.

---

## MONTHLY CASH FLOW SUMMARY (Reference)

Read it live from *Master Excel Template → Monthly Checklist → Cash Flow Summary (rows 83–86)*: external payments made, external interest received, internal interest accrued, and the net. The figures are not kept here (public repo). If the workbook cannot be reached, use the same read order and label as the loan schedule above.

---

## EXECUTION SEQUENCE

When this skill is triggered, execute in this order:

### Step 1 — Determine what's due this month

```
Current month: [MONTH YEAR]
Quarterly month (Jan/Apr/Jul/Oct)?   [YES → include Cat 8 AMF; NO → Cat 8 accrual only]
Tax RowIDs due this month:           [from Cat 10 schedule]
January close?                       [YES → include REC-1099RENTS (Cat 5)]
Insurance renewal RowIDs this month: [from Cat 9 schedule]
Paid-off loans to skip:              [rows marked paid off in the loan schedule]
```

### Step 2 — Generate prioritized checklist
For each item due:
```
☐ [RowID] — [Item Name]
   System: [QB entity / PM platform / HubSpot / bank]
   Steps: [numbered sub-steps]
   Downstream if missed: [consequence]
   Est. time: [X min]
```
Execution order: Cat 1 → Cat 2 → Cat 3 → Cat 8 (quarterly fee, or the monthly accrual) → Cat 4 → Cat 5 → Cat 9 → Cat 10 → Cat 6 → Cat 7

### Step 3 — Check Notion for in-progress status
Query Notion Operations Hub (DB: 32b6ecd8) for last month's "Monthly Close" page. Identify any items NOT marked complete. Flag as "CARRIED FORWARD — INCOMPLETE FROM [PRIOR MONTH]" at top of this month's checklist.

### Step 4 — Track completion
As Gabriel confirms items complete, mark ✅ with timestamp. Flag any item incomplete by end of 1st business day.

### Step 5 — Post to Notion Operations Hub
Create **"Monthly Close — [MONTH YEAR]"** page in Notion Operations Hub (DB: 32b6ecd8) with:
- Carried-forward incomplete items from prior month
- Full checklist with all applicable items
- Cash flow reference summary
- Completion status: OPEN

---

## IF INVOKED AS A SCHEDULED TASK (no live registration as of 2026-07-09 — monthly-close-kickoff retired 2026-06-09)

1. Skip loans marked paid off in the loan schedule
2. Determine active categories this month (quarterly, semi-annual, annual gates)
3. Check Notion for prior month's incomplete items; carry forward
4. Generate full applicable checklist per execution sequence
5. Post checklist page to Notion Operations Hub (DB: 32b6ecd8)
6. Email summary to ggoldberg@oxfordra.net ONLY via Outlook (routing canon: no cc — the ora-am-brief Daily Brief is the sole cc-Eric exception and does not extend here)
   - Subject: "ORA Monthly Close Kickoff — [MONTH YEAR] — [N] items due"
   - Include: active category list, item count by category, Notion page link, carried-forward items

---

## OUTPUT FORMATS
- Checklist: Posted to Notion Operations Hub + inline in Cowork chat
- Journal entry workpapers: XLSX (use xlsx skill)
- Tenant notices: DOCX (use tenant-email or document-assembly skill)
- Summary report: Markdown in Cowork chat

## Changelog
(moved from description 2026-07-29 — Phase-4 description token-budget lint; trigger vocabulary unchanged)

- v2.7 (2026-12-31): Category 8 says which three months each payment closes and how the entry clears the monthly accruals actually booked, and Step 1 and the execution order now include the monthly accrual, which Category 8 already called for. Before, following it literally could book 5/3 of the fee. No governor constant changed.
- v2.6 (2026-12-24): The annual CAM reconciliation routes to the new `cam-reconciliation` skill; this skill named it without giving a procedure. No governor constant changed.
- **v2.5.1 (2026-12-22):** Rebuilt the seven flattened tables (Categories 4-10) as real tables from the same text. RowIDs checked against the Master Workbook Monthly Checklist. Three cells that do not match it are marked CONFIRM, not changed. No rule, threshold or constant changed.
- **v2.5 (2026-12-13):** Private loan data removed (public repo). Categories 1-3 and the cash-flow summary now read the Master Workbook first, then a private local copy, and never estimate. Counsel's name removed. RowIDs, checks, deadlines and governor constants unchanged.
- **v2.4 (2026-12-13, Gabriel-directed):** Added REC-ESCALATIONS, a monthly step that rolls passed rent-escalation dates forward in the Master and confirms the property manager billed each increase (catch-up billed where not). Origin: the ORA Portfolio Monitor found 7 suites with past escalation dates and apparently pre-increase rent. Checklist count 60 → 61. Not yet a Master Workbook Monthly Checklist row. No other rule, threshold or constant changed.
- **v2.3.4 (2026-12-13):** LLC names in two rows replaced with the property name (public repo). Row ids unchanged. No procedure, check, figure or governor constant changed.
- **v2.3.3 (2026-12-05):** Removed the four lender loan numbers from the borrower-payment table (public repo). Each row now reads "Loan # per Master Workbook"; match servicer statements to the loan number on the Master Workbook Monthly Checklist row. Servicer, property, payment and rate terms are unchanged.
- **v2.3.2 (2026-11-28):** Landed v2.3 and v2.3.1 into the repo from the runtime cache, where they existed only. Redacted for the public repo: a trust TIN, the preparer's name and email, the tenant and figures in the REC-1099RENTS origin note, and the payoff amount (all in the Master Workbook). No rule, threshold or constant changed.
- **v2.3.1 (2026-11-24):** Retired the balloon watch — loan paid in full (Master Workbook Monthly Checklist row 15); removed the balloon alert from Step 1, the Notion page and the kickoff email. No other rule changed.
- **v2.3 (2026-11-24):** Added REC-1099RENTS, an annual January-close tie-out of tenant 1099-MISC box 1 to booked rents plus remitted reimbursements (gap > USD 500 investigated; preparer grosses up netted pass-throughs). Mirrors the new Master Workbook Monthly Checklist row 39. Checklist count 59 → 60. No other rule, threshold or constant changed.
- **v2.2.1 (2026-11-14):** Wording only: dollar figures in the body now read "USD n" with no dollar sign before a digit, because a skill invoked with arguments has every dollar-digit sequence in its body replaced by an argument token (`tools/lint_skill_dollar_args.py`). No value, rule, threshold or constant changed.
- **v2.2 (2026-07-24):** fixed a balloon direction-trap — Oxford is the LENDER, not borrower; capped at WARNING, matches conditions.ts #217.
- **v2.1:** routing corrected to ggoldberg-only.
