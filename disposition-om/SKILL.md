---
name: "disposition-om"
description: "Use when ORA is selling or testing a sale of its own property or portfolio and needs a broker-style Offering Memorandum with a live Excel cash-flow model. Triggers: build our OM, sale package, disposition OM. The sell decision goes to disposition-analysis; buyer CAs to seller-ca-generation."
---

# Disposition OM (v1.7)

## BODY TRIGGERS

Full trigger and routing text moved from the frontmatter description to keep the skill listing within its size budget:

Use when ORA is selling or testing a sale of its own property/portfolio and needs a broker-style Offering Memorandum plus live Excel cash-flow model (config-driven, WALT rent roll). Trigger on: build our OM, draft our offering memorandum, sale package for our property, disposition OM, OM for our portfolio. NOT the hold, refinance, 1031 or sell decision (use disposition-analysis), NOT a standalone buyer confidentiality agreement (use seller-ca-generation), and NOT a review of another seller's OM for acquisition (use verified-deal-recon or acquisition-underwriting).

Seller-side Offering Memorandum (v03 brokerage style; page cap 10 for a single-tenant single property, 20 for everything else), an Argus-style live-formula Excel model and the seller CA, built by one command for any ORA property or portfolio. Deal narrative lives in one per-deal JSON. The rent roll comes from the shared snapshot. Market figures and sale comps come from the shared, dated market block for the city. The Python engine is an independent check: the model must tie to it to the dollar.

