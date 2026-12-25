---
name: cam-reconciliation
description: "Use for the annual CAM and operating-expense reconciliation of an ORA property: expense pool, tenant shares, base years, caps, true-ups and draft tenant statements. Triggers: CAM rec, CAM true-up, reconcile operating expenses, year-end CAM statements. Monthly close items go to monthly-close."
---

# CAM Reconciliation (v1.0.1)

Turns a year of property expenses into one draft statement per tenant, each traceable to a lease section and a ledger line. Draft only: Gabriel approves, and the property manager bills.

**Not for:** the monthly billing gap check (`ora-recovery-billing-monthly` task), abstracting leases (`lease-abstraction-pipeline`), or disputing a CAM bill ORA receives as a tenant (`legal-intelligence`).

## When it can run
The year's books must be closed: full-year P&L in hand, tax bills and insurance premiums final. If a month is missing, stop and name it. Do not annualize a partial year into a tenant statement.

## Sources
| Fact | Source | Rule |
|---|---|---|
| Recovery structure, share, base year, cap, exclusions | The executed lease and every amendment | Cite the section. The newest `*_ExpenseRecovery_Audit_v*.xlsx` in `Claude_Workspace\02_Outputs` says where to look; it is not the authority |
| Year's expenses | `Business\Property Financials` P&L plus the general ledger detail | One row per GL line, with its source |
| Estimates billed | Property manager's tenant ledger | Amounts charged to the tenant, whether or not paid (unpaid ones are already on the ledger, and using cash received would bill them twice), as CAM, tax and insurance estimates for that year only. Never derive it from the lease |
| Rentable SF of the building | The lease's own definition | Vacant space stays in the denominator |

## Procedure
1. **Pool.** Classify each ledger line as taxes, insurance, maintenance, utilities, management, capital or other, and mark it recoverable or not. Leave out debt service, leasing costs, one tenant's own repairs, amounts insurance or another tenant repaid, and anything every lease excludes. A capital line needs the lease section that allows it and any amortization it requires.
2. **Lease terms.** For each tenant in place during the year, including those who left, record structure, share, dates, categories, base year and cap from the lease. Dispatch `lease-abstract-verifier` with `model: opus` set explicitly on those fields before relying on them.
3. **Terms the script does not compute.** Gross-up to an occupancy level, cumulative or controllable-only caps, a management fee as a percentage of revenue, and fiscal years that are not calendar years. Work these out in a workbook with the lease language beside them and flag them for Gabriel. The pool is shared, so enter one tenant's exclusion or gross-up only in that tenant's `pool_adjustments`, with its lease section. For a base-year lease, put the base-year amount on the same basis. Never apply a gross-up the lease does not state.
4. **Compute.** Write the input JSON in the property's working folder, never in this repo, and run `python scripts/cam_recon.py input.json`. The fields are shown in `tests/test_cam_recon.py`. Write each suite exactly as the rent roll does, the same way for every tenant. Exit 1 means at least one tenant was refused; exit 2 means the property input is wrong (a lease outside the year, a tenant with no SF, overlapping leases on a suite, leased SF above the building, an unknown field). Resolve each from the lease. A cap that ends mid-year is refused: ask Gabriel how the lease applies it. Never replace a missing term with zero.
5. **Reasonableness.** Compare each category with the prior year and explain any change over 10%. Resolve every warning the script prints.
6. **Draft statements.** One per tenant: pool by category, share, formula, estimates billed, balance or credit, lease section, and the audit-right and payment terms the lease gives. Check the lease for a delivery deadline and any waiver for late statements; list tenants whose deadline has passed separately.
7. **Independent check.** Dispatch `cam-statement-checker` with `model: opus` set explicitly. Give it the statements, leases, ledger and P&L paths, not your workings. Fix every OFF line and re-run it. Without its PASS, or if the agent is not installed on this surface, label every statement UNVERIFIED DRAFT.
8. **Hand over.** Statements, the input and output JSON, and one summary table (tenant, owed, billed, balance, refused, late). Credits owed to tenants come first. Cover emails go through `tenant-email`, signed as the property LLC.

## Rules
- The lease beats the rent roll, the abstract and past practice. If past billing differs from the lease, report it; do not carry it forward.
- Never bill, credit, email a tenant or post to a ledger.
- No tenant names, balances or statements in this repo.

## Changelog
- v1.0.1 (2026-12-24): "1-A" and "1A" are treated as one suite; "1-2" and "12" stay separate. No governor constant changed.
- v1.0 (2026-12-24): First version. Math follows the property app's `server/lib/cam.ts` (stated share first, increase-only base years, annual cap last, refusal on a missing term); its differences are listed in the script's docstring. No governor constant changed.
