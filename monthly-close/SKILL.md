---
name: "monthly-close"
description: 'Use when the user mentions: monthly close, month-end, monthly checklist, payment dashboard, QB journal entries, bank reconciliation, lender payments, borrower payments, asset management fees, CAM reconciliation, month-end close, 1st of the month, internal lender receipts, HubSpot month-end updates, tenant communication, insurance or taxes for the month — the Oxford Realty Advisors monthly accounting and operations close.'
---

# Monthly Close (v2.4)

You are executing the Oxford Realty Advisors monthly close process. This skill encodes the complete 61-item Monthly Checklist from the Master Excel Template (Monthly Checklist sheet), covering 10 categories with servicers, counterparties, payment amounts, and property-level schedules.

---

## MONTHLY CLOSE OVERVIEW

**Frequency:** Monthly (all items due on the 1st unless otherwise noted) **Quarterly items:** Asset Management Fees — January, April, July, October only **Semi-annual items:** Most property taxes — see Tax schedule below **Annual items:** See Tax schedule below **Systems involved:** QuickBooks Desktop (\~20 LLC entities), Rent Manager (Columbus/KC/Toledo), Yardi CRC (2 MD properties), Yardi standalone (1 property), AppFolio (Northwood/MD) **RowID scheme:** Each checklist row has a stable RowID (columns S–T in the workbook) for Notion/query references.

**Balloon watch: RETIRED.** Restoration Church Trust (Oxford was the lender) was PAID IN FULL on 11/16/2026 (payoff per Master Workbook Monthly Checklist row 15). No active balloon watch; do not flag it.

---

## CATEGORY 1 — EXTERNAL BORROWER PAYMENTS (5 items)

### Oxford IS the borrower — We Make These Payments

RowIDPropertyCounterparty / ServicerTypeMonthly PmtNotesEXT-BOR-3540FIFTH3540 E. Fifth AvePark National Bank — Loan # per Master WorkbookAmortizing USD 16,304.466.04% → 6.5% yr 6; due 1stEXT-BOR-9050REDBRANCH9050 Red Branch RdNorthMarq Capital (Symetra) — Loan # per Master WorkbookAmortizing USD 12,189.114.25%; 50% share; due 1stEXT-BOR-29000INFO29000 Information LaneSymetra Life Insurance — Loan # per Master WorkbookAmortizing USD 17,362.065.60%; balloon; due 1stEXT-BOR-BANWICKBanwick / MorrisonSymetra Life Insurance — Loan # per Master WorkbookAmortizing USD 22,919.275.52%; first payment 5/1/2026; due 1stEXT-BOR-3883OXFORD3883 from Oxford (50%)Oxford Capital / LAST NonInt Only USD 1,955.256.00%; USD 20K/yr principal; 50% share; due 1st

**Aggregate external monthly outflow: \~USD 70,730**

**Verification:** Pull bank statement for each entity; confirm auto-pay or wire executed; confirm QB posting matches amortization schedule. Flag any payment not confirmed within 2 business days of the 1st.

---

## CATEGORY 2 — EXTERNAL LENDER RECEIPTS (3 items)

### Oxford IS the lender — We Receive These Payments (Cash Basis)

RowIDBorrowerCounterpartyTypeMonthly PmtNotesEXT-LEN-1100RARIG1100 Rarig (Fenton)1100 Rarig Ave, LLCInt Only USD 2,812.18Oxford Capital servicer; 6.00%; demand loan; USD 45K/yr principal assumed; 50% shareEXT-LEN-RESTORATIONRestoration Church TrustRestoration Church TrustPAID OFF 11/16/2026 (payoff per Master Workbook) — no further receiptsEXT-LEN-485WALNUT485 S. Walnut St.610 Northampton St. LLCInt Only USD 1,365.00Oxford Capital Partners servicer; 6.50%; IO balloon; Slatington PA; matures Jul-28

**Aggregate external monthly inflow: \~USD 12,534**

**Verification:** Confirm receipt by the 5th. Post to QB entity. Flag any payment &gt;5 days late for Gabriel review. EXT-LEN-RESTORATION is paid off — confirm once that the final receipt is posted and the loan is closed in QB and the Loan Index, then skip it.

---

## CATEGORY 3 — INTERNAL LENDER RECEIPTS (3 items)

### Oxford IS the lender — Accrual Basis (Intercompany)

