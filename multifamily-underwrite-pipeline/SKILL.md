---
name: "multifamily-underwrite-pipeline"
description: "Use when running an ORA multifamily FULL underwrite (OM upload) to build the engine, live-formula workbook, charts and IC memo from the reusable Turkey Run pipeline, after acquisition-underwriting."
---

# Multifamily underwrite pipeline (ORA)

Companion to `acquisition-underwriting` (doctrine lives there; this skill is the build procedure). Invoke `acquisition-underwriting` with NO arguments first (arguments corrupt dollar figures in its loaded text).

## Source files
OneDrive `Investment Candidates -- 2026/Claude outputs/tools/memo_pipeline_TurkeyRun/` (stage them into the workspace with device_stage_files):
- `engine.py` — independent Python engine: cash flows, walk solver (bisection on unlevered IRR), doctrine refi, after-tax (federal + state, cost seg).
- `analysis.py` — scenarios, price x exit-cap and price x growth grids, one-at-a-time walk sensitivities, condo sell-out option grid.
- `build_xlsx.py` + `build_tabs.py` — live-formula workbook (Summary, Inputs with price-case and scenario switches, Pro Forma, Returns with floor tests + taxable income + after-tax every year, OpEx & Carrying Cost, Sensitivity, Scorecard, Cost Seg & State Tax, Comps, Condo/option tab, Register & Questions).
- `tie.py` — workbook vs engine tie-out (must print MISMATCHES 0 and walk self-check SOLVED).
- `charts.py` — NOI bridge, IRR-by-price ladder, rent $/SF comps, walk tornado, NOI/taxable income/after-tax CF by year, condo and cap-rate heatmaps (dataviz palette #2a78d6 / #eb6834 / #1baf7a; navy titles).
- `memo.js` + `post.py` — 12-section IC memo (docx-js), named ORATable style injected by post.py.
- `franklin_parcel_pull.py` — Franklin County OH: parcels by owner/address, values, class, mix, sales, FEMA per parcel, City of Dublin zoning (~90 s / 80 parcels).

OneDrive `Investment Candidates -- 2026/Claude outputs/tools/ora-mf-kit/` (12/05/2026, proven on 3930 Georgia Ave v10; README.md; `python tests/test_kit.py`):
- `deal_assumptions.py` + `deal.json` — the ONE assumptions file. Engine (`apply_to_engine`), workbook Inputs (`write_inputs`; `check deal.json model.xlsx` must print 0 mismatches), memo (`memo_vars`) and JV builders all read it. `bootstrap()` creates it from an existing engine.
- `exhibit_check.py`, `lease_abstract.py` — intake Rule 18 of acquisition-underwriting.
- `mf_capex_plan.py` + `nameplate_log_template.csv` + `tour_nameplate_step.md` — capital plan table (cost and life per system), serial-number install-year decoder, live Capital Plan tab.
- `allcash_refi.py` — all cash at close, refinance in the first month the loan sizes: `allcash()` engine function and `add_allcash_tab(wb, refs)` workbook module.
- `jv/jv_refresh.py` — rebuilds JV workbooks and both JV memos from deal.json at any price; templates contain no typed figures.
- `release_version.py` — same-day revision rule (current file no suffix; superseded to archive/ with `_vNN`).
- `release_gate.py` — the ONE release check (replaces ora-v2-kit `release_check.py`): kit tests, deal.json vs Inputs (0 mismatches), Model Checks (no FAIL, no formula errors), workbook format lint, Word page check, memo lint (`memo_lint.py`: no `${...}` printed raw; typed figures that equal a model output are listed), PDF brand fonts / text layer / no raw `${`, and engine tie-out when `--expected` is given. Nothing is released unless every check passes.
- `xlsx_format_fix.py` — repairs what `xlsx_format_lint.py` fails on (wraps cut-off text, raises clipped rows, colours PASS/FLAG/FAIL cells); run it on the formula workbook with the recalculated copy, then recalc again.
- `revise.py --deal-dir deals/<token>` — one-command revision. Each deal lives in the kit at `deals/<token>/`: `deal.json` (source of truth, including `revisions[]`), `pipeline.json` (build steps and deliverables), `charts_static/`, and `w/` (every script and source file, paths written as tokens {{W}} {{KIT}} {{DEAL}} {{OUT}} {{NODE_PATH}} {{FONTS}}). It copies `w/` to a run folder with the tokens filled in, runs the steps, runs `release_gate.py`, stages the release under current names and writes `apply_release.sh` (moves the superseded files to `archive/<name>_vNN` on the device). Runs in a new cloud session or directly on the laptop VM (`device_bash`) with only the kit; nothing needs to be copied back first.
- `memo_revisions.js` — memo version header and revision-history table from deal.json (`meta.version`, `meta.supersedes`, `revisions[]`); a new version edits deal.json, not memo text.
- `memo_lease_section.js` — standard IC-memo "Lease review" block from `lease_abstract.json` (coverage, HIGH flags, exhibit status).
- `deal_sync.py` — Notion sync payload from deal.json + engine results: a `RE-SOLVED vNN` line for the Deal Sourcing Log (Walk Price keeps the decision-time walk, v4.43) and price / going-in cap / levered IRR / notes for the Acquisition Pipeline Tracker; apply with the Notion MCP.

## Procedure
1. Read the OM (`pdftotext -layout`; render image-only pages if a figure lives there). Extract unit mix, rent roll date, T12/T3/T1, tax block, capital history.
1A. **Lease audit (mandatory at intake; Gabriel 12/05/2026).** Read the leases themselves, not only the rent roll: at 3930 Georgia the rent roll booked a concession on 1 unit while the leases showed 21 of 28, including every 2026 renewal. Run `ora-mf-kit/mf_lease_audit.py --leases <lease folder> --rent-roll <rent roll xlsx> [--iz <units>] --deal deal.json --write`. It reads every lease PDF, pulls the concession (months free, $ amount, prorated vs one-time, addendum signed but blank), joins the rent roll, classifies New vs Renewal, and flags unbooked concessions, blank addenda and units with no lease. Set the model's new-lease and renewal concessions (`conc_mo`, `ren_conc_mo`) from its summary, never from the rent roll or the OM. Image-only PDFs: OCR first, then re-run. Blank addenda go on the broker/DD list as a concession-ledger request. The Concessions tab (`concessions_tab.py`) and IC memo §1D are built from the result.
2. County pull: Franklin County → `franklin_parcel_pull.py`; elsewhere use `ora-flood-zoning-dd` and `ora-millage-lookup`. Record owner, last sale (Rule 10), class code (residential-condo vs commercial), flood per parcel, zoning (PUD → Step 6A).
3. FRED DGS10 trailing 30 days → UST; floor = MAX(10%, UST + 550 bp) + any codified add-on. **No multifamily add-on** (removed 2026-11-24).
4. Run intake Rule 18 (`exhibit_check.py` on every referenced document, `lease_abstract.py` on every lease) and put HIGH flags in the Register. Bootstrap `deal.json` and keep every assumption there; never edit a number in two places. Edit the deal block of `engine.py` only through deal.json: units, RSF, tax rate, land share, T12 lines, market rent (property's own T1 GSR or 60-day new leases — never the OM comp average), scenario schedules, capital plan. Apply MF conventions: insurance >= USD 550/unit, R&M >= USD 500/unit, management 4% EGI, reserves USD 350/unit, rent growth 2 flat years then 2.5% Base, size-normalize the OM rent gap per SF.
4a. Capital plan: log nameplates from the tour (`mf_capex_plan.py decode nameplate_log.csv`), build the inventory JSON (system key, qty, install year from the plate, condition, spread), feed `capex_by_model_year()` to the engine, and add the live Capital Plan tab with `add_capital_plan_tab()`; point the Pro Forma capital line at its total row. Costs and lives stay [EST] until a PCA or bids.
4b. All-cash deals: use `allcash_refi.allcash()` in the engine and `add_allcash_tab(wb, refs)` in the workbook; the tie-out compares refinance month, loan and levered IRR.
5. Run `engine.py` and `analysis.py`; then `build_tabs.py`, recalc with `soffice --headless --convert-to xlsx`, and `tie.py`. Fix any mismatch before going further.
6. Toggle price cases and scenarios in a copy, recalc, and confirm the workbook still ties to the engine.
7. `charts.py`; feed memo numbers from the recalculated workbook (memo_nums.json), never typed; `node memo.js`; `post.py`; render PDF after installing brand fonts (`ora-brand-fonts`); check `pdffonts` shows only EB Garamond / DM Sans / IBM Plex Mono.
8. Run `acquisition-underwriting/scripts/memo_tieout.py` (advisory). Resolve real CONFLICT/UNTIED rows (stale figures after a re-solve are the usual catch); pattern false-matches on DSCR/LTV/occupancy labels are known.
8a. JV or partner structures: `python jv/jv_refresh.py --deal deal.json --engine engine.py --out DIR [--price P]`. A price change regenerates both JV workbooks and memos; never hand-edit memo text. `jv_render.py` fails on any typed figure or any `${...}` in a plain string; run the same lint on the main memo body.
8b. Bundle the deal into the kit at `deals/<token>/` (deal.json, pipeline.json, charts_static/, w/) so every later revision is `python revise.py --deal-dir deals/<token>`. On the laptop VM first install brand fonts (`ora-brand-fonts`) and `pip install --user numpy_financial` once.
8c. Next version of a bundled deal: `python bump_version.py --deal-dir deals/<token> --prev-run <run-root>/<token>` (the folder of the last `revise.py` run). It snapshots deal.json to `history/deal_vN.json`, bumps `meta.version`, carries the last workbook forward as the new base, and writes every vN+1 script from the vN ones: attribution vN → vN+1 is computed from the snapshot, the workbook patch writes every mapped input from deal.json, and the memo gets a "vN+1 changes" section. Then edit deal.json (the assumptions plus `revisions[0].summary` in Gabriel's words) and run `revise.py`. Write a one-off workbook or memo edit by hand only when a change is structural (a new tab, line or section); put it in the marked block of `pN+1.py` / `vN+1_patch.py`. If the gate fails, a figure is hard-coded somewhere (12/05 test: the OpEx tab insurance line): link it to its source, never override the check.
9. Deliver: run `release_gate.py` (or `revise.py`, which runs it); fix any FAIL (workbook format problems with `xlsx_format_fix.py`) before release. Model `ORA. Underwrite_[Property]_[MMDDYYYY].xlsx`, memo `ICMemo_[Property]_[MMDDYYYY].docx/.pdf` in the deal subfolder with no version suffix; `release_version.py` / `apply_release.sh` moves the superseded file to `archive/` with its `_vNN` (never delete). Sync Notion with `deal_sync.py` (dedupe first; never write the First Sighting fields; append the RE-SOLVED walk line; keep the decision-time Walk Price). Write a project doc under `claude/deals/`.

## Kit tools added 12/05/2026
- `mf_lease_audit.py` (lease concession audit; proven 28/28 against a hand audit on 3930 Georgia).
- `concessions_tab.py` (Concessions tab: history plus a live forward schedule feeding Pro Forma row 44 and Model Check #26; rebuilt every version by `bump_version.py`).
- The engine supports renewal concessions (`ren_conc_mo`, `ren_conc_term`; default none).

## Known gaps
- No MF row in RCT v03: replacement cost is PROVISIONAL USD 240K/unit POINT ex-land for 2-story wood frame; basis floor is reported, not decision-grade.
- Stage 2.3 concentration needs the live Master Workbook in `Business\Property Financials` (connect that folder).
- Agency/HUD debt scenarios: reuse `ora_mf_debt.py` from the 3930 Georgia pipeline when asked.