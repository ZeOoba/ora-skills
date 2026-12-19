# PROPOSED — Single- and Two-Tenant Scorecard Amendment (2026-12)

**Status (v4.82, 2026-12-18): APPLIED as `references/single-two-tenant-path.md`, which governs; this file is provenance only.** v4.82 is ratified when Gabriel merges its PR (his in-turn yes). The applied text closes the S1 back-test gaps (the part C overlap and gaps, and the scope edges) with defaults marked PROPOSED DEFAULT there. Section 4 status at v4.82: item 1 pending (merge = ratification; part C can be split out on request); item 2 deterministic proxy only, supervised replay pending; item 3 done (S1 back-test, 0 of 5 verdicts changed); items 4-5 done (RE-4.82-1, RE-4.82-2); item 6 done (`ora_walk` tier and tests); item 7 no in-repo copy of row 6 or add-on (b) found outside `acquisition-underwriting` (command-center engine not checked); item 8 pending (Notion Decision Log and memory, after merge).

**Original status (superseded by the line above): PROPOSED — NOT APPLIED.** Nothing in this file changes a score, weight, floor, gate, governor or verdict. The Buy Box & Scorecard v1.1 in `SKILL.md` governs until Gabriel ratifies this proposal in-turn and a later version of `acquisition-underwriting` applies it with a changelog entry and Rule Evidence line. Scorecard weights are governor-class: they change only by Gabriel's in-turn ratification (and normally at the December back-test; see the IRR reporting note in STAGE 2).

- Written: 2026-12-18, `acquisition-underwriting` v4.79, Setup v4 lane D1.
- Why now: decision D23 (Gabriel, 2026-12-18, in-turn) sets the 2027 pace at about USD 10M over about 5 deals, preferring small single- or two-tenant industrial/flex. The current scorecard was calibrated for multi-tenant shallow-bay value-add and systematically under-scores the stabilized, credit-backed single- or two-tenant deal D23 asks for.
- Line references below are to `acquisition-underwriting/SKILL.md` at v4.79 on branch `setup-v4/doctrine`.

## 1. What in the current scorecard penalizes single- and two-tenant assets

| # | Where (SKILL.md v4.79) | Mechanism | Effect on a leased single- or two-tenant deal |
|---|---|---|---|
| 1 | Line 215, scorecard row 6 "Tenancy & Lease" (7 pts) | UPSIDE scoring: below-market rents and short WALT / MTM score HIGH | A long-term lease at market with a creditworthy tenant and a guarantor scores near 0 of 7, the opposite of what a stabilized credit deal is worth to a generational holder |
| 2 | Line 216, row 7 "Value-Add Optionality" (6, or 13 if vacant) | Credits lease-up, yard/excess land, subdivision | A fully leased single-tenant building has no lease-up and usually no subdivision optionality in the hold, so it scores low; a vacant building takes 13 |
| 3 | Line 228 onward, STAGE 2.1 Tenancy bear-mode | Halves the Tenancy upside points | Neutral for a deal already scoring near 0 on row 6; listed because a re-based row 6 must decide whether bear-mode still halves it |
| 4 | Line 186, STAGE 1 IRR floor add-on (b) | +100 bps for a single tenant or any one tenant > 50% of in-place rent | A two-tenant building with a 60/40 rent split carries the same +100 bps as a single-tenant building, whatever the credit, term or guaranty |
| 5 | Line 280, STAGE 2.5 item 7 (single-tenant conditional) and `references/dd-critical-and-pre-loi.md` line 15 | Any unknown in the four-part credit / true-net / single-date rollover / landlord-adverse-clause check caps the verdict at T2 WATCH | Correct as DD discipline; it is a ceiling, not a score. Not proposed for change |
| 6 | Line 362, Suite-Level Rollover & Credit Block, and `references/dd-critical-and-pre-loi.md` line 15 item (c) | Single-date expiry modeled at non-renewal, plus renewal probability by suite size | Correct pricing of the rollover cliff in cash flow (Yield and IRR); with item 4 it can double-count the same risk in the floor and in the cash flow |
| 7 | Line 218, clear/loading matrix | Clear-height and loading tests by unit size | Neutral; a single tenant is scored at its building size. Not proposed for change |
| 8 | Line 171, Gate 1 "Product" | Functional single-tenant ≤40,000 SF is "scored EQUAL to multi-tenant" | Product row is already neutral; the penalty sits in rows 6 and 7 and the IRR add-on |

Net: a stabilized single-tenant deal typically gives up most of row 6 (7 pts) and most of row 7 (6 pts), about 10–13 of the 55 Quality points, before any risk is priced, and then carries +100 bps on its IRR floor as well as the non-renewal case in its cash flow. Against the 75-point T1 band that is often the difference between T1 PURSUE and T2 WATCH.

## 2. Proposed change (tenancy scored on credit, lease term and guaranty)