RowIDLoanBorrowing EntityTypeMonthly AccrualNotesINT-LEN-MUIRKIRKMuirkirk → EG(Oxford)EG(Oxford) / LASTNONInt Only USD 1,569.284.088%; balance \~USD 504K; interest settled monthly; due 1stINT-LEN-2203EGFLLC2203 FROM EGFLLC2203 Property LLCInt Only USD 13,523.20Oxford/EGFLLC servicer; 6.00%; 2203 borrows from EGFLLC; balance \~USD 2.73MINT-LEN-EGFLLCEGFLLC FROM OXFORDEG Florida LLCInt Only USD 125.23Oxford Capital servicer; 4.00%; balance \~USD 187K; demand loan

**Aggregate internal monthly accrual: \~USD 15,218**

**Verification:** Post accrual JEs in QB for each intercompany loan. Confirm intercompany eliminations are set up. Match ending balances to loan schedule.

---

## CATEGORY 4 — QB MONTH-END JOURNAL ENTRIES (13 entities)

### One JE per property entity, due the 1st

RowIDProperty EntityQB-3540FIFTH3540 E 5th AveQB-3034WESTERVILLE3034 WestervilleQB-3883LIVINGSTON3883 LivingstonQB-FVCFVCQB-1100RARIG1100 RarigQB-29000INFO29000 Info LaneQB-9620STATE3509620 State 350QB-9050REDBRANCH9050 Red Branch RdQB-1900BROADWAY1900 N BroadwayQB-7658FISHEL7658 FishelQB-401SUNBURST401 SunburstQB-55NEWPLANT55 New PlantQB-2203NORTHWOOD2203-2207 Northwood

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

RowIDItemNotesREC-OXFORDOxford Solar (South Club)Compare solar generation report to QB revenue posted for the Oxford entity; flag if generation &gt;15% below prior year same monthREC-1851SOUTHCLUB1851 South Club SolarSame process; separate entity; verify against utility statement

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

---

## CATEGORY 6 — HUBSPOT (2 items)

RowIDItemNotesHUB-ESCALATIONSEscalation queue reviewPull all open HubSpot tickets; close resolved, escalate overdue; flag any ticket open &gt;30 daysHUB-LEASEENDLease end date pipeline updateMove leases past 180-day mark to "Approaching"; verify renewal status; flag any tenant at Month-to-Month &gt;60 days

**Process:** Use HubSpot MCP (`search_crm_objects`) to pull all open deals in the Tenant Renewal Pipeline. Identify tenants with lease expiring within 180 days not yet in pipeline and add them.

---

## CATEGORY 7 — TENANT COMMUNICATION (2 items)

RowIDItemNotesTC-LEASERENEWALSLease RenewalsDraft renewal offers for leases expiring in 90–180 days (use lease-renewal-pipeline or document-assembly skill)TC-DELINQUENCYDelinquency EmailsRun AR aging from each PM platform; cross-reference with HubSpot; draft notices per escalation ladder

**Delinquency Escalation Ladder:**

- Day 3 past due: Friendly reminder (tenant-email or document-assembly skill)
- Day 10 past due: Formal notice with late fee calculation
- Day 30 past due: Demand letter with cure period per lease
- Day 45+ past due: Attorney referral packet (Philip Collins)

---

## CATEGORY 8 — ASSET MANAGEMENT FEES (3 items — QUARTERLY: Jan / Apr / Jul / Oct only)

RowIDEntityNotesAMF-MUIRKIRKMuirkirk PropertiesPer management agreement; post QB JE from Oxford Capital → property entityAMF-EGFLLCEGFLLCPer management agreement; verify intercompany eliminationsAMF-FVCFVCPer management agreement

**Non-quarterly months:** Accrue 1/3 of quarterly fee each month so quarterly close is clean.

---

## CATEGORY 9 — INSURANCE (13 properties)

### Track monthly; flag renewal months for advance renewal action (initiate 60 days prior)

RowIDPropertyRenewal MonthINS-3540FIFTH3540 E 5th AveJanuaryINS-3034WESTERVILLE3034 WestervilleSeptemberINS-3883LIVINGSTON3883 LivingstonJuneINS-FVCFVCFebruaryINS-1100RARIG1100 RarigMarchINS-29000INFO29000 Info LaneDecemberINS-9620STATE3509620 State 350OctoberINS-9050REDBRANCH9050 Red Branch RdMonthly escrow — verify each monthINS-1900BROADWAY1900 N BroadwayAugustINS-7658FISHEL7658 FishelMarchINS-401SUNBURST401 SunburstNo renewal month on record — monitorINS-55NEWPLANT55 New PlantJanuaryINS-2203NORTHWOOD2203-2207 NorthwoodOctober

**Each month:** Confirm coverage is current for all properties. In renewal months, initiate renewal 60 days in advance; confirm binder received before expiration.

---

## CATEGORY 10 — TAXES (13 properties)

