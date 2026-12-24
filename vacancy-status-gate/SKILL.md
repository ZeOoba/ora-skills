---
name: vacancy-status-gate
description: "Use before any ORA unit is described as available, vacant or quoted to a prospect: reconcile rent roll, lease expiry, AR ledger and Notion tenant record."
---

# Vacancy Status Gate (v1.2)

No 'Available' claim goes to a prospect, broker or listing until these sources agree.

## Procedure
1. Read the live ORA Master Workbook rent roll first (source of record; a mirror more than 7 days behind is stale). Fall back to the newest property rent roll file and state its date.
2. For each unit: tenant of record, lease end, rent, move-in.
3. Check the lease file for the real expiry, holdover, renewal or termination language.
4. Check the newest property manager delinquency export in `Business\A.R. Reports\` that covers this property, and state its report date. If the newest one is more than 45 days old, or none covers the property, AR is UNKNOWN: classify the unit CONFLICT, never CLEAR. Open AR means surrender and possession are unresolved.
5. Check the Notion Tenant database (8dbbaec0) and recent briefs for status notes (notices, move-out, holdover).
6. Compare against any marketing statement (flyer, email, listing). Classify each unit: CLEAR (all agree vacant), CONFLICT (sources disagree), OCCUPIED, or HOLDOVER.
7. Report a table: unit, each source's claim, classification, action. For CONFLICT, name the single question that resolves it (e.g. confirm possession date and keys returned).

## Property context: ora-pm export (property level)
Source order for any figure: ora-pm export, then the workbook, then Notion. The ora-pm export (`ora.pm-export/1`: `ar-snapshot`, `rent-roll`, `coi-status`) is property-level only. It has no unit, tenant or lease rows, so it never clears or blocks a single unit and never replaces steps 2-5.
- Read a dated ora-pm export snapshot only if one exists (`PmExport_Latest.json` in `Data Accumulated\_current\` is the reserved name; no producer exists yet as of 2026-12-18, so expect "unavailable"). Never read the Brain tables directly, never call ora-pm and never hold its token.
- Add one block per property above the table: AR balance and aging buckets with the accounting basis (accrual or cash); COI counts (valid, expiring 30 days, not in force, missing); occupied units and SF against the workbook rent roll.
- A property whose occupied-unit or SF count differs from the workbook is CONFLICT context for every unit named at that property.
- Header line: `ora-pm export as of <date> (<n> days) | workbook as of <date> | Notion read <date>`. A source older than 7 days is STALE; say so and never present it as current. If the export is missing, stale or its `schema` is not `ora.pm-export/1`, say "ora-pm export unavailable" and continue with the workbook; AR for a unit still comes from step 4.

## Rules
Read-only. Never edit the rent roll, ledger or Notion. Never state a unit is available externally while it is CONFLICT or HOLDOVER.

## Changelog

- v1.2 (2026-12-24): Step 4 names its receivables source and an age limit. No governor constant changed.
