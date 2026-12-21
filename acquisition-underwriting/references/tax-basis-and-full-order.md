# TAX BASIS SWITCH, AFTER-TAX TAB AND FULL-MODE ORDER (v4.78)

Added v4.78 (2026-12-17) from the entity-structure patch proposal (Gabriel, in-turn 2026-12-17: "Do these"). SKILL.md carries short stubs; this file is binding. No scorecard weight, floor, gate, governor (DSCR 1.25x, LTV 40% aggregate / 65% per property) or QC-gate rule changes.

**Tooling status.** The scripts named here were built in the proof-deal session (`engine.py` with its `tax_basis` switch, `engine_reset.py`, `tools/ora-v2-kit/after_tax_tab.py`, `after_tax_mirror.py`, `release_check.py`). They are NOT in this repo yet. Until they are merged here, build the same logic by hand, state in the memo that the helper was not available, and never cite a script as run when it was not.

## 1. TAX BASIS switch (UNDERWRITE and FULL, Inputs)

Two Inputs rows: `TAX BASIS` (Entity / Deed) and `Entity-structure appraised value`.

Year-1 tax = IF(TAX BASIS = Entity, entity-structure appraised value, price) x assessment ratio x effective rate.

- **Entity** = purchase of the seller LLC's interests. No deed is recorded, so the county appraisal stands. **Deed** = fee purchase; tax is reassessed at the price per the State Reassessment Matrix.
- Report both cases side by side, plus a reset-year case (the year the county reaches the price or a new value). The case that governs the walk stays the one the State Reassessment Matrix and `property-tax-timing` name; the switch never changes it by itself.
- Proof: on the proof deal (Ohio NNN, entity structure) the Entity case raised the walk by a five-figure amount (NNN pass-through; the tenant bears the tax). The effect on a non-NNN deal is the NOI effect, not a pass-through.
- This refines the SKILL.md statement that an entity purchase is "generally a BAD trade" in cyclical states: the Entity case can win on tax, but it still forfeits cost seg and 100% bonus (carryover basis) and assumes the entity's liabilities. Show both.
- **Memo must state the entity risks** `[verify with counsel]`: inherited liability; county revaluation (the appraisal stands only until the county moves it); exit buyers reset on a recorded deed; Ohio HB 126 on a recorded deed; title insurance does not impute the entity's history to the buyer.

## 2. After-Tax tab, live formulas (every FULL)

FULL workbooks carry an After-Tax tab with live formulas: unlevered federal plus state (Ohio in the proof). The reference implementation ties to its Python mirror to 6 decimals (7.4438% federal and 7.0448% Ohio at USD 1.5M). The levered after-tax return stays in the mirror until a levered block is added; the memo says so in one line. Method and cases remain in `cost-seg-tax-layer`; this tab never feeds the walk price.

## 3. FULL-mode order: checker before memo

1. Engine tie-out PASS (`uw_tieout.py`).
2. Dispatch `underwriting-checker` on the model and the engine only (no memo yet; pass `model` explicitly: Opus 5.6 for every financial model, never Fable; v4.79).
3. Resolve or record each finding in the model.
4. Build the memo.
5. Memo-to-model check (advisory lead list, `memo_tieout.py`; `underwriting-checker` stays the gate).
6. Independent verifier final pass on the finished memo + model (v4.79, D33): a separate agent that built neither, pinned at Opus 5.6, re-derives the headline numbers and checks sources; PASS is required before delivery and is recorded in Appendix A.
7. `release_check.py` / `release_gate.py`, then delivery to Gabriel.

Reason: on the proof deal the checker ran after the memo and found 5 stale workbook strings and 3 wording errors, which forced a rebuild. A memo-side correction after step 4 reruns steps 5 to 7.