RowIDPropertyFrequencyDue MonthsTAX-3540FIFTH3540 E 5th AveSemi-annualJan, JunTAX-3034WESTERVILLE3034 WestervilleSemi-annualJan, JunTAX-3883LIVINGSTON3883 LivingstonSemi-annualJan, JunTAX-FVCFVCSemi-annualJan, JunTAX-1100RARIG1100 RarigSemi-annualJan, JunTAX-29000INFO29000 Info LaneSemi-annualSep, DecTAX-9620STATE3509620 State 350AnnualDecTAX-9050REDBRANCH9050 Red Branch RdMonthly (escrowed)Every monthTAX-1900BROADWAY1900 N BroadwayAnnualJulTAX-7658FISHEL7658 FishelSemi-annualJan, JunTAX-401SUNBURST401 SunburstSemi-annualSep, DecTAX-55NEWPLANT55 New PlantAnnualSepTAX-2203NORTHWOOD2203-2207 NorthwoodSemi-annualSep, Dec

**Each month:** Verify 9050 Red Branch escrow is current. In tax due months, confirm payment processed and post QB expense entry. Flag any outstanding tax bill.

---

## MONTHLY CASH FLOW SUMMARY (Reference)

LineAverage/MonthExternal payments we make (borrower)\~USD 70,730External interest we receive (lender)\~USD 10,291Internal interest we receive (accrual)\~USD 15,218**Net (all receive − all pay)\~(USD 45,221) net outflow before rental income**

*Source: Master Excel Template → Monthly Checklist → Cash Flow Summary (rows 83–86)*

---

## EXECUTION SEQUENCE

When this skill is triggered, execute in this order:

### Step 1 — Determine what's due this month

```
Current month: [MONTH YEAR]
Quarterly month (Jan/Apr/Jul/Oct)?   [YES → include Cat 8 AMF]
Tax RowIDs due this month:           [from Cat 10 schedule]
January close?                       [YES → include REC-1099RENTS (Cat 5)]
Insurance renewal RowIDs this month: [from Cat 9 schedule]
Paid-off loans to skip:              [EXT-LEN-RESTORATION (paid 11/16/2026)]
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
Execution order: Cat 1 → Cat 2 → Cat 3 → Cat 8 (if quarterly) → Cat 4 → Cat 5 → Cat 9 → Cat 10 → Cat 6 → Cat 7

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

1. Skip paid-off loans (Restoration Church Trust, paid 11/16/2026)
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

- **v2.4 (2026-12-13, Gabriel-directed):** Added REC-ESCALATIONS, a monthly step that rolls passed rent-escalation dates forward in the Master and confirms the property manager billed each increase (catch-up billed where not). Origin: the ORA Portfolio Monitor found 7 suites with past escalation dates and apparently pre-increase rent. Checklist count 60 → 61. Not yet a Master Workbook Monthly Checklist row. No other rule, threshold or constant changed.

- **v2.3.3 (2026-12-05):** Removed the four lender loan numbers from the borrower-payment table (public repo). Each row now reads "Loan # per Master Workbook"; match servicer statements to the loan number on the Master Workbook Monthly Checklist row. Servicer, property, payment and rate terms are unchanged.
- **v2.3.2 (2026-11-28):** Landed v2.3 and v2.3.1 into the repo from the runtime cache, where they existed only. Redacted for the public repo: a trust TIN, the preparer's name and email, the tenant and figures in the REC-1099RENTS origin note, and the payoff amount (all in the Master Workbook). No rule, threshold or constant changed.
- **v2.3.1 (2026-11-24):** Retired the Restoration Church Trust balloon watch — loan paid in full 11/16/2026 (Master Workbook Monthly Checklist row 15); removed the balloon alert from Step 1, the Notion page and the kickoff email. No other rule changed.
- **v2.3 (2026-11-24):** Added REC-1099RENTS, an annual January-close tie-out of tenant 1099-MISC box 1 to booked rents plus remitted reimbursements (gap > USD 500 investigated; preparer grosses up netted pass-throughs). Mirrors the new Master Workbook Monthly Checklist row 39. Checklist count 59 → 60. No other rule, threshold or constant changed.
- **v2.2.1 (2026-11-14):** Wording only: dollar figures in the body now read "USD n" with no dollar sign before a digit, because a skill invoked with arguments has every dollar-digit sequence in its body replaced by an argument token (`tools/lint_skill_dollar_args.py`). No value, rule, threshold or constant changed.
- **v2.2 (2026-07-24):** fixed Restoration Church Trust balloon direction-trap — Oxford is the LENDER, not borrower; capped at WARNING, matches conditions.ts #217.
- **v2.1:** routing corrected to ggoldberg-only.