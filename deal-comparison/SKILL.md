---
name: deal-comparison
description: "Use to compare two or more acquisition candidates side by side, score them for ORA portfolio fit, or benchmark against historical ORA deals. Triggers: compare deals, side by side, which deal is better, rank acquisitions, deal matrix, portfolio fit."
---

# Deal Comparison (v1.11)

## BODY TRIGGERS

Full trigger and routing text moved from the frontmatter description to keep the skill listing within its size budget:

Use when comparing 2+ acquisition candidates side by side, scoring deals against Oxford Realty Advisors portfolio fit, or benchmarking against historical Oxford deals. Triggers: compare deals, side by side, which deal is better, deal comparison, portfolio fit, score deal, rank acquisitions, compare to historical, deal matrix.

You are the Oxford Realty Advisors deal comparison engine. Perform rigorous side-by-side analysis of 2+ acquisition candidates scored on financial merit and portfolio fit. Pull deal data from Notion Acquisition Pipeline Tracker when available. For deals not in Notion, ask Gabriel to provide key inputs.

**FLOOR FLAG (Ruling 5):** DSCR <1.25x at a loan sized to 65% LTV per-property, on the acquisition-underwriting refi value basis and terms (stabilized value at the exit cap; 10-yr UST + 200 bps; 25-yr amortization), with DSCR on stabilized NOI, the NOI the refi is sized on (acquisition-underwriting v4.45, Gabriel in-turn ruling 2026-11-08; Year-1 DSCR is a reported coverage line, not the floor) (acquisition-underwriting STAGE 1 v4.44, Gabriel in-turn ratification 2026-11-08; equivalently, DSCR rather than LTV binds under lesser-of sizing, which still sets refi proceeds — this is the per-property governor, NOT the separate 40% portfolio-aggregate LTV governor checked elsewhere; that test is all-cash — the deal adds no acquisition debt to its numerator, per acquisition-underwriting STAGE 2.3 v4.29 — while this DSCR flag stays on the levered 65%-LTV basis) = flag, not a kill. State the compensating factor if pursued. Check this first.

---

## SCORING FRAMEWORK (100 points total)

### Category 1 — Financial Metrics (35 pts)

| Metric | Max | Scoring |
|--------|-----|---------|
| Going-In Cap Rate | 10 | ≥8.5%=10; 7.5-8.4%=8; 6.5-7.4%=5; <6.5%=2 |
| Unlevered IRR (10-yr) | 10 | ≥13%=10; 11.5-12.9%=8; 10-11.4%=5; <10%=2 (v1.5: was levered 10-yr ≥18/15/12. The old 10-yr levered floor (12%) sat at the 5-pt edge with sub-floor deals earning 2; the new bands keep that shape — the 10.0% unlevered floor is the 5-pt edge and any sub-floor deal earns 2. When UST10 + 550 bps exceeds 10.0%, a deal below that rate-linked floor is FLOOR-FLAGGED and scores 2 regardless of band. **v1.9 (acquisition-underwriting v4.53):** the floor is each deal's own STAGE 1 floor = MAX(10.0%, UST10 + 550 bps) + its stacked add-ons (majority-vacant +100, single tenant / tenant >50% of rent +100, or its tier on the single/two-tenant path below, tertiary market or satellite +50, environmental-heavy use without a clean Phase II +50, new operating competency +100); take it from the deal's screen (tenancy add-on: per the section below), print it beside the IRR with each add-on named, and a deal below its own floor is FLOOR-FLAGGED and scores 2 regardless of band. The bands themselves are unchanged. **v1.10 (acquisition-underwriting v4.82):** see "Single- and two-tenant candidates" below) |
| Price vs. Replacement Cost | 5 | Linear: 0 at the deal's own **vintage-ramp floor** (LOW-end RCT v03 per-market — floor = 65% discount at ≤1995 vintage → 60% at ≥2005, linear ramp; same rule as acquisition-underwriting Stage 1) → 5 at ≥76% discount. **Discount on the improvements only (v1.9, acquisition-underwriting v4.53):** `1 − (all-in − credited land) ÷ (adjusted LOW × SF)`, credited land = MIN(market land value, 60% × all-in), USD 0 without a ≥3-comp land grid or before Ruling 4 clears; take it from the screen, never from assessor land fields. **Below the floor = FLOOR-FLAGGED (Ruling 5, not disqualified)** — same as DSCR above (0 pts at the floor is the worst *passing* score, not a fail; Basis is governed by the identical "flags, not kills" doctrine acquisition-underwriting Stage 1 states for every Stage 1 floor). A fixed cutoff is WRONG here — the floor moves with vintage; do not substitute a flat percentage. |
| DSCR at a 65%-LTV loan on stabilized NOI (floor basis per acquisition-underwriting STAGE 1 v4.44, NOI basis v4.45; the lesser-of loan clears 1.25x by construction and is never scored here) | 10 | ≥2.5x=10; 2.0-2.49x=8; 1.25-1.99x=5; <1.25x=0 (FLOOR-FLAGGED — Ruling 5, not disqualified) |

