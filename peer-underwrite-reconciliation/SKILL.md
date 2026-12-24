---
name: peer-underwrite-reconciliation
description: "Use when the user supplies other LLM or third-party underwrites (ChatGPT, Gemini, Grok, broker pro formas) of a deal ORA has underwritten and asks to improve the IC memo and IRR model from them, or asks whether an outside Excel model (broker, seller, lender) is mechanically sound."
---

# Peer Underwrite Reconciliation (v1.3)

Purpose: extract what is valuable from outside underwrites without importing their errors, and use them as an independent check on ORA's own model. Origin: Pursuit P-31 (Madison WI retail), 2026-10-01 (ChatGPT, Gemini, Grok). The third reviewer exposed that ORA's own first-pass reading of the rent roll was wrong.

## Rules (Mode A)

1. **Read every document fully before planning.** Run `pdfinfo` on each. A Print-To-PDF producer or empty `pdftotext` means no text layer: render pages (`pdftoppm -png -r 110`) and read visually (acquisition-underwriting Stage -1 Rule 7). Use separate output filenames per document.
2. **Extract every figure into one table** (metric, each outside value, ORA live value, audit note). Outside figures are typed as inputs (blue); ORA values are live links to the model.
3. **Audit against source documents, not against ORA's prior conclusions.** Source = seller financials, rent roll, OM, county records, market reports. For each outside figure decide: ties to source / ties to source on a different basis / unsupported / contradicted.
4. **Convergence rule.** When two or more outside documents agree with each other and disagree with ORA, treat ORA's reading as the suspect until proven otherwise. Re-read the source column by column (see rent-roll-qc Step 0A) before labelling the outside figures errors. Never write "error" in an adopted/rejected ledger without testing the alternative reading.
5. **Re-run outside assumptions through ORA's cost structure.** Outside gross-rent or NOI claims usually omit vacancy, downtime, TI/LC, management fee, reserves, reassessed tax, or assume NNN recovery. Solve the rent or price that actually clears the floors (required-rent solve; price clearing 8% yield on cost) instead of arguing with their number. **Recoveries by tenant (v1.1):** compare each outside document's recovery assumption tenant by tenant against ORA's Lease-Type Register (acquisition-underwriting STAGE −1 Rule 15): lease type, recovery ratio vs pro rata, and recoveries USD/SF. A peer that assumes full NNN recovery on a suite the register shows as modified gross, capped or base-year is corrected on that suite, with the NOI effect stated.
6. **Replicate their returns.** Feed the outside document's own exit cap, rate, LTV and growth into the ORA engine. If the outside IRR does not reproduce, say so with both numbers. Test any quoted loan against the 1.25x DSCR governor on in-place and reported NOI, not just the outside NOI.
7. **Valuation-cap test.** Compare the outside valuation cap to the market cap the same document cites; quantify the value at the market cap using its own NOI.
8. **Corroboration is information.** Where an outside NOI or opex independently lands near ORA's, say so (triangulation).
9. **Deliverables.** (a) A Peer Underwrite Recon tab in the model: metric table, then ADOPTED and REJECTED / CORRECTED lists per document. (b) An IC memo appendix with the same ledger. (c) Any adopted lens (rent normalization, outlot option, rent-basis cases) built as formula-linked tabs, with live engines rather than static values where an IRR is quoted. (d) Updated broker request list, questions for Gabriel, and bid structure. (e) A short "What changed" block in memo §1 that states plainly any correction of ORA's own earlier text.
10. **Do not change the verdict by averaging.** The outside underwrites move ORA's inputs only where a source document supports them. Verdict, scorecard and governor constants are untouched unless an input genuinely changes.
11. **Version, never overwrite.** New model and memo versions; move prior versions to /archive/.

## Mode B: outside model integrity audit (v1.2)

Use when Gabriel supplies a broker, seller, lender or other third-party Excel model and asks whether it can be trusted, with or without an ORA underwrite of the same deal. Mode B checks the model's mechanics; Mode A (Rules 1–11) then judges its assumptions. Run B before A whenever the outside document is a live workbook.

1. **Work on a copy.** Never edit or recalculate the original; file it untouched in the deal folder. Recalculate the copy (LibreOffice headless) and compare its values with the cached values: any cell that changes on recalculation is a finding.
2. **Structural scan** (openpyxl, formulas and values loaded separately):
   - error values (`#REF!`, `#DIV/0!`, `#N/A`, `#VALUE!`), external links, broken named ranges, circular references and iterative-calc settings;
   - hard-coded numbers inside projection rows or totals (a constant where the row's neighbors hold formulas);
   - formula breaks across a row or column (R1C1 comparison: the one cell in a row that differs from its neighbors);
   - totals that do not foot to their components; hidden sheets, rows or columns that feed outputs.
3. **Real estate logic checks:**
   - NOI definition: no capex, TI/LC, reserves, debt service or depreciation above the NOI line; vacancy and credit loss present;
   - recoveries against the Lease-Type Register (Rule 5), not blanket NNN;
   - period consistency: monthly vs annual figures, the analysis start date vs rent-roll as-of, lease expirations and rent steps that land in the right month;
   - sign conventions on expenses and credits;
   - exit value on the correct NOI year (forward vs trailing), exit cap against going-in cap, selling costs deducted;
   - levered vs unlevered IRR labels match their cash flows; the loan sized on the model's own NOI tested against the 1.25x DSCR and 65% LTV governors (unchanged; report, never adjust).
4. **Integrity register.** A "Model Integrity" tab in the ORA copy: sheet!cell, issue, check family, severity (Breaks the output / Moves a headline figure / Cosmetic), and, where it can be computed, the effect on NOI, value and IRR after the fix. Corrections are made only in the ORA copy, each one listed.
5. **Verdict line.** "Mechanically sound", "sound after N corrections (headline IRR moves from X to Y)" or "not reliable: rebuild in the ORA engine". Then hand the corrected figures to Mode A, where Rules 3–10 still govern what ORA adopts.

Mode B output joins the Mode A deliverables (Rule 9) when both run; on its own it is the integrity tab plus a short memo to Gabriel. Draft only: a reply to the broker or lender about their model is a counterparty send and waits for Gabriel's in-turn confirmation.

## Output checklist

- Outside documents read in full (text layer or visual); no-text-layer files flagged.
- Figure table complete; every rejection has a tested alternative reading.
- Required-rent and price-clearing solves run; outside IRRs replicated or shown not reproducible.
- Debt-service governor test on any quoted loan.
- Ledger in the model and memo; corrections of ORA's own prior statements called out.
- Model recalculated with 0 errors; ties = 0; mirror check if a Python mirror exists.
- Memo rendered and scanned for stale figures.
- `acquisition-underwriting` release gate (`release_check.py`) passed on the new version.
- `underwriting-checker` dispatched with `model: opus` set explicitly; findings resolved. Without its PASS the memo is labelled DRAFT.
- `deal-log-refresh` run for the new version.

## Changelog

- v1.3 (2026-12-24): The re-issued model and memo need the release gate and an independent verifier PASS. No governor constant changed.
- v1.2 (2026-12-14): Added Mode B, an integrity audit of an outside Excel model (structural scan, real estate logic checks, integrity register, verdict) that runs before Mode A. Origin: a directory-plugin comparison found no ORA check of an outside model's mechanics. No governor constant changed.
- v1.1 (2026-12-01): Rule 5 compares peers' recovery assumptions tenant by tenant against the acquisition-underwriting v4.64 Lease-Type Register (RE-4.64-1; Gabriel in-turn 2026-12-01). No governor constant changed.
- v1.0: initial version.
