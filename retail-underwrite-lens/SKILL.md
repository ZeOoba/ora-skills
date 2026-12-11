---
name: "retail-underwrite-lens"
description: "Use when underwriting a retail strip or neighborhood center under ORA acquisition-underwriting FULL mode (Stage 2.9 alt-asset track) and the model needs the retail lens tabs: rent-basis cases, required-rent solve, rent grid, rent-normalization scenario, outlot option, comp-implied income value."
---

# Retail Underwrite Lens — template (v1.4)

**Gate first (v1.1, Gabriel 2026-10-29):** run this lens only when the retail asset qualifies under `acquisition-underwriting` Stage 0 Gate 6 — **land-heavy quasi-IOS with land ≥40% of all-in basis** — or when Gabriel explicitly asks for a full retail underwrite. Otherwise stop at SCREEN depth: report GATE-FLAGGED, the land share and its source, and deprioritize.

**No ground leases (v1.2, Gabriel 2026-10-30):** ORA never acquires a ground lease. Before any lens work, confirm the sale is fee simple. A leasehold (improvements on ground-leased land) is excluded outright: do not run the lens, do not rank it, and list it only under exclusions. A listing whose sale conditions say "on ground lease" stays excluded until the broker or title confirms fee simple.

Layers on `acquisition-underwriting`. The industrial Basis/Yield/IRR floors stay the governing test; these tabs are lenses reported beside them. Origin: Pursuit P-31 (Madison WI retail), 2026-10-01, built by hand over three revisions. Build in this order so nothing is rebuilt.

## Tabs and sections

1. **Rent Roll** with printed Rent/SF, computed Rent/SF, implied base (printed x SF) and the per-suite gap, plus aggregate gap. Run rent-roll-qc Step 0A first.
2. **Rent-basis cases (formula-linked, live engines):** Base (roll base plus separate recoveries), Case A (roll all-in, no separate recoveries), Case K (P&L collected base plus recoveries). Each shows PGI rent, stabilized NOI, going-in cap, yield on cost, walk price (8% yield on cost), gap to ask, and levered/unlevered IRR and equity multiple at ask and at its own walk price from full re-levered engines. Default price-watch ceiling = evidence-weighted case.
3. **NOI bridge** from 2025A normalized NOI to stabilized NOI with a zero-tie to `Cash Flow Base`, and the share of stabilized NOI resting on any unverified rent-roll gap.
4. **Required-rent solve:** blended gross rent per leasable SF that clears 8% yield on cost at the ask, holding ORA's vacancy, management, reserves and reassessed tax. Plus a USD 11-USD 15 rent grid (NOI, cap, yield on cost, price clearing 8%).
5. **Rent-normalization scenario:** capture percentage (default 50%) of the gap to a labelled [EST] target gross rent, phased over Years 2-4, with renewal TI and no LC; full engine at ask and at walk; walk price with uplift counted as NOI (labelled lens ceiling, not base).
6. **Outlot option:** NNN rent low/mid/high, value at an outlot cap, all-in cost including site work, net value creation, yield on cost. Option value only; flag entitlement, parking ratio and stormwater as unverified.
7. **Stage 2.9 income value:** comp-implied value at the market cap band, $/SF comp band, ask vs each; side-by-side with the industrial-floor lens.
8. **Trade area and traffic table** from the OM, verified against the OM image (road labels are easily mislabelled).
9. **Retail replacement-cost caveat:** RCT v03 is an industrial proxy; require insurance or contractor verification pre-LOI.

## Where each piece goes (v1.4: acquisition-underwriting v4.72 layout)

The workbook is `acquisition-underwriting` layout v2 (`references/model-layout-v2.md`) and the memo is IC memo format v3 (`references/ic-memo-format-v3.md`). The lens adds to them and never replaces a standard tab or section.

**Workbook (layout v2):**
- **Rent Roll (item 1):** the extra columns go in the Rent Roll / Lease-Type Register block on `Property & Leases`. A retail roll is usually longer than the 12 rows the standard map leaves, so move `OpEx & Carrying Cost` down with the `extra` offset that the layout reference's "Rent roll space" note describes.
- **Rent-basis cases (item 2), variant cases and the rent-normalization scenario (item 5):** Base is `Cash Flow Base`. Every other case is a live block on `Scenarios`, listed in its summary and in the `Scenario Viewer` dropdown. Label the rent-normalization block as a lens ceiling, never the Base.
- **Items 3, 4, 6, 7 and 8:** a `Retail Lens` tab placed after the nine standard tabs, as Cost Seg, State Tax, Financing Scenarios and HBU are. Every status cell on it gets `pass_fail_cf`.
- **Dashboard:** its KPI tiles and floor-test table stay the industrial floors. No lens figure goes on a tile or in the floor-test table.

