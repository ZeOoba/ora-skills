---
name: "asset-business-plan"
description: "Use for an ORA owned-asset business plan or its quarterly review: asset plan, hold plan, plan vs actual, quarterly asset review, variance review, is [property] on plan. Not investor reporting (portfolio-reporting) or anomaly scans (exception-detection)."
---

# Asset Business Plan (v1.2)

One plan per owned asset, set once a year, then checked against actuals every quarter. ORA already has the pieces (rent roll snapshot, renewal pricing, capex plan, tenant risk, hold/sell engine); this skill holds them to one target per asset and reports the gap.

## Modes

- **PLAN**: build or refresh the plan for one asset, a list, or all. Default cadence: annually, at the November budget kickoff (annual-cycle), and after an acquisition closes.
- **REVIEW** (default when the user says "review", "variance" or "on plan"): compare the last closed quarter with the plan, asset by asset.
- **ROLLUP**: portfolio summary of the latest REVIEW. Reads the per-asset reviews; never recomputes them.

## Inputs (read, never rebuild)

| Need | Source | Rule |
|---|---|---|
| Rent, SF, occupancy, lease dates, escalations, base year, recovery, 1031 hold | `ora-rent-roll-snapshot` → `Data Accumulated\_current\RentRoll_Latest.json` | Compute age from `as_of` (45-day limit), never the stored `stale` flag, and apply the 8-day `generated_at` check. Respect `ownership`: ORA 100%, JV at Oxford's share, `Affiliate` excluded. |
| Tenant records, renewal status, market rent | Notion Tenant DB, data source `b12f4cfd-a995-4755-8341-6435ae8173b4` (Notion MCP) | Same scope filter as lease-renewal-pipeline (exclude Vacant stubs, ⛔/DUPLICATE, Row Retired). Rent mismatches vs the snapshot are reported, not fixed here (the weekly tenant record sync task owns corrections). |
| Renewal targets and floors | lease-renewal-pipeline `references/renewal_economics.py` | Each expiring suite gets ORA's opening and floor from the script, never a typed guess. |
| Tenant risk | tenant-intelligence Modules 1–2 | Score and renewal band per tenant at plan date and at each review. |
| Capex plan | capex-budgeting per-property schedule (`*_Capex-Plan_v##.xlsx`), capital-asset-register | Plan capex equals the capex-budgeting schedule. If none exists, the plan says so and routes to capex-budgeting; it does not invent a schedule. |
| Actual P&L | pm-portal-pnl-export merged files; the company-wide Master Workbook in Property Financials | State the latest month present. Loan figures in the Master Workbook are at Oxford's share. |
| Collections | The newest PM delinquency export in `Business\A.R. Reports\` covering the property | State the report date; over 45 days old is a named gap, not a figure. Used for the delinquency line only. |

Verify anything stated as current against its source of record before relying on it. Missing input = a named gap in the output, never a filled-in number.

## PLAN: what each asset plan holds

1. **Baseline** (as-of dates on every figure): in-place rent, occupancy, T-12 NOI, loss-to-lease (market rent from Notion vs in-place), WALT, delinquency, 1031 hold status.
2. **Hold thesis**: one or two sentences in Gabriel's words, if he gave them. Otherwise "thesis not stated", which is an open decision; never write one for him.
3. **Targets by quarter for the next four, plus the year**: occupancy %, rental revenue, NOI, capex spend (from capex-budgeting), renewals to sign (suite, expiry, opening, floor), vacancies to lease (suite, asking rent, downtime assumption), loss-to-lease closed.
4. **Leasing actions**: every suite expiring within 24 months, with its notice date, option terms and lease-source status (VERIFIED / SOURCE UNVERIFIED, per lease-renewal-pipeline).
5. **Risks**: tenants scoring Elevated or Critical; concentration (one tenant over 50% of the asset's in-place rent, the same line acquisition-underwriting uses for its single-tenant add-on); deferred capex items the capex plan does not fund.
6. **Triggers**: the measurable conditions that send the asset to disposition-analysis (hold/refi/1031/sell) or debt-management (maturity, rate reset). A 1031 replacement inside its hold window cannot carry a sell trigger before `hold_clear_date`.

Store: one row per asset per plan year in a Notion database "Asset Business Plans" under the Operations Hub (`32b6ecd8`). If it does not exist, create it on the first PLAN run with the fields above, and say so. Workbook: `AssetPlan_[Property][MMDDYYYY]v##.xlsx` in /outputs/ (one tab per asset for a portfolio run), ORA Institutional Style.

