---
name: portfolio-reporting
description: "Use for ORA portfolio-level and investor-ready reporting across all properties and markets: portfolio, quarterly, annual or investor report, KPI or management report, board presentation, portfolio PowerPoint, consolidated portfolio view."
---

# Portfolio Reporting — Oxford Realty Advisors (v1.2.3)

## BODY TRIGGERS

Full trigger and routing text moved from the frontmatter description to keep the skill listing within its size budget:

Use when the user mentions: portfolio report, quarterly report, annual report, investor report, portfolio summary, portfolio overview, portfolio performance, KPI report, management report, board presentation, portfolio PowerPoint, or any request to produce a summary of portfolio performance across all properties and markets — Oxford Realty Advisors portfolio-level reporting and investor-ready output generation. Also trigger when the user asks for a consolidated view of the entire Oxford portfolio.

## MODULE 1: REPORT TYPES

### Monthly Operating Report
**Audience:** Internal (Gabriel, Eric)
**Format:** XLSX workbook (use xlsx skill)
**Frequency:** 1st business day of month, covering prior month
**Contents:**
- Per-property NOI summary: GPR → vacancy loss → EGI → OpEx → NOI. Month and YTD actuals come from the P&L exports (Module 2). A line the export does not carry (often GPR or vacancy loss) is `[DATA GAP]`, never derived
- Variance to budget (month and YTD), against the `annual-cycle` FY Operating Budget file for that year. No budget file on record: `[DATA GAP: no budget]`, and no variance is shown
- Occupancy changes: move-ins, move-outs, new leases, renewals
- Collections summary: collected % of scheduled rent, AR aging snapshot
- CapEx activity: projects completed, spend vs. budget, projects in progress
- Tenant event log: defaults, renewals, notices received/sent
- Portfolio-level rollup row at bottom of every tab

### Quarterly Portfolio Review
**Audience:** Internal IC review; structured to be LP-ready if needed
**Format:** PPTX presentation (read and use pptx skill)
**Frequency:** January, April, July, October
**Contents:**
- Executive summary: portfolio KPIs vs. prior quarter
- Market-by-market performance table (Columbus, MD, KC, Indy)
- Acquisition pipeline update: deals under LOI, under PSA, closed in quarter
- Debt summary: total outstanding, weighted average rate, upcoming maturities
- CapEx forecast: planned major expenditures next 2 quarters
- Lease expiration calendar: next 12 months
- Key risks and mitigations

### Annual Report
**Audience:** Internal board-level; structured for future capital partner review
**Format:** DOCX report (use docx skill) + abbreviated PPTX deck
**Frequency:** February (covering prior calendar year)
**Relationship to annual-cycle:** the LP-facing derivative of `annual-cycle`'s Year-In-Review (the `ora-year-end-review` scheduled task), not a second year-end review.
**Contents:**
- Year-in-review narrative: acquisitions, dispositions, major operational events
- Full-year financial summary: revenue, NOI, NOI margin, DSCR
- Year-over-year property comparison table
- Portfolio valuation update (income approach: NOI ÷ market cap rate by submarket)
- Debt portfolio summary: all loans, rates, maturities, LTV
- Strategic outlook: target markets, acquisition criteria, AUM trajectory

### Ad-Hoc Snapshot
**Audience:** Broker meetings, lender conversations, partner discussions
**Format:** Inline markdown or HTML artifact (2 minutes to produce)
**Contents:**
- Total AUM, SF, property count, market count
- Occupancy rate, WALT, collections rate
- Current acquisition pipeline (deal count and aggregate size)
- One-sentence Oxford narrative

---

## MODULE 2: DATA SOURCES

Pull data from these sources in priority order:

| Data Type | Primary Source | Fallback |
|-----------|---------------|---------|
| Current annualized NOI by property | Live ORA Master Workbook, `Property NOI` tab. Income is annualized contract rent from the rent roll (not EGI), expenses are net of recoveries where fed by the TTM dataset and typed in otherwise; income, expenses and NOI are at **Oxford share**, SF is at 100%. Leave any non-investment property out of both the NOI and SF totals, and say so | Notion Property Financials DB with its last-updated date stated. (`ora-rent-roll-snapshot` carries no NOI) |
| Month, YTD, T-12 and full-year actuals: revenue, EGI, expenses, NOI | Dated P&L exports in the folder named in `annual-cycle` → Annual Budget Assembly step 1, under its 60-day STALE label. State cash or accrual and the share basis; check JV files | `[DATA GAP]` for a missing property or month. Never use the annualized `Property NOI` tab as an actual |
| Occupancy, SF, rent roll, lease terms, lease expirations | Live ORA Master Workbook, `Master Tenant Rent Roll` tab, at **100%** | `ora-rent-roll-snapshot` (recompute the age from `as_of` today; the stored flag is frozen at export), then the Notion Tenant Database with its last-updated date stated, then a dated Gabriel-provided rent roll |
| Renewal status and pipeline stage | Notion Tenant Database views, with their last-updated date stated | Manual input |
| Active deals, pipeline value | Notion Acquisition Pipeline Tracker | Gabriel-provided deal summary |
| Debt balances, rates, maturities | Live ORA Master Workbook, `External Loans Summary` sheet | Notion Loan Portfolio Tracker (V2), with its last-refreshed date stated and labeled STALE when more than 7 days behind the workbook |
| Portfolio AUM, LTV | Live ORA Master Workbook (SharePoint, per Notion pointer page `3706ecd8-9e59-813a-b4c7-ecbc2c213fa8`), then the Notion Portfolio Intelligence Dashboard (`3396ecd8-9e59-819c-a598-e55dc5581504`), labeled STALE when it is more than 7 days behind the workbook | Gabriel-provided estimate |
| Market cap rates | Memory context + web search (recent comps) | Gabriel-provided estimate |