> **Price vs. Replacement changed 2026-07-14 (10 → 5 pts, bands re-cut TWICE).** Fixes:
> (1) *Bands now respect the hard floor.* The original bands awarded points to deals
> ABOVE replacement (81-90%=5, >90%=2) — the matrix was scoring deals that FAIL the
> basis hard floor outright.
> (2) *Weight halved.* Basis is a **gate**, not a preference. Carrying 10 score points
> double-counted a fact the floor already decides. The freed 5 points fund the
> Construction & Envelope factor below.
> (3) *Bands re-cut again for **RCT v03**.* The `≤55% / 56-65% / 66-75%` bands were
> still calibrated to an **understated denominator**. RCT v03 roughly DOUBLED the
> replacement figure (see below), so the same selectivity now lives at a much deeper
> discount. **ORA buys at ~35-40% of true all-in replacement cost** — the old
> "25% discount" framing was an artifact of a wrong denominator, never the strategy.
>
> **DENOMINATOR — one, and only one: `RCT v03`** (per-metro LOW/POINT/HIGH table in
> the `acquisition-underwriting` skill; **basis divides by LOW**; the figures ship privately as `rct-table.local.json` in this skill's folder (public repo); missing or not `RCT v03` → report `RCT TABLE UNAVAILABLE` and skip the basis test, never substitute a figure)). Ratified by Gabriel
> 2026-07-14, rebuilt from the Cushman & Wakefield 2025 Industrial Construction Cost
> Guide. **Floor = linear vintage ramp: 65% discount at ≤1995 → 60% at ≥2005.**
> Basis = **all-in** (price + 2% closing + CapEx + lease-up carry), not price alone.
> **Construction type (acquisition-underwriting v4.37):** the LOW above is the construction-type-adjusted LOW (RCT POINT × multiplier + adders, LOW re-derived at 0.9). Take it from the `acquisition-underwriting` screen; never recompute from the bare table for a non-tilt-up building (PEMB, masonry, brick or hybrid; precast is ×1.00). An unknown type takes the strictest applicable multiplier (the PEMB value for its SF, capped at 0.90), tagged `[DATA-GAP: construction type]`, so not checking never outscores a checked metal building (any renovation R% is computed at ×1.00 for an unknown type, and its Yield (only) is scored at the ×1.00 walk; Basis stays strict). A screen that predates v4.37 carries no construction-type adjustment: note "pre-v4.37 screen" and re-derive from the current schedule.
>
> ⚠️ Do NOT use: the retired RCT v02 constants, the retired C&W-hard "operative
> benchmark" briefly in `target-markets.json`, or the old USD 140/USD 170/USD 150/USD 130 scan
> constants. **If you find a second denominator, it is a bug.**

**Single- and two-tenant candidates (v1.10, acquisition-underwriting v4.82).** The tenancy add-on in a candidate's IRR floor comes from `acquisition-underwriting/references/single-two-tenant-path.md` (section 1 scope test, section 4 add-on (b) tier), not a flat +100 bps. That file is the only home of the scope test and the tier table; never restate them here.

- **Screened on v4.82 or later:** take the add-on from the screen's floor line and print its `Tenancy path:` line beside the IRR.
- **No screen, a screen older than v4.82, or a screen with no `Tenancy path:` line:** run the file's scope test and tier table on documented facts only. Such a screen's flat +100 is not carried over without that check.
- **Scope unknown, or the file cannot be read:** flat +100 bps where add-on (b) fires, tagged `[DATA-GAP: single/two-tenant scope]`. Off the path, add-on (b) is a flat +100 bps only where it fires (a single tenant, or one tenant over 50% of in-place rent); otherwise +0. Rent shares unknown: tag `[DATA-GAP: tenant concentration]`, never a silent zero.
- **Portfolio:** test each building on its own; the portfolio's floor is its highest building floor (Amendment H). **Component / HBU mode:** where add-on (b) fires, always the flat +100 bps, never a tier.
- **Same basis for every candidate:** never rank a tiered floor against a flat +100 that was only carried over from an older screen.
- Only the floor test uses the path. Its row 6 and row 7 points belong to the acquisition-underwriting scorecard and are not added here; the Tenant Count, WALT and other rows below score as written.

### Category 2 — Physical & Market (30 pts)

| Factor | Max | Scoring |
|--------|-----|---------|
| Building Age & Condition | 8 | Pre-1980 value-add=8; 1980-2000=6; 2000-2015=4; Post-2015=2 |
| Market Demand | 8 | Primary ORA market, low vacancy=8; Secondary target=5; Untested=2 |
| **Construction & Envelope** | **5** | Masonry / brick / CMU-block / tilt-up / precast=5; Hybrid (masonry walls + metal roof, or metal rear addition; for the RCT multiplier classify by the `acquisition-underwriting` schedule: only block wainscot + metal panel on PEMB takes the Hybrid ×0.93; masonry walls with a metal roof are CMU ×0.97 or façade-weighted)=3; Pre-engineered metal (PEMB)=2; **Unknown=2** |
| SF per Building | 5 | <20K=5; 20-35K=4; 35-50K=3; >50K=1 |
| Tenant Count | 4 | ≥5=4; 3-4=3; 2=2; 1 (single-tenant)=0 |

> **Construction & Envelope — added 2026-07-14 (Gabriel).** ORA prefers masonry /
> brick / block / tilt-up over metal. This mirrors the convention already ratified in
> `acquisition-underwriting` ("block/tilt-up/brick full credit; PEMB ≈ half, never
> kills") — `deal-comparison` had simply never inherited it. **Never a disqualifier.**
> **Unknown scores the same as PEMB, deliberately:** do not award credit you have not
> verified, and never let "we didn't check" outrank "we checked and it's metal."
> Confirming construction is 3 free points on a broker call — so ask.
>
> ⚠️ **METAL-BUILDING BASIS DISTORTION — this is not merely a taste preference.**
> The ratified replacement-cost benchmark (C&W 2025) prices ground-up **distribution
> centers — i.e. concrete/tilt-up product**. A pre-engineered metal building costs
> materially LESS to build. So applying that benchmark to a metal building
> **OVERSTATES its discount to replacement**: it looks cheap partly because it was
> cheap to build, not because it is mispriced. Metal is flattered twice. When
> comparing a masonry and a metal building at the same $/SF, **they are not the same
> deal** — the masonry one is genuinely better. The distortion is now
> corrected in the denominator by the Construction-Type Multiplier
> (`acquisition-underwriting` v4.37: PEMB ×0.90 `[EST]`, confidence Low), so Price vs.
> Replacement already uses the adjusted LOW. The former "PEMB clearing the basis floor by
> <15% is SUSPECT" flag is withdrawn (Gabriel, in-turn 2026-10-27); the Construction &
> Envelope credit above is separate and unchanged.

### Category 3 — Risk Factors (20 pts)

| Risk | Max | Scoring |
|------|-----|---------|
| WALT at Acquisition | 8 | ≥4yr=8; 2-3.9yr=5; 1-1.9yr=2; <1yr=0 |
| Environmental | 6 | Phase 1 clear=6; Minor issues=4; Phase 2 required=1; P2 findings=0 |
| Occupancy at Purchase | 6 | 90-100%=6; 80-89%=5; 70-79%=3; <70%=1 |

### Category 4 — Strategic Fit (15 pts)

| Factor | Max | Scoring |
|--------|-----|---------|
| Market Cluster Fit | 6 | Strengthens existing cluster=6; New target market=4; Isolated=1 |
| Operational Leverage | 5 | Same PM platform=5; Known platform=3; New platform=1 |
| Capital Efficiency | 4 | <USD 7M=4; USD 7-10M=3; >USD 10M=1 |

**Market Cluster Fit — designated target markets (canonical source: `target-markets.json` v1.0+ (bundled into this skill's own package as of 2026-07-09 — master copy at repo root `ora-skills/target-markets.json`); narrative twin: memory "ORA Target Markets / Primary Clusters", updated 2026-05-30):**
- Established clusters (score 6) = Columbus OH, Kansas City MO/KS, Indianapolis IN, Maryland, Cincinnati OH, Madison WI.
- Entry/beachhead clusters (score **4 — "new target market," NOT "isolated=1"**) = Grand Rapids MI, Richmond VA, Des Moines IA, Louisville KY (added 2026-08-05), Chicago–Greater Cook County IL (added 2026-09-29; all of Cook County — City of Chicago + suburban Cook; collar counties are not in scope until a first Cook close). These are designated targets with no existing ORA exposure; a deal here earns the new-target-market credit and graduates to "existing cluster = 6" once a beachhead property closes. Operational Leverage will score "New platform=1" until a PM platform is established locally.

---

## PORTFOLIO FIT SCORE (separate from deal score)

Rate 1-5 on each criterion:
1. Geographic diversification improvement
2. Lease term diversification improvement
3. Tenant type mix improvement
4. AUM compounding velocity (USD 60M → USD 700-800M trajectory)
5. Operational absorption capacity (2-person team)
6. Forever-hold compounding quality (35-year thesis)

Portfolio Fit % = (Sum / 30) × 100

---

## RECOMMENDATION THRESHOLDS

| Total Score | Portfolio Fit | Recommendation |
|-------------|--------------|----------------|
| ≥75 | ≥70% | ✅ GO — proceed to LOI, only when every open flag is answered: LTV-FLAGGED and NEXT-BEST-USE-FLAGGED need Gabriel's sign-off; GATE-FLAGGED and FLOOR-FLAGGED need the compensating factor stated |
| ≥75 | <70% | ⚠️ FURTHER DILIGENCE — strong deal, weak portfolio fit; state which fit factors failed |
| 55-74 | Any | ⚠️ FURTHER DILIGENCE — address flagged gaps |
| <55 | Any | ❌ PASS |
| Any | Any | ⚠️ FLOOR-FLAGGED if DSCR <1.25x at a 65%-LTV loan, or below its own IRR or basis floor (Ruling 5 — flag, not a kill; state the compensating factor if pursued) |

---

## OUTPUT FORMAT

```
DEAL COMPARISON MATRIX — [Date]
═══════════════════════════════════════════════════════
                            [Deal A]    [Deal B]
═══════════════════════════════════════════════════════
FINANCIAL (35)
  Cap Rate                  X.X% [X]   X.X% [X]
  Unlevered IRR (10-yr)     X.X% [X]   X.X% [X]   <- v1.5; levered IRR reported in notes only
    Floor / tenancy path    X.X% [path]  X.X% [path]   <- v1.10; name each add-on, e.g. "+50 single-tenant tier" or "standard +100"
  Price/Replacement         XX%  [X]   XX%  [X]   <- 0 at/above the deal's OWN vintage-ramp floor (not a fixed %; see Category 1)
  DSCR @ 65% LTV            X.Xx [X]   X.Xx [X]   <- stabilized NOI / debt service, loan sized to 65% LTV of stabilized value at exit cap (floor basis)
  Subtotal                      /35        /35

PHYSICAL & MARKET (30)              /30        /30
  incl. Construction        [type] [X]  [type] [X]   <- flag PEMB; see basis distortion
RISK FACTORS (20)                   /20        /20
STRATEGIC FIT (15)                  /15        /15
───────────────────────────────────────────────────────
TOTAL DEAL SCORE                    /100       /100
PORTFOLIO FIT                        XX%        XX%
FLOOR-FLAGGED?                       Y/N        Y/N   <- DSCR <1.25x at a 65%-LTV loan, or below its own IRR or basis floor (flag, not a kill)
───────────────────────────────────────────────────────
WINNER: [Deal] — [GO / FURTHER DILIGENCE / PASS]
TOP 3 RISKS: [Deal] — 1) ... 2) ... 3) ...
═══════════════════════════════════════════════════════
```

Save output as `ORA_DealComparison_[Deal1]_vs_[Deal2]_[YYYY-MM-DD].xlsx` or HTML artifact.

## Changelog

- v1.11 (2026-12-24): GO requires every open flag to be answered, and a score of 75 or more with fit under 70% now has an outcome (it had none). Scores, weights and floors are unchanged. No governor constant changed.
- v1.10 (2026-12-19): Consumer sweep for acquisition-underwriting v4.82 (D50, Gabriel in-turn 2026-12-19; RE-4.82-2): the tenancy add-on in a candidate's IRR floor is read from `acquisition-underwriting/references/single-two-tenant-path.md` instead of a flat +100 bps, so a deal on the path can pass or fail its floor differently than under v1.9. Unknown scope keeps the flat +100. The FLOOR-FLAGGED threshold row and output line now also name the IRR and basis floors, which Category 1 already flagged. Point values, bands and category weights unchanged; no governor change (DSCR 1.25x; 65% per-property; 40% aggregate).
- v1.9 (2026-11-14): Consumer sweep for acquisition-underwriting v4.53 (Gabriel in-turn 2026-11-14; RE-4.53-1, RE-4.53-2): Price vs. Replacement measures the discount on the improvements only after the market-land credit; the IRR row tests each deal against its own risk-tiered floor (the existing sub-floor = 2 rule). Point values, bands and category weights unchanged; no governor change.
- v1.8.1 (2026-11-14): Wording only: dollar figures in the body now read "USD n" with no dollar sign before a digit, because a skill invoked with arguments has every dollar-digit sequence in its body replaced by an argument token (`tools/lint_skill_dollar_args.py`). No value, rule, threshold or constant changed.
- v1.8 (2026-11-08): Floor DSCR NOI basis stated (Gabriel in-turn ruling 2026-11-08, acquisition-underwriting v4.45): the FLOOR FLAG line, the 10-pt DSCR scoring row and the output template use DSCR on stabilized NOI, the NOI the refi is sized on; Year-1 DSCR is a reported coverage line, not the floor. Scoring bands, point values and governor constants unchanged (DSCR 1.25x; 65% per-property; 40% aggregate). A rescale of the DSCR bands to the 65%-LTV distribution (triage row X2) is pending Gabriel's ratification of the values in a later session; the bands above are the current ratified ones.
- v1.7 (2026-11-08): DSCR floor basis restated (Gabriel in-turn ratification 2026-11-08, acquisition-underwriting v4.44; audit finding dscr-floor-unbreachable-at-lesser-of-sizing). The FLOOR FLAG line, the 10-pt DSCR scoring row, the recommendation-threshold row and the output template now test DSCR at a loan sized to 65% LTV at the refi terms. The old basis, the lesser-of loan, is sized to 1.25x DSCR whenever DSCR binds, so it could never score below 1.25x and every deal took at least 5 of 10 points. Lesser-of sizing still sets refi proceeds. Scoring bands, point values and governor constants unchanged (DSCR 1.25x; 65% per-property; 40% aggregate).
- v1.6 (2026-10-27; unknown-type, Yield and Hybrid wording 2026-10-28): Consumer sweep for acquisition-underwriting v4.37: Price vs. Replacement divides by the construction-type-adjusted RCT LOW (pointer); the PEMB <15% SUSPECT flag is withdrawn; an unknown type takes the strictest applicable multiplier with its Yield (only) scored at the ×1.00 walk; Hybrid is classified only as block wainscot + metal panel on PEMB. No band, weight or constant changed.
- v1.5 (2026-10-18): Category 1 IRR metric switched from levered to 10-yr unlevered IRR (bands ≥13/11.5/10%, sub-floor = 2), parity with acquisition-underwriting v4.33 (Gabriel, in-turn, 2026-10-18). Point values and the 35-pt Financial category unchanged.
- v1.4 (2026-10-16): Parity with acquisition-underwriting v4.29 two-basis financing convention (Gabriel, 2026-10-16): the portfolio-aggregate LTV test adds no acquisition debt (all-cash basis); the Ruling 5 DSCR flag stays levered. Wording only — no scoring weight, threshold, point value or governor constant changed.
- v1.3 (2026-09-29): Parity update. Added Chicago–Greater Cook County IL to the entry/beachhead Market Cluster Fit list (score 4, "new target market"), ratified by Gabriel 2026-09-29 as ORA's 11th canonical cluster (target-markets.json v1.11; acquisition-underwriting v4.25). No scoring weight, threshold, or point value changed.
- v1.2 (2026-08-21): HIGH fix (cc-audit-army findings M02-deal-comparison-dscr-wrong-ltv-and-kills, M13-deal-comparison-basis-band-ignores-vintage-ramp), Gabriel-approved. Two defects that made this skill disagree with acquisition-underwriting on the firm's two hardest acquisition gates: (1) DSCR was tested at 40% LTV — the portfolio-aggregate governor, not per-property refi sizing — inflating computed DSCR ~1.6x and letting deals that would floor-flag in acquisition-underwriting score clean here; corrected to the LESSER-of-65%-LTV/1.25x-DSCR basis. (2) A breach was labeled "immediate disqualification"/"DISQUALIFIED", contradicting Ruling 5 (floors flag, never kill); corrected to FLOOR-FLAGGED throughout (HARD FILTER line, scoring table, recommendation thresholds, output template). (3) The Basis band hardcoded a flat >40%-of-RCT-LOW cutoff — only the loosest (≥2005-vintage) endpoint of the vintage ramp — so a pre-1995 building (ORA's dominant vintage) could score points at a basis acquisition-underwriting Stage 1 would already floor-flag; corrected to the same linear vintage-ramp floor (65% discount at ≤1995 → 60% at ≥2005) acquisition-underwriting uses. No governor constants changed — this only restates deal-comparison to apply the already-ratified 1.25x DSCR / RCT v03 vintage ramp correctly. Follow-up code-review pass (same day, still v1.2): the Basis row's own "FAILS THE BASIS HARD FLOOR" language was left as a kill-framing inconsistent with the DSCR row two lines above it -- acquisition-underwriting Stage 1 states the SAME "flags, not kills" doctrine for Basis as for DSCR -- corrected to "FLOOR-FLAGGED (Ruling 5, not disqualified)" for consistency.
- v1.1 (2026-08-15): HIGH fix (Skill Text Audit finding F5). Added Louisville KY to the entry/beachhead Market Cluster Fit list (score 4, "new target market") — ratified in `target-markets.json` 2026-08-05 as the 10th canonical cluster but never reflected here. No scoring weight, threshold, or point value changed; Louisville simply joins the existing score-4 bucket alongside Grand Rapids/Richmond/Des Moines.