**IC memo (format v3):**
- **§1:** report the Gate 6 flag as the exception. When the rent-roll gap or the vacant box decides the deal, make it the §1D topic.
- **§4 Market:** the trade area and traffic table (item 8), and the Stage 2.9 comp-implied value and $/SF comp band (item 7) with the sale comps.
- **§5 Tenancy and leases:** the rent-roll gap, the Lease-Type Register, ROFR, ROFO and option footnotes, and the share of stabilized NOI resting on an unverified gap.
- **§6 Financial analysis:** the rent-basis cases side by side, the NOI bridge, the required-rent solve and rent grid, the rent-normalization scenario labelled as a lens ceiling, and the Stage 2.9 income value beside the industrial floors.
- **§9 Value-add:** the outlot option (item 6).
- **§10 Replacement cost:** the RCT caveat (item 9).
- **§12A Questions for the Broker:** questions on the rent-roll gap. Fee simple is confirmed before any lens work (the no-ground-lease rule above), so it is never an open question here.

## Variant: credit tenant + vacant box (v1.1, from the Louisville retail deal, 2026-10-29)

When the roll is one credit tenant plus a large vacant suite, replace the Base / Case A / Case K rent-basis cases with **Base (doctrine), Evidence (documented marketing history: downtime, achieved/asking rent, retail-TI USD 25/SF [EST]) and Tenant-Dark (credit tenant does not renew at its next expiry)**. Apply the Lease-Up evidence override (Base downtime = MAX(9 mo, months marketed ÷ 2)). Report: share of stabilized NOI resting on the vacant suite; the credit tenant's income alone at its remaining-term cap band (Boulder Group term bands); and the nearest asking prices for comparable half-vacant centers, which usually sit below executed stabilized-center comps.

## Rules

- No retail deduction in scoring when the user says so; report Gate 6 as a flag.
- Static values are allowed only as labelled cross-checks; any IRR quoted in a lens must come from a live engine.
- Keep Base, Case A and Case K visible in memo §6; never present only the most favorable.
- Rent-roll footnotes (ROFR, ROFO, options) and landlord-pays vacancy codes go in the tenant table and the carry term.
- **Lease-Type Register (v1.3):** the tenant table carries each suite's lease type and recovery ratio vs pro rata per acquisition-underwriting STAGE −1 Rule 15 (v4.64), and every rent-basis case that carries separate recoveries (Base, Case K) models them suite by suite at those ratios. Case A stays all-in, with no separate recoveries line; there the register only labels each suite's lease type. Retail leases often carry CAM caps, gross-ups, anchor exclusions or fixed CAM; record each one, and never apply one building-wide NNN percentage.
- Before delivery, the workbook and memo pass the `acquisition-underwriting` release gate: recalculation with 0 errors, tie-out, format lint, and the memo page check with `--v3-required`. That is `scripts/release_check.py`, or in a kit run ora-mf-kit `release_gate.py` plus `scripts/docx_page_check.py <memo> --v3-required`, because the kit gate does not yet pass the v3 flag itself. Then render the memo and scan it for stale figures.

## VERSIONING

- v1.4 (2026-12-11): placement only. The lens now says where each piece goes in `acquisition-underwriting` v4.72's workbook layout v2 and IC memo format v3. The rent roll goes on `Property & Leases`, the cases go on `Scenarios`, the remaining items go on a `Retail Lens` tab after the nine, and each memo item has a section. The release-gate rule replaces a duplicated recalculation line. Gabriel in-turn 2026-12-06: "update those two skills after the merge". No case, solve, threshold, rule or governor constant changed.
- v1.3 (2026-12-01): tenant table and the rent-basis cases with separate recoveries (Base, Case K; Case A stays all-in) carry the acquisition-underwriting v4.64 Lease-Type Register (lease type and recovery ratio per suite; RE-4.64-1; Gabriel in-turn 2026-12-01). No governor constant changed.
- v1.2.1 (2026-11-14): Wording only: dollar figures in the body now read "USD n" with no dollar sign before a digit, because a skill invoked with arguments has every dollar-digit sequence in its body replaced by an argument token (`tools/lint_skill_dollar_args.py`). No value, rule, threshold or constant changed.
- v1.2 — 2026-10-30 (Gabriel): "No ground leases" rule at the top of the body; its changelog line was missing and is restored here 2026-11-14.
- v1.1 — 2026-10-29 (Gabriel, in-turn; landed 2026-10-30 from runtime-cache capture PR #180): gate-first rule (run only when the retail asset qualifies under `acquisition-underwriting` Stage 0 Gate 6 as land-heavy quasi-IOS, land ≥40% of all-in basis, or on Gabriel's explicit ask; `acquisition-underwriting` v4.40) and the credit-tenant + vacant-box variant (Base / Evidence / Tenant-Dark cases), from the Louisville retail deal. No governor constant changed.
- v1.0 — 2026-10-01, template built by hand from the Pursuit P-31 (Madison WI retail) FULL run (three revisions). Authored in the Cowork runtime cache; first captured 2026-10-16 (PR #122, closed without landing) and committed to the repo with v1.1.