**Share basis.** Both sides of every ratio use one basis, 100% or Oxford share, and the report states which. Convert with the property's `Own%` in the `Property NOI` tab; never divide an Oxford-share amount by 100% SF. Ownership follows `ora-rent-roll-snapshot` → Fields: `Affiliate` rows stay out of ORA totals, and JV rows are included and labeled, at 100% or at Oxford share like the rest of that figure. Take portfolio SF from the rent roll, not from the `Property NOI` total row, which can include a non-investment property.

Before pulling data, check when each source was last updated. For a source that copies the Master Workbook (the Portfolio Intelligence Dashboard, the Loan Portfolio Tracker), STALE means it lags the live workbook by more than 7 days, never the age of the workbook itself. P&L exports use the 60-day label in the table above. For any other source that does not copy the workbook (the Property Financials DB, the Tenant Database, memory context, market cap rates), STALE means it was last updated more than 30 days ago. Flag a STALE source to Gabriel and label every figure taken from it STALE; never present it as current (firm freshness canon).

---

## MODULE 3: PORTFOLIO-LEVEL METRICS (always include)

Calculate and present all of the following in every report regardless of type:

| Metric | Definition | Calculation |
|--------|-----------|-------------|
| Total AUM | Estimated market value of entire portfolio | Read the live Master Workbook's `00_Home` Portfolio Value, the same source as Module 2's AUM/LTV row. The NOI ÷ submarket cap rate build in Module 5 is the annual valuation update, not this metric |
| Total SF | Gross rentable area owned | Sum of all property GRAs |
| Portfolio occupancy | Occupied SF ÷ total SF (by SF, not by unit count) | Occupied SF / Total SF |
| WALT | Weighted average lease term remaining | Σ (remaining term × occupied SF) / total occupied SF |
| Portfolio NOI | Total net operating income | Sum of all property NOIs (trailing 12 months from the P&L exports, or annualized current from the `Property NOI` tab; say which, and the share basis) |
| NOI margin | NOI ÷ Effective Gross Income | NOI / EGI, both from the P&L exports, same period and share basis |
| Total debt outstanding | Sum of all outstanding loan balances | Read the `External Loans Summary` borrower total in the live Master Workbook (Module 2 debt row; Loan Portfolio Tracker only as its fallback) |
| Portfolio LTV | Total debt ÷ Total AUM | Read the `00_Home` "Portfolio LTV" cell: the GROSS-external definition (external borrower total ÷ Portfolio Value) per `ora-master-workbook-ingest` T3. Never substitute `External Loans Summary`'s own NET-external "Portfolio LTV" cell, and label which one is quoted |
| Weighted avg cost of debt | Weighted average interest rate across all loans | Σ (balance × rate) / total balance |
| Collections rate | Collected rent ÷ scheduled rent | Collected / Scheduled (trailing 3 months) |
| Revenue per SF | Annualized EGI ÷ total SF | Annualized EGI / Total SF, EGI from the P&L exports, both at one share basis. With no EGI on file, show contract rent per SF under that name instead |
| Property count | Number of distinct properties owned | Count of active entities with properties |
| Tenant count | Number of active leases | Count from the Module 2 rent roll source |
| Market count | Number of distinct metro markets | Count of unique market tags |

---

## MODULE 4: FORMATTING STANDARDS