## REVIEW: quarterly variance

For each asset, for the last closed quarter and year to date:

| Line | Plan | Actual | Variance | Flag |
|---|---|---|---|---|

Lines: occupancy, rental revenue, recoveries, opex, NOI, capex, renewals signed vs floor, new leases vs asking, loss-to-lease, delinquency over 30 days.

Flags (**ratified by Gabriel in-turn 2026-12-14**; change only on his in-turn ruling, recorded in the Changelog):
- NOI below plan by more than 5% or USD 10,000 for the quarter, whichever is larger.
- Occupancy more than 5 points below plan.
- Capex more than 15% over the quarter's plan, or any unplanned item over USD 25,000.
- Any renewal signed below its floor: red, whatever its size.
- Delinquency over 30 days above one month's rent for any tenant.
- Any trigger from PLAN step 6 met: route the asset to the named skill.

Each flag carries a cause ("timing", "one-off", "structural" or "unknown"), sourced: a quarter's capex that slipped from Q2 to Q3 is timing, not an overrun. Say "unknown" rather than guess. Then one next action per flag, with an owner. Re-forecast the remaining quarters only when Gabriel asks; the plan stays the baseline for the year.

Output: a review tab in the plan workbook, Notion row update (status On plan / Watch / Off plan, as-of date), and a one-page summary: the off-plan assets first, then the watch list, then the count on plan.

**Tie-out before delivery.** Dispatch `report-tie-out-checker` with `model: opus` set explicitly, giving it the report path and as-of date. Fix every OFF line at its source; source or remove every UNTRACEABLE one. Plan targets and quarterly P&L actuals are not in the workbook, so tie those to the plan and the dated P&L exports yourself.

## Boundaries

- Draft and report only. No tenant communication: renewal letters go through lease-renewal-pipeline and document-assembly; tenant emails through tenant-email.
- Changes no governor constant (DSCR 1.25x, LTV 65% per property / 40% portfolio, hurdles). Disposition and refinancing decisions belong to disposition-analysis and debt-management.
- Investor-facing reporting is portfolio-reporting; it may cite this skill's REVIEW.
- Run the 16-point QC Gate on the workbook and summary before presenting.

## Scheduled run

A quarterly REVIEW task, registered only through register-scheduled-task on the target surface. Slot: the 20th of January, April, July and October, after monthly close and the PM P&L exports. Output goes to ggoldberg@oxfordra.net only. Slot ratified 2026-12-14. Before the first scheduled run, a PLAN pilot on one wholly-owned multi-tenant asset tests every input.

## Changelog

- v1.2 (2026-12-24): The delinquency line states its report date and age limit. Quarterly reviews get an independent tie-out. No governor constant changed.
- v1.1 (2026-12-14): Gabriel ratified the five REVIEW flags as drafted (NOI 5% or USD 10K, occupancy 5 points, capex 15% or USD 25K unplanned, renewal below floor, delinquency over 30 days above one month's rent) and the quarterly slot, with a single-asset PLAN pilot first. Concentration uses the acquisition-underwriting >50% single-tenant line (the draft 20% threshold is dropped); file and folder names generalised for the public repo.
- v1.0 (2026-12-14): Initial version. Origin: a directory-plugin comparison found no ORA skill that sets a per-asset plan and checks actuals against it.