Applies only to deals where one tenant, or two tenants together, hold 100% of in-place rent ("single/two-tenant deals"). Multi-tenant scoring is untouched. Total points stay 100 (Quality 55, Economics 45); no category weight moves for multi-tenant deals.

**A. Row 6 "Tenancy & Lease" (7 pts) — credit-based path for single/two-tenant deals.** Score rent-weighted across the tenants:

| Sub-factor | Pts | Scale |
|---|---|---|
| Tenant credit | 3 | `tenant-intelligence` credit read: investment-grade or equivalent 3; strong private credit with audited financials 2; small business with 3+ years of operating history 1; under 3 years or unknown 0 (`[DATA-GAP]`, never a silent score) |
| Remaining lease term at close | 2 | ≥7 years 2; 4–7 years 1; under 4 years 0 |
| Guaranty and security | 1 | Full corporate or personal guaranty, or deposit / letter of credit of at least 6 months' rent: 1; else 0 |
| Rent to market | 1 | In-place rent within ±10% of executed market comps 1; more than 10% above market 0 (rollover cliff); below market keeps today's upside credit (1) |

Bear-mode (STAGE 2.1) halves only the "rent to market" upside point on this path, not credit, term or guaranty.

**B. Row 7 "Value-Add Optionality."** Unchanged for multi-tenant deals. For single/two-tenant deals, add "re-tenanting / demising optionality at expiry" (demisable at natural column lines with doors and restrooms per the HBU layout rules) as a creditable item, so a building that can go multi-tenant at expiry earns the points a subdivision play earns today. No new points; same 6-point row.

**C. IRR floor add-on (b) (+100 bps).** Replace the flat trigger with a credit-tiered one for single/two-tenant deals: +100 bps when credit scores 0–1 under A or remaining term is under 4 years; +50 bps when credit scores 2 and term is 4–7 years; +0 bps when credit scores 3, or credit 2 with term ≥7 years and a guaranty. The non-renewal cash-flow case (Rollover Block, Stage 2.5 item 7(c)) stays in all cases. This is a floor change and so is also governor-adjacent; ratify separately from A and B if preferred.

**D. Unchanged:** Stage 2.5 item 7 (T2 ceiling on any unknown), the Rollover & Credit Block, the clear/loading matrix, Gate 1, every Stage 1 floor other than add-on (b), DSCR 1.25x, per-property LTV 65%, aggregate LTV 40%, verdict bands.

## 3. Expected effect

- A stabilized single-tenant deal with strong private credit, 6 years remaining and a guaranty moves from roughly 0–1 to 4–5 on row 6 (+4 pts Combined) and, under C, from +100 bps to +50 bps on its IRR floor (a higher walk).
- A single-tenant deal with weak credit or a short remaining term scores about where it does today (0–2 on row 6) and keeps +100 bps: the change rewards credit and term, not single tenancy as such.
- Multi-tenant shallow-bay scoring and walks do not move.
- Pipeline effect: more single/two-tenant USD 1–5M deals reach T1 PURSUE, consistent with D23/D24. Risk: over-paying for credit that later fails; mitigated by the unchanged Stage 2.5 item 7 ceiling and the non-renewal cash-flow case.

## 4. Ratification checklist (all required before applying)

1. Gabriel ratifies in-turn, separately for parts A+B (scoring) and part C (IRR add-on), with the date recorded.
2. Run `acquisition-underwriting-eval-harness` against the frozen SCREEN golden set; report every golden whose Combined, verdict or walk moves, with before/after. Any multi-tenant golden that moves is a defect.
3. Re-score at least the last 5 single- or two-tenant screens in the Deal Sourcing Log under both scorecards (side by side, no live price changed mid-deal) and show Gabriel the verdict changes.
4. Rule Evidence line: incidents (deals under-scored), expected loss, class (RATIFIED-JUDGMENT unless back-test data exist), testable metric (BackTestDataset: realized renewal and credit loss of single-tenant acquisitions vs underwritten), sunset at the December 2027 back-test.
5. Apply as a new `acquisition-underwriting` version: body edits to row 6, row 7 and the STAGE 1 add-on (b); changelog index row and `versions/CHANGELOG.md` entry stating explicitly that scorecard weights for multi-tenant deals, DSCR 1.25x, LTV 65% per property and 40% aggregate did NOT change.
6. Mirror the add-on change in `scripts/ora_walk` (`single_tenant` input becomes a credit/term input) with unit tests, and keep `tools/run_suite.sh` and `tools/run_skill_suites.sh` free of FAIL and SKIP.
7. Consumer sweep: `deal-comparison`, `verified-deal-recon`, `county-parcel-screen`, `owner-outreach`, `retail-underwrite-lens`, the screen packet schema and the command-center engine (refute-gated) for any copy of row 6 or add-on (b).
8. Record the decision in the Notion Decision Log, memory and this changelog (D36).