### XLSX Reports
- One tab per property + one "Portfolio Summary" tab as first sheet
- Oxford Navy (#1B2A4A) header row, Oxford Gold (#C9A96E) subheader rows
- IBM Plex Mono for all numeric cells
- Conditional formatting: green for positive variance, red for negative
- Locked header rows; print area set to A1:[last populated column]

### PPTX Reports
- Read pptx SKILL.md before generating any presentation
- Use Oxford design tokens: Navy #1B2A4A, Gold #C9A96E, Parchment #F5F3EF
- EB Garamond for display headings, DM Sans for body text
- Max 6 bullet points per slide; data-dense charts preferred over text

### DOCX Reports
- Read docx SKILL.md before generating any document
- Institutional-grade formatting: table of contents, section headers, page numbers
- All financial tables formatted consistently with 2 decimal places for $/SF, 1 decimal place for %
- No color gradients; Oxford Navy/Gold/Parchment only

---

## MODULE 5: ANNUAL VALUATION METHODOLOGY

For portfolio valuation updates:

**Income Approach (primary method):**
- Stabilized NOI = In-place NOI adjusted for known lease changes in next 12 months
- Market cap rate by submarket (pull from memory or web search):
  - Columbus OH shallow-bay: [search for current market cap rate]
  - MD/DC industrial: [search for current market cap rate]
  - Kansas City MO: [search for current market cap rate]
  - Indianapolis IN: [search for current market cap rate]
- Property value = Stabilized NOI ÷ Market cap rate
- Portfolio value = Sum of all property values

**Replacement Cost Check (secondary validation):**
- Replacement cost per SF: each market's current LOW as `acquisition-underwriting` supplies it at run time (its Replacement Cost Table section). If it is not available, omit this check and say so. Never put the table's figures in an investor-facing report
- If income approach value < replacement cost, flag as below-replacement-cost confirmation

**Discount to Replacement Cost:**
- Calculate: (Replacement cost per SF − Income approach value per SF) ÷ Replacement cost per SF
- Report as "acquisition premium/discount to replacement cost" for each property

---

## CLOSING STEP: TIE-OUT (every report type, before it is presented or sent)

1. Save an inline ad-hoc report to a file first; the checker reads a file. Dispatch the `report-tie-out-checker` agent with an explicit `model: "opus"` (never lower, never omitted). Give it the report path and its as-of date, not your own conclusions. It re-derives each figure from the live Master Workbook.
2. Fix every OFF line at its source and re-run the checker on the corrected report. An OFF it attributes to definition or timing is disclosed with that reason instead.
3. Disclose every UNTRACEABLE line in the report, with its source and date.
4. If the checker cannot run (agent not available on this surface, or workbook unreadable), mark the report "NOT TIED OUT" and tell Gabriel why; never present it as verified.

---

## TRIGGER PHRASES
Activate this skill when Gabriel says:
"portfolio report", "quarterly review", "annual report", "how is the portfolio performing", "portfolio summary", "portfolio snapshot", "KPI report", "investor report", "how many properties", "what's our AUM", "occupancy rate", "WALT", "portfolio NOI", "portfolio LTV", "management report", "board deck", "portfolio presentation"

## Changelog
(moved from description 2026-07-29 — Phase-4 description token-budget lint; trigger vocabulary unchanged)

- v1.2.3 (2026-12-24): Replacement cost comes from the private per-market table, not one fixed range. Rent roll age is recomputed, not read from the stored flag. No governor constant changed.
- **v1.2.2 (2026-12-22):** Annualized NOI, occupancy, rent roll and lease dates now read named Master Workbook tabs first, then `ora-rent-roll-snapshot` (rent roll only), then Notion with its date. Month, YTD and T-12 actuals read the dated P&L exports; missing lines are data gaps. Every ratio uses one share basis. Added a closing tie-out step that dispatches `report-tie-out-checker`. No metric definition, scored or governor constant changed.
- **v1.2.1 (2026-11-14):** Wording only: dollar figures in the body now read "USD n" with no dollar sign before a digit, because a skill invoked with arguments has every dollar-digit sequence in its body replaced by an argument token (`tools/lint_skill_dollar_args.py`). No value, rule, threshold or constant changed.
- **v1.2 (2026-11-05):** source-of-record order. Portfolio AUM and LTV came from memory context plus manual input. They now come from the live Master Workbook first, then the Notion Portfolio Intelligence Dashboard, labeled STALE when more than 7 days behind (firm read-order and freshness canon). The source-freshness flag moved from 30 days to 7 to match that canon. The February Annual Report is now described as the LP-facing derivative of annual-cycle's Year-In-Review (ora-year-end-review), not a second year-end review. Review corrections applied the same day: STALE is one test (lag behind the live Master Workbook of more than 7 days, never the workbook's own age); Module 3 AUM, total debt and LTV read the same workbook cells as Module 2 (`00_Home` Portfolio Value, the `External Loans Summary` borrower total, and the `00_Home` gross-external LTV per ora-master-workbook-ingest T3); debt is workbook-first, with the Loan Portfolio Tracker as a dated fallback. Round-2 review correction: sources that do not copy the workbook (Tenant Database, memory, market cap rates) keep the prior 30-day age limit alongside the 7-day workbook-lag test. No scored or governor constant changed.
- **v1.1 (2026-07-15):** LOW fix, ora-skill-text-audit — Parchment token corrected #F5F0E8 -> #F5F3EF to match ORA Institutional Style Guide v1.0+.
