---
name: "ora-rent-roll-snapshot"
description: "Use whenever an ORA task needs current owned-asset rent roll data (rent-roll QC, tenant emails, vacancy checks, WALT, OMs): read the shared weekly snapshot and apply its 45-day age limit."
---

# ORA Rent Roll Snapshot (v1.4, 2026-12-24)

One canonical copy of the owned-asset rent roll, used by every consumer instead of each skill opening the RentRollCompilation workbook on its own.

## Where it lives
`C:\Users\Owner\OneDrive - Oxford Capital Partners\Business\Data Accumulated\_current\`
- `RentRoll_Latest.json`: rows plus metadata (`source_workbook`, `generated_at`, `stale_days`, `stale_assets`, and per asset `as_of`, `age_days`, `stale`, units, SF and leased SF).
- `RentRoll_Latest.csv`: the same rows, flat.
- `RentRoll_Latest_STATUS.md`: a one-screen summary with a STALE banner.
- Prior copies are in `_current\archive\`.

Lease terms: `Data Accumulated\LeaseTerms_Overlay.xlsx` (sheet Overlay) holds base year, recovery structure (MG base year / Gross / NNN / Pays CAM / Vacant / TBD), base-year source and confidence (HIGH reconciliation file; MEDIUM lease type from a PM roll or abstract; LOW inferred from lease start; NONE no record), and security deposit with its source, for every owned suite. `lease_terms_overlay.py` (same skill-assets folder) refreshes it from the base-year reconciliation file, the PM rolls and the single-tenant abstracts, matching suite and tenant; it never overwrites a row whose source starts with "Manual" or "Lease -" (abstracted from the lease), so corrections are made by editing the overlay and setting the source to "Manual - <lease or estoppel ref>".

Publishing (Gabriel, 2026-12-01): run `lease_terms_overlay.py` WITHOUT `--no-workbook`. If the newest RentRollCompilation version lacks the lease-term columns (a new version was just published), it publishes the next version with the five columns on `5_Latest_Snapshot` and sheet `5b_Lease_Terms`; otherwise it leaves the workbook alone (`--force-publish` republishes after a batch of overlay corrections). The weekly task runs it this way, so every new compilation version carries the columns. v04 was the first; v05 (2026-12-01) carries the lease-abstraction pass.

Lease-abstraction pass (lease-abstraction-pipeline, scoped to Fields 8, 9, 17, 18, 19, 31). Scripts in the same folder:
1. `lease_term_sweep.py`: finds each open suite's lease and addenda in Master Lease Database and the property folders (unit + tenant match).
2. `lease_term_extract.py`: pulls base year, recovery structure, deposit and pro-rata share, with file attribution. It detects ORA's "TENANT SHALL NOT BE CHARGED OPERATING COSTS" / "Base Year: Not applicable" overrides (gross), and the "Additional Rent ... included in the Minimum Rent" clause.
3. OCR scanned leases in the cloud container: the laptop VM runs tesseract at about 19 s a page, too slow. Visually check the deposit and expense pages of every OCR-derived value (STEP 2A).
4. `apply_lease_terms.py --overrides <reviewed json>`: writes the values as "Lease - <file> (abstracted <date>)", HIGH confidence for text/DOCX and MEDIUM for OCR.

Acquisitions: `Data Accumulated\Acquisitions_Overlay.xlsx` (sheet Overlay) holds each owned asset's acquisition date, contract price, vesting entity, acquisition type (Purchase / 1031 replacement / Purchase (identified, closed outside exchange)), exchange number, hold clear date (acquired + 24 months for 1031 replacements) and the register's exchange review notes. `acquisitions_overlay.py` (same skill-assets folder) rebuilds it from the newest `Taxes Estimated + Returns\outputs\*_TaxAndBasisRegister_Workbook_v*.xlsx` (BASIS_REGISTER acquisitions plus the EXCHANGE_1031 chain register), archives the prior copy to `Data Accumulated\archive\`, and never overwrites a row whose Source starts with "Manual". Exit 2 means an owned asset has no acquisition row. Run it after any acquisition closes or the register is revised. The 24-month date is a conventional comfort period, not a statutory minimum; the CPA confirms.

DO NOT infer a base year from the lease start date when the lease is available: a signed lease can state a base year earlier than its start year.

Producer: `Business\Claude outputs\skill-assets\rent-roll-snapshot\rentroll_snapshot_export.py`. It reads the newest `RentRollCompilation_AllProperties<MMDDYYYY>v<NN>.xlsx` (sheet `5_Latest_Snapshot`, Status Group = Owned) and never edits the source. Exit codes: 0 = fresh, 2 = written but stale, 1 = error. The weekly scheduled task `ora-rent-roll-snapshot` runs it; spec in `TASK_SPEC_ora-rent-roll-snapshot.md` in the same folder.

## How consumers use it
1. Read `RentRoll_Latest.json`. If `generated_at` is more than 8 days old, the weekly task may not have run: run the producer once on-device (`python rentroll_snapshot_export.py`) before relying on the file.
2. **Compute each asset's age yourself: today minus its `as_of`.** Do not rely on the stored `stale` flag or stored day count. Both are written once at export and never change, so a stopped task leaves them reading "fresh". Any asset older than 45 days goes in the reply or the open-decisions batch as "rent roll as of <date>, <n> days old"; never present it as current.
3. Consumers:
   - **disposition-om**: `rr_from_snapshot.py` converts snapshot rows into the deal rent roll, base years included, and prints `1031 HOLD` for any deal asset inside its 1031 holding period (blocking a release build without CPA sign-off). It needs `snapshot_assets` and `suite_aliases` in deal.json (`base_years` only for overrides), stops on stale assets or a TBD recovery structure, and WARNs on inferred base years.
   - **rent-roll-qc / rent-roll-reconciliation**: compare against the snapshot rows, not a re-read of the workbook. The authoritative PM export still wins when the user supplies one; note any difference from the snapshot.
   - **tenant-email, tenant-intelligence, tenant-prospect-qa, vacancy-status-gate**: take rent, SF, lease dates, escalation and occupancy from the snapshot. vacancy-status-gate still reconciles against the AR ledger and Notion before calling a unit available. It also adds a property-level ora-pm export block (AR, COI, occupied units and SF); the ora-pm export is property-level only and ranks above the workbook for those property figures, never for unit rows.
4. Base year, recovery structure and security deposit come from the overlay; check `base_year_source` before relying on a value ("Lease -" = read from the lease; INFERRED = confirm against the lease; notes flag DOCX drafts, unsigned copies and OCR). Options, guaranties and other lease detail still come from lease abstracts. Occupancy "Occupied – notice to vacate" counts as leased until the lease end.
5. Never write to `_current\` except through the producer script.

## Fields
market, submarket, asset_class, asset, address, city, state, unit, tenant, sf, occupancy, monthly_rent, annual_rent, rent_psf, lease_start, lease_end, term_remaining_yrs, escalation (text, e.g. "3.0% next 2027-10-01"), lease_type, as_of, notes, ownership, base_year, recovery_structure, base_year_source, security_deposit, deposit_source, source_file.

Ownership values: ORA; ORA – JV (Oxford 50% share); Affiliate – <family entity> (outside ORA totals; match on the prefix `Affiliate`). Respect the ownership column in any portfolio total.

Per-asset fields (v1.1 producer, in `assets[]`): acquired, acquisition_price, acquisition_type, exchange_no, exchange_flags, hold_clear_date, hold_1031 (true while a 1031 replacement is inside 24 months). Top level: `hold_1031_assets`, `no_acquisition_assets`. `RentRoll_Latest_STATUS.md` ends with a 1031 holding-period table.

## Changelog

- v1.4 (2026-12-24): Consumers recompute each asset's age from `as_of`. The producer writes `stale` once at export, so if the weekly task stops the stored flag stays "fresh" forever. No governor constant changed.
- v1.3.2 (2026-12-18): Consumer note for the property-level ora-pm export. No producer or field change.
- v1.3.1 (2026-12-12): First repo version, landed from the platform copy at v1.3. Property, portfolio and entity names generalised because this repo is public. No procedure step changed.