## Code (do not re-type; copy)
`C:\Users\Owner\OneDrive - Oxford Capital Partners\Business\Claude outputs\skill-assets\disposition-om\`
- `cfg.py` loads the deal JSON (`OM_DEAL`) and merges the market block named in `market_block`.
- `engine.py` is the monthly lease-by-lease engine.
- `build_xlsx.py` builds the live-formula model. Sheets: Assumptions, Cash Flow, Returns, Debt, Rent Roll, Historical, Leasing Costs, Rent, Recoveries, MgmtRec, Occupancy.
- `om_build.py` builds the HTML OM, including the Notices to Prospective Purchasers page. `om.css` holds the v03 style.
- `rr_from_snapshot.py` refreshes the deal rent roll from the shared snapshot and runs the release gates: stale roll, missing base year, 1031 holding period (step 1 and step 4a). `test_rr_from_snapshot.py` covers the gates (`python -m unittest test_rr_from_snapshot`).
- `condition.py` renders and validates `condition_reports`, the structured environmental and condition field (step 3): required Phase I ESA and PCA rows, a fixed status vocabulary, auto-generated source line and disclosure, the Environmental and Property condition rows of the single-tenant property summary, and file checks against the Business search index. A wide table (more than 4 columns or about 1,300 characters) switches the condition page to a full-width layout.
- `build_seller_ca.js` is the locked seller-ca-generation v1.0 generator (verbatim copy).
- `run.sh deal.json OUTDIR` runs everything, in order: snapshot refresh, model, tie-out, OM, PDF, CA, CA leak check.
- `deal_*.json` (the one deal file in that folder) is the worked example and the schema reference. Copy it, keep every key and replace the values.
- `test_single_tenant_fixture.json` is a SYNTHETIC single-tenant fixture for layout regression only; never distribute anything built from it.
- `pricing.py` writes `D["pricing"]`: the internal price as a blend of the cap leg (Y1 NOI ÷ `pricing_inputs.going_in_cap`), the IRR leg (price that hits `target_irr` unlevered over five years, reversion at Y6 NOI ÷ exit cap) and, when `pricing_inputs.appraisal` is set, that valuation. Enter only a 2025-or-later valuation: the script does not check the date. Weights are in the `pricing.py` docstring and the rounding is in its code. With `reassess_rate` set, it iterates `tax_reassess` = price × rate until stable.
- `build_pkg.sh <DIR>` copies `deal.src.json` to `deal.json`, refreshes the rent roll, runs `pricing.py --write`, fills the `INTERNAL_PRICE` / `PRICE_ROW` / `OFFER_LINE` / `JV_LINE` placeholders and calls `run.sh`. Generators write `deal.src.json`, never `deal.json`, so a re-run cannot overwrite a built deal.
- `build_portfolio_all.sh` builds the portfolio roll-up: `pf_extract.py` (prices and NOI from every package's outputs) → `build_portfolio.py` (24-30 page portfolio OM) → `pf_xlsx.py` (pricing workbook with live blends and totals) → a tie check. Re-run it after any package repricing; never use Excel external links.
- `archive\v1.0\` holds the prior version of every file.

Build kit (what a Cowork container actually runs): `Business\Claude outputs\*\program_kit\` (the only `program_kit` folder there). It holds the engine files above plus `build_pkg.sh`, the deal generators (`gen_*.py`), `apply_conditions.py` / `conditions.json`, the portfolio roll-up scripts, `MANIFEST.sha256`, `make_manifest.py` and `stage_kit.sh`. The shared engine files must stay byte-identical to this folder; after editing either copy, copy it to the other and run `python make_manifest.py` in program_kit (`--check` exits 1 when the manifest is stale).

Shared inputs (stage them with the code):
- Rent roll: `Business\Data Accumulated\_current\RentRoll_Latest.json` (weekly task `ora-rent-roll-snapshot`; see the `ora-rent-roll-snapshot` skill).
- Market: `Business\Data Accumulated\market-blocks\<city-slug>.json` (refreshed by market-monitor, Market Block Refresh).

**Stage the kit** (every Cowork session, before the first build; containers are per session, so a kit staged in another session is not here):
1. On Windows, `python make_manifest.py --check` in program_kit. Stale: run `python make_manifest.py` first.
2. Connect program_kit to the Cowork session and copy its top-level files (not the `archive_*` folders), including `MANIFEST.sha256`, into a fresh container folder, e.g. `/home/claude/kit_src_<UTC timestamp>`. Use a fresh folder name every time: a reused name can deliver an older stored copy.
3. `bash /home/claude/kit_src_<ts>/stage_kit.sh /home/claude/kit_src_<ts>`. It verifies every file against the manifest before copying (any mismatch stops it with nothing staged), moves an existing `/home/claude/om/kit` to `kit_archive_<ts>` and replaced top-level files to `_pre_stage_<ts>/` (never deletes), puts engine files in `/home/claude/om/kit` and the generators, conditions and portfolio scripts in `/home/claude/om` (they use absolute paths), re-verifies, then runs the gate tests, `bash -n` and a release-gate check. It must end `KIT STAGED OK`.
4. If an existing container kit holds edits that never reached Windows, they are in `kit_archive_<ts>`: copy them back to program_kit and the skill folder, re-run `make_manifest.py`, and stage again. Never build from an unstaged or hand-patched kit.
5. Stage the inputs into `/home/claude/om`: `RentRoll_Latest.json` (Data Accumulated\_current), `business_fts.sqlite` (_Search Index), `mb/` (market blocks), and each deal folder with its `img/`.

Run in the container (needs LibreOffice, Chrome, Node `docx`, openpyxl, Pillow):
`OM_SNAPSHOT=<staged RentRoll_Latest.json> OM_MARKET_DIR=<staged market-blocks> OM_INDEX_DB=<staged _Search Index/business_fts.sqlite> ./run.sh deal.json OUTDIR`
Add `OM_RELEASE=1` for the build that will be distributed, and only that build (step 4a). `OM_RELEASE` must be unset, `0` or `1`; any other value stops the run. A release build without `OM_SNAPSHOT` stops, because the release gates run from the snapshot.

## Procedure
1. **Sources.**
   - Rent roll: the shared snapshot, which now carries base year, recovery structure and security deposit (from `LeaseTerms_Overlay.xlsx`). `rr_from_snapshot.py` stops (exit 2) if a deal asset is more than 45 days old or an occupied suite has no base year / recovery structure, and prints WARN for base years INFERRED from lease start. Stops and WARNs go into the open-decisions batch; once a base year is confirmed from the lease, record it in the overlay as "Manual - <lease ref>".
   - Gather the rest: T-12 and fiscal-year P&Ls (cash basis), appraisal, PCA, Phase I/ESA, auditor tax bills, loan documents (Loans External; project doc `Assumability_Matrix_Loans_External.md`), and photos (property folder; never photos of people). Find every environmental, PCA and roof report with the search index first (`search.py --names --folder "<property folder>" phase OR pca OR environmental OR roof`), including the Loans External and Corporate and Settlement folders, and `search.py --empty --folder "<property folder>"` for broken downloads.
   - Staleness is recomputed at run time from each asset's as-of date (more than 45 days old, a missing or unreadable as-of date, or an as-of date in the future all stop the run). The snapshot's own stale flag can only add staleness, so a copy of an archived snapshot cannot pass as fresh.
   - 1031 holding period: the snapshot carries each asset's acquisition date, type, exchange number and Hold Clear Date (from `Data Accumulated\Acquisitions_Overlay.xlsx`). `rr_from_snapshot.py` prints `1031 HOLD` for a deal asset whose Hold Clear Date (Acquired + 24 months for a 1031 replacement) falls after `launch_date`, and `1031 HOLD (holding period unknown)` when the holding period cannot be read: an exchange acquisition with no Hold Clear Date, a clear date that is not a date, or an asset the snapshot flags with no date. It also flags an asset with no acquisition row at all. 24 months is a conventional comfort period, not a statutory minimum. Every HOLD goes into the open-decisions batch; an unknown is fixed by entering a real date in the overlay (source "Manual - <document>"), not by acknowledging it.
   - Market block: check it exists for the city and is current. `cfg.py` warns past `refresh_after_days`. If it is missing or stale, run market-monitor's Market Block Refresh first; never hand-enter market figures into the deal JSON.
2. **Open decisions** (ora-open-decisions format, recommended option first). Ask these before building:
   - Price or unpriced.
   - Conveyance (fee, or membership interest / drop-and-swap → `reassess`; `legal.conveyance`).
   - Tax path.
   - Market rent and growth on rollover.
   - Recoverability of the management fee, utilities and G&A.
   - R&M and other expense levels against history.
   - Capex above or below NOI.
   - Insurance growth and management fee %.
   - Pricing method, if priced: going-in cap per market, target IRR, exit-cap spread, and which appraisals/BOVs qualify for the appraisal leg.
   - Disclosure of assumable debt.
   - Broker or direct.
   - CA: template or named counterparty.
   - Photos.

   Defaults for everything else:
   - Next Jan 1 start; 6 annual columns.
   - Renewal 70%, downtime 3 months, free 1 month, term 36 months, bumps 3%.
   - TI USD 3/1 per SF, LC 6%/3%.
   - General vacancy 2%, reserves USD 0.10/SF, expense growth 3%.
3. **Fill deal.json** by copying the example and keeping every key.
   - Rent roll row fields (written by `rr_from_snapshot.py`): prop key, suite, tenant, sf, monthly_rent, start, end, next_esc, esc, base_year (integer; null = gross), status (Occupied, Vacant or Notice to vacate).
   - `base_pool` needs every base year that appears on the roll.
   - `snapshot_assets` maps the snapshot asset names to property keys; `suite_aliases` maps snapshot unit labels to deal labels. `base_years` is optional (per-suite overrides only); base years normally come from the snapshot. A base year of "NNN" models an in-place NNN lease (full pro-rata share of the NNN pool, plus management). A base year of "TAX" models a lease where the tenant reimburses or pays only taxes, while the landlord keeps insurance, roof/structure and management.
   - `rr_overrides` (`{"<suite>": {field: value}}`) applies lease-abstract corrections after the snapshot refresh: `sf`, `esc`, `next_esc`, and `esc_max` (cap on the number of contractual bumps; `esc_max: 1` gives a single fixed step). Each override prints. Record the same fact in `LeaseTerms_Overlay.xlsx` so the next snapshot carries it.
   - Assumptions: `phase_years` phases a reassessment increase in evenly (Maryland 3; decreases apply at once). `reassess_year` is the first full calendar year of the new value. Maryland: SDAT group assessment year + 3, phased in from the July after, so model the year after that (a 2025 group reassesses 1/1/2028, phased in from 7/2028, modeled from 2029). Fold any in-cycle phase-in still running into `tax_2027`. `nnn_rec_pct` scales in-place NNN recoveries; use it only as a stopgap before the leases are read, and retire it once they are.
   - `jv_share` (for example 0.5) adds Oxford's share line to the offering process; the price stays at 100%.
   - `legal.listing` `{broker, scope, term}` replaces Notice item 1 with a disclosure of an executed listing.
   - `market_block` holds the city slug. Deal-specific comp notes go in `comps.comp_note`, and subject lease evidence in `comps.right_rows`.
   - `legal` holds `state`, `rep_entity` and `conveyance`.
   - `condition_reports` replaces the hand-typed `condition` table (legacy tables still render, with a CONDITION WARN). One entry per report: `prop` (property key, or a `condition_columns` key; omit for all), `type` (Phase I ESA, Phase II / sampling, Regulatory, PCA, Roof, Solar roof lease, Capital, Flood zone, Valuation, or any other label), `by`, `date` (YYYY-MM), `status` (clean, rec, nfa, open, draft, info, none), `text`, and `file` (Business-relative path or list). Optional: `condition_columns` (sub-buildings or grouped properties), `condition_disclosure` (generated when absent), `condition_photo`, `property_folders` (swept for 0-byte files). A report that exists but has not been read is `info` with "On file; findings not abstracted (TBD)"; never state an unread finding. The build fails if a disclosure says no report is on file while reports are listed.
   - `launch_date` (YYYY-MM-DD, the date the OM goes out; default today) and `hold_1031_ack` (empty until step 4a) drive the 1031 check.
   - `ca` is `{"mode":"template"}` or `{"counterparty":{name,address,signatory,title}}`, filled from the counterparty's own records only.
   - Set `loan` to null when there is no assumable debt. The Assumable Financing page then drops out and the DSCR rows are suppressed.
   - Layout: one property with one tenant switches to the single-tenant layout automatically (or set `"layout": "single_tenant"`). It needs a `tenant` block (`paras`, `abstract_rows` such as guaranty, options, deposit, `source`, `photos`) and uses `exec`, `highlights` (first 5), `overview` (first column), `property_pages[0]`, `location`, `historical`, `assumptions_page`, `process`; it skips the contents, rent roll, leasing, NOI, condition and separate comps pages.
   - Narrative strings may use these tokens: {TOT_SF} {SUITES} {TENANTS} {LEASED_PCT0} {LEASED_PCT1} {ABR} {ABR_PSF} {WALT} {WALT_R} {T12_NOI} {Y1_NOI} {DS_SAVE_K} {DS_SAVE_R} {PV_SAVE_K} {RECENT_N} {RECENT_N_WORD} {RECENT_AVG} {RECENT_PREM} {TOP_SHARE} {ASOF_SHORT} {ASOF_LONG} {MKT_RENT} {RENEW_PCT} {DOWN} {FREE} {NOI_Y1} {NOI_Y6} {Y1} {Y6} {NOI_CAGR} {DSCR1} {DEBT_YIELD} {HIST_NOI_GROWTH} {P_CONDITION}.
   - Never hard-code a number in narrative that a token covers. Never fabricate tenant, loan or comp detail; write "TBD" and list it as a pre-launch item.
   - Lease abstraction rule (learned 12/01/2026): read the operative recovery clause, not keyword hits. A lease can carry base-year boilerplate and still be gross because a later clause overrides it. Check the overlay before re-abstracting; another session may already hold a HIGH-confidence read. A rent-roll "Net" label is not evidence: a lease the roll calls Net can be gross under its own operating-cost clause.
   - SDAT terms of use prohibit automated or robotic lookups. Confirm Maryland reassessment groups from the owner's tax bills, the Property Taxes Historical folder, or a manual check by Gabriel; do not script the SDAT search.
4. **Run** `run.sh`. It fails on any of these:
   - A snapshot flag.
   - A tie-out above USD 0.01, or any formula error.
   - A property name, address or seller entity appearing in the CA (the CA names no properties by design).
   - Otherwise it prints NOI by year, the page count, the fonts and the CA page count (expect 3).
   - It prints `PHOTO MISSING` for any absent image and inserts a grey placeholder.
   - It prints `CONDITION GAP` (no Phase I or PCA for a property), `REPORT FILE EMPTY` / `REPORT FILE NOT IN INDEX` (a cited file is 0 bytes or missing), `EMPTY FILE in property folder`, and `1031 HOLD`. Each goes into the open-items list; none is cleared by editing the OM text.
   - When the snapshot check stops the run, deal.json is left unchanged; the rent roll is written only after a clean check.

4a. **Release build and the 1031 acknowledgment.** Internal builds (no `OM_RELEASE`) print `1031 HOLD` as a WARN and continue. The build that will be distributed runs with `OM_RELEASE=1`, which also stops on a stale roll, a missing acquisition row, a snapshot older than v1.1 and a `launch_date` that is not a date. A `1031 HOLD` stops it until the CPA signs off:
   1. Send the HOLD line (asset, acquisition date, exchange number, clear date or "unknown") to the CPA through Gabriel; Claude does not contact the CPA.
   2. On a written sign-off, record it in deal.json as `"hold_1031_ack": "<CPA name>, <email or letter>, <date>"`, quoting what was signed off. The ack covers every asset in the deal and the gate accepts any non-blank text, so never fill it without the written sign-off in hand and never use a placeholder.
   3. Re-run with `OM_RELEASE=1`. The HOLD prints as a WARN followed by `Acknowledged: <ack>`.
   4. Clear `hold_1031_ack` if `launch_date` moves, the deal's assets change or the overlay's dates change, and get the sign-off again.
5. **QC.**
   - Look at every rendered page. The rent roll must fit on one page; split it if there are more than 30 suites.
   - Page cap (Gabriel, 2026-12-01): 10 for a single-tenant single property, 20 for every other deal, including three or more properties. `om_build.py` exits with PAGE CAP EXCEEDED above it.
   - Single-tenant layout: cover; executive summary + highlights + offering summary; assumable financing (if any); the property; location; tenant & lease (abstract, contract rent schedule, remaining term); financial summary (historical, key assumptions, capital); cash flow; market & comparables; notices + offering process + contact. With a loan that is exactly 10; without, 9.
   - Multi-tenant: with the Notices page a two-property deal lands at exactly 20; for three or more properties, cut property photo strips and merge property pages before cutting the notices.
   - Fonts: Montserrat and Source Sans 3 in the body; EB Garamond and DM Sans only in the logo.
   - pdftotext must return text (no image-only PDF).
   - No em dashes, monospace kickers or gold anywhere in the OM (the "doesn't look AI" standard). Run the 16-point QC Gate.
6. **Rent roll page** always shows the WALT block:
   - Remaining (yrs) for each lease.
   - Subtotal and total WALT by SF and by rent.
   - Tiles for each property and the portfolio.
   - Method: from the as-of date; vacant suites excluded; notice-to-vacate suites count to expiration.
7. **Legal protections (no-broker sale).** The Notices to Prospective Purchasers page is mandatory and the contents page points to it. It covers:
   - Principal sale with no broker or agency; ORA not licensed and paid nothing contingent on a sale.
   - Broker registration in writing; no commission without a writing signed by Owner; buyer's broker rep and indemnity in the PSA.
   - No representations; documents govern over summaries.
   - Projections are illustrative.
   - As-is sale and buyer's own diligence.
   - Third-party reports only via reliance letters.
   - No offer or contract until an executed PSA; Owner's discretion.
   - Lender approval not assured (when there is a loan).
   - Entity-interest structure: 100% and control, not a securities offering, tax treatment not assured (when `conveyance` is `membership_interest`).
   - CA governs; information as of stated dates.

   Before first distribution of each deal's OM, outside counsel reviews the Notices page and confirms:
   - (a) The state license exemption applies to the ORA personnel marketing the deal, including whether ORA receives any disposition fee from the owner entity.
   - (b) The entity-interest sale needs no securities filing.
   - (c) The PSA carries the broker rep, indemnity and as-is/release language.
8. **Deliver.**
   - Files: `OM_[Property][MMDDYYYY]v##.pdf`, `ORA. CashFlowModel_[Property]_[MMDDYYYY].xlsx` and `CA_Template_[Property][MMDDYYYY]v01.docx` (or `CA_[Counterparty]_[MMDDYYYY].docx`) to `<Property folder>\outputs\`.
   - Move prior versions to `outputs\archive\`; never delete. Keep working files in `outputs\_om_build\`.
   - Returns at test prices stay internal.
   - No counterparty send without Gabriel's in-turn confirmation; the CA cover email follows seller-ca-generation.

**Independent tie-out (before the `OM_RELEASE=1` build).** Dispatch `report-tie-out-checker` with `model: opus` set explicitly, giving it the OM path and as-of date. Every OFF line is fixed or disclosed before the release build runs.

## Known limits
- Recovery logic: MG base-year, gross, in-place NNN (`base_year` "NNN", optional `nnn_rec_pct`) or taxes-only (`"TAX"`); all convert to NNN on rollover. "Pays CAM (no base year)" is modeled as NNN with a WARN; confirm the lease's recovery scope. Lease-specific caps (for example a cap on controllable operating expenses) are not modeled; note them in the rent-roll note.
- Rent steps are compounding bumps on an anniversary; a one-off step needs `esc_max`. Irregular schedules beyond one step are not supported.
- Sale comps accept a null cap rate (shown as n/a and excluded from the average).
- One fixed-rate assumable loan, with a balloon and refinance.
- The expiration chart groups years after the fourth into "YYYY+".
- The Notices page is a template, not legal advice; counsel's review (step 7) is required each deal.

## Changelog
- v1.7 (2026-12-24): The release build gets an independent tie-out first. No governor constant changed.
- v1.6.1 (2026-12-06): First version in the repo; v1.6 (2026-12-01) existed only on the platform. Property, tenant and lease examples, the kit folder name and the pricing weights are generic or point to the code. Corrected: `pricing.py` does not check the appraisal date, so the 2025-or-later rule is the operator's to apply. Triggers and routing tie-breaks added to the description. No code, default, gate or pricing rule changed, and no governor constant (DSCR, LTV) is set or changed here.
