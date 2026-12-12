---
name: cpa-reply-intake
description: "Use when ORA's CPA or any outside tax preparer replies with workbooks, schedules or tax guidance: file the originals, dump and record them, reconcile to prior analysis, update registers and open items."
---

# CPA reply intake (Taxes + Settlement Statements project) (v1.0)

Trigger: an email or screenshot from the preparer with attached .xls/.xlsx/.pdf (sale scenarios, depreciation/amortization schedules, trial balances, K-1s, estimates), or "add this from our accountant". Not for settlement statements (settlement-basis-extraction) or for drafting a reply (draft only; never send).

## 0. Orient
- Read `claude/README_SourceOfRecord.md` first. The workbook register (`Taxes Estimated + Returns\outputs\*_TaxAndBasisRegister_Workbook_vNN.xlsx`, highest vNN) wins over project docs.
- Find the prior analysis for the same property/topic with `project_search` (property name, entity, "sale", "basis"). Read it and the latest `ProjectReport_OpenItemsRegister_vNN.md`.

## 1. File the originals (source of record)
- Request access to `~/OneDrive - Oxford Capital Partners/Business/Taxes Estimated + Returns` if not connected.
- Save each attachment byte-for-byte to `<Entity folder>\<YYYY> CPA Workpapers\` (e.g. `<Property LLC>\2026 CPA Workpapers\`), keeping the preparer's file name (strip only characters the naming rule forbids). Never overwrite; add `_2` if the name exists.
- Verify with sha256 on the device after commit.

## 2. Dump the workbook
- Copy uploads into their own directory; read with `python3 -I`. For every sheet: values (pandas, header=None) AND formulas (openpyxl, data_only=False). Print full text of any truncated labels.
- Record the formula chain: which cells feed which (e.g. scenario cost = schedule cells + TB land). This shows what the CPA assumed (basis date, selling costs, aggregate vs asset-by-asset, rates).
- Tie every subtotal to the source tab (accumulated depreciation to TB, components to cost seg study). Any non-tie is a finding.

## 3. Write the record
New project doc `claude/YYYY-MM-DD_<Property>_CPA_<Topic>_v01.md`, also committed to `Taxes Estimated + Returns\outputs\`:
1. Source line: sender, date/time, subject, attachment names, filed path.
2. Status: which prior doc/open items it closes or supersedes.
3. CPA figures as given (tables), with assumptions listed explicitly.
4. Schedules (asset, PIS, method, basis, accum. prior, current, accum. ending, NBV), including other properties on the same entity schedule.
5. Email guidance restated in plain terms plus a "What this means" line (cash required, timing, §453(i) recapture, etc.).
6. Reconciliation table vs prior analysis: item | prior | CPA | effect | which to adopt. Run an independent cross-check in code where method differs (e.g. relative-FMV asset-by-asset vs aggregate) and state the dollar difference.
7. Questions for the CPA (numbered, specific, with figures).
8. Open items carried.

## 4. Update downstream records
- Prior analysis doc: add a "Superseded in part (date)" banner, strike closed open items; do not rewrite its analysis.
- `DepreciableBasisByProperty`: new version when tax schedules arrive; move rows from Ledger/Estimate to Tax; list ledger-vs-tax variances (pull the entity adjusted TB from `<Entity>\<YYYY> Tax Returns\` to compare).
- Open items register: add a dated "Update" section at top; adjust "Not in OneDrive" and question lists. Cite EXCEPTIONS numbers rather than renumbering.
- Other registers touched (1031 chain, entity register) only if the reply changes a fact in them.

## 5. Report
Reply: headline figures table, what changed vs prior analysis, questions for the CPA, files filed (paths). Offer an Outlook reply draft with the questions (draft only; Hard Invariant: no outbound send without in-turn confirmation).

## Rules
- Never alter the CPA's file. Never restate CPA numbers from memory; quote the dump.
- Mark judgments [SPECULATIVE]; flag tax positions the CPA did not address as questions, not conclusions.
- One fact, one home: numbers live in the new record; other docs point to it.

## Changelog

- v1.0 (2026-12-12): First repo version, landed from the platform copy (capture #340). Preparer, firm and entity names generalised because this repo is public. No procedure step changed.
