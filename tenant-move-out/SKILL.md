---
name: tenant-move-out
description: "Use when an ORA tenant is leaving: notice, surrender terms, move-out inspection, deposit accounting, turn scope and relisting in one tracked process. Triggers: tenant moving out, notice to vacate, move-out inspection, return the deposit, turn the suite. Is a unit available: vacancy-status-gate."
---

# Tenant Move-Out (v1.0)

Runs one departure from notice to relisted suite. Drafts only: no notice, deposit payment or listing goes out without Gabriel.

**Not for:** evictions, lockouts or abandoned property. Those go to counsel. A tenant who may still renew goes to `lease-renewal-pipeline` first.

## Procedure
1. **Open the file.** From the executed lease and amendments, record with section numbers: expiration, notice given and whether it was valid, holdover rent, surrender condition, alterations the tenant must remove, deposit amount, the deposit return period and forwarding address terms. If the lease has no return period, mark it OPEN and ask counsel for the state rule. Do not state one from memory.
2. **Money still owed.** Take open rent and charges from the property manager's ledger, with its date. CAM for the final year is an estimate until `cam-reconciliation` runs; say how the lease treats it.
3. **Before move-out (30 to 60 days when notice allows).** Draft a letter through `document-assembly` or an email through `tenant-email`: surrender obligations, walkthrough date, keys, utility transfer, insurance through the last day.
4. **Inspection.** Produce a checklist: dock doors and levelers, overhead doors, HVAC (with service records), floor and slab, lighting, restrooms, office finish, racking anchors, roof penetrations, signage, yard, and any stained or stored chemicals. Each finding needs a dated photo and one label: normal wear, tenant damage, landlord item, or unclear. Compare with move-in photos if they exist; if none exist, say so, because that weakens any charge. Possible contamination stops the process and goes to Gabriel.
5. **Possession.** Record the date all keys were returned and the space was empty, with evidence. The lease end date alone is not possession.
6. **Deposit accounting.** Run `python scripts/deposit_accounting.py input.json`; the fields are shown in `tests/test_deposit_accounting.py`. A charge counts only with a lease section and evidence, and a condition charge only if it is beyond normal wear. On HOLD, resolve each item. Draft the itemized statement with the return deadline at the top. Gabriel approves; the property manager pays.
7. **Turn scope.** Split the work into tenant-charged, landlord make-ready and optional upgrades. Quotes go through `quote-intake`, and two or more for one scope through `capital-bid-comparison`.
8. **Relist.** Run `vacancy-status-gate`. Only a CLEAR result goes to the `vacancy-listing-packager` agent (`model: opus` set explicitly).
9. **Close.** List the record updates for Gabriel to approve: rent roll, Notion Tenant Database, HubSpot, insurance certificates, utilities.

## Output
One status table (step, owner, due date, done, evidence) with the deposit deadline first, plus the drafts for the current step. Keep the file in the property folder, never in this repo.

## Changelog
- v1.0 (2026-12-24): First version. No governor constant changed.
