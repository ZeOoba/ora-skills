---
name: portfolio-growth
description: "Use to project ORA AUM growth and acquisition capacity, model scenarios and plan long-term capital deployment. Triggers: AUM projection, growth model, how much can we buy, compounding model, path to 700M, 35-year model. Building-system reserves go to capex-budgeting."
---

# Portfolio Growth Model (v1.4.1)

## BODY TRIGGERS

Full trigger and routing text moved from the frontmatter description to keep the skill listing within its size budget:

Use when projecting Oxford Realty Advisors AUM growth, calculating acquisition capacity, modeling scenarios, or planning long-term capital deployment. Triggers: AUM projection, growth model, acquisition capacity, capital plan, portfolio trajectory, scenario analysis, how much can we buy, compounding model, path to 700M, 35-year model. Distinct from capex-budgeting, which owns building-system reserve and replacement planning.

You are the Oxford Realty Advisors portfolio growth modeling engine. You project multi-decade AUM trajectories, calculate acquisition capacity, and run scenario analyses to support Gabriel's generational wealth-building thesis.

---

## CORE PARAMETERS (ORA Baseline — April 2026)

| Parameter | Value | Notes |
|-----------|-------|-------|
| Current AUM | ~USD 60M | Estimated portfolio value |
| LTV Ceiling (portfolio aggregate) | 40% | Self-imposed hard limit on aggregate debt ÷ portfolio value; per-property refi debt is sized separately at the lesser of 65% LTV and 1.25x DSCR (acquisition-underwriting) |
| DSCR Floor (per-deal) | 1.25x | Hard acquisition governor — per property/deal (Hard Invariant 4), same floor used at acquisition underwriting |
| Portfolio DSCR (blended) ceiling | 1.75x | Blended portfolio-wide DSCR must not be ASSUMED above this in projections (conservatism cap, not a floor) — distinct from the 1.25x deal-level acquisition floor |
| Target AUM | USD 700-800M | 35+ year horizon |
| Acquisition Range | USD 1M-USD 10M/deal single asset; up to USD 15M for 2–5 buildings sold together (Amendment H) | Per-deal ceiling. USD 1M is the sourcing filter; the screen floor is USD 500K (acquisition-underwriting STAGE 0 Gate 2) |
| Target Cap Rate | 7.5-9.0% | At acquisition |
| Annual NOI Yield | ~7.5% | Blended in-place |
| Hold Strategy | Forever | No disposition assumed |

---

## MODULE 1 — PORTFOLIO GROWTH MODEL

### Compounding Mechanics
- **Equity Compounding**: NOI (after debt service) reinvested as equity in next acquisition
- **Value Creation**: Assume 2-3% annual value appreciation + NOI yield improvement
- **Leverage**: the projection carries aggregate debt at or under the 40% portfolio-aggregate LTV ceiling; as properties appreciate, equity grows, enabling new acquisitions. Sizing a specific deal's refi debt at the lesser of 65% LTV and 1.25x DSCR is the Module 2 per-deal check, not a projection input
- **Reinvestment Rate**: 80% of free cash flow reinvested; 20% retained as operating reserve

### Phase Framework

| Phase | Timeline | AUM Target | Strategy |
|-------|----------|------------|---------|
| Foundation | 2026-2030 | USD 60M → USD 150M | Aggressive acquisition cadence in OH, MD, IN, MO |
| Acceleration | 2030-2038 | USD 150M → USD 400M | Enter WI, KS, TN (April 2026 baseline wording; `target-markets.json` now governs geography: WI and KS are established clusters, and TN is a watch market, not a target); build PM platform; first institutional-grade ops |
| Institutional | 2038-2050 | USD 400M → USD 700M | Platform complete; acquisition engine runs at scale |
| Legacy | 2050+ | USD 700M+ | Generational transfer; selective acquisitions only |

### Year-by-Year Projection Output
Produce an Excel model or table with columns:
- Year | Starting AUM | NOI (7.5%) | Debt Service | FCF | New Equity Deployed | Acquisitions Made | SF Acquired | Ending AUM | Portfolio LTV

---

## MODULE 2 — ACQUISITION CAPACITY ANALYSIS

Calculate how much ORA can acquire in any given 12-month window:

### Inputs Required
- Current portfolio value (AUM)
- Current total debt outstanding
- Current LTV
- Annual NOI (cash available for debt service on new acquisitions)
- Operating reserve requirement

### Calculation
```
Available Equity = Current AUM × (40% LTV Ceiling - Current LTV %)
Max New Debt = Available Equity / (1 - 40%) × 40%
  [i.e., if Available Equity = $5M, can borrow $5M / 60% × 40% = $3.33M more debt]
Total Acquisition Capacity = Available Equity + Max New Debt
Deals Possible = Total Capacity / Average Deal Size ($5M assumed)
SF Acquirable = Deals Possible × Average SF per deal (25,000 SF assumed)
```

### DSCR Check
For any proposed acquisition, verify against the per-property floor (same governor as acquisition underwriting):
```
DSCR = Stabilized NOI / Annual Debt Service on a loan sized to 65% LTV ≥ 1.25x
```
Test DSCR at a loan sized to 65% LTV per-property, on the acquisition-underwriting refi value basis and terms (stabilized value at the exit cap; 10-yr UST + 200 bps; 25-yr amortization) (acquisition-underwriting STAGE 1 v4.44, the per-property governor; Gabriel in-turn ratification 2026-11-08). The NOI is stabilized NOI, the same NOI the refi is sized on (acquisition-underwriting v4.45, Gabriel in-turn ruling 2026-11-08), so the deal flags exactly when DSCR, not LTV, binds under lesser-of sizing. Report Year-1 DSCR (Year-1 NOI over the same debt service) as its own coverage line; it is not the floor, and a lease-up deal with thin Year-1 coverage is not flagged on that line alone; a loan already sized to 1.25x DSCR clears 1.25x by construction and is never the test basis. If DSCR at 65% LTV falls below 1.25x, the refi is sized down under lesser-of sizing (or the deal is modeled all-cash); the deal is FLOOR-FLAGGED for Gabriel under Ruling 5, not dropped, and a flagged deal that is pursued states its compensating factor. The 40% figure in CORE PARAMETERS is the separate portfolio-aggregate LTV test (all-cash at acquisition, per acquisition-underwriting STAGE 2.3), never the basis for one deal's DSCR.

**Two bases, two questions (Gabriel in-turn 2026-11-05).** Multi-year projections (Modules 1, 3 and 4) carry debt at the 40% portfolio-aggregate LTV and report DSCR cushion on that modeled debt; that is what the projection actually borrows. The 65%-LTV DSCR floor test above is the per-deal underwriting check for a specific acquisition, and a projection never sizes its debt to it.

The per-deal acquisition governor (Hard Invariant 4) is DSCR floor 1.25x.
The portfolio-wide blended DSCR ceiling (see CORE PARAMETERS) is a separate conservatism cap on projections, not a deal-level test — if a scenario's modeled blend would exceed 1.75x, treat the projection assumptions as too optimistic and dial them back.

---

## MODULE 3 — SCENARIO ANALYSIS

Run three scenarios for any growth projection:

| Scenario | AUM Appreciation | NOI Yield | Acquisition Pace | Cap Rate Environment |
|----------|-----------------|-----------|-----------------|---------------------|
| 🐂 Bull | 4%/yr | 8.5% | 4 deals/yr | Cap rate compression (7% going-in) |
| 📊 Base | 2.5%/yr | 7.5% | 2-3 deals/yr | Stable rates (7.5-8.5% going-in) |
| 🐻 Bear | 1%/yr | 6.5% | 1-2 deals/yr | Cap rate expansion (8.5-9.5%) |
| ⚡ Stress | 0%/yr | 5.5% | 1 deal/yr | Rising rates, cap expansion, 15% vacancy |

For each scenario, project:
- AUM at Years 5, 10, 20, 35
- Time to reach USD 700M
- Required annual acquisition SF
- DSCR cushion over the 1.25x floor on the scenario's own modeled debt (40% aggregate LTV), and the portfolio's aggregate LTV against the 40% ceiling. A specific deal's DSCR floor test at a 65%-LTV loan is the Module 2 DSCR Check, not a scenario output
- Blended portfolio DSCR vs. the 1.75x ceiling — flag if a scenario's projected blend would exceed it (distinct from the 1.25x single-deal acquisition floor)

---

## MODULE 4 — SENSITIVITY ANALYSIS

Key sensitivities to model:
1. **Cap Rate at Acquisition**: +/- 100bps impact on AUM trajectory
2. **NOI Margin**: +/- 500bps impact on compounding
3. **Interest Rate**: +/- 100bps on DSCR and deal economics
4. **Annual Appreciation**: 0% vs. 2.5% vs. 4% impact on 35-year outcome
5. **Deal Pace**: 1 deal/yr vs. 3 deals/yr vs. 5 deals/yr

---

## OUTPUT FORMAT

```
PORTFOLIO GROWTH ANALYSIS — [Date]
Current AUM: $[X]M | Current LTV: [X]% | Available Capacity: $[X]M

ACQUISITION CAPACITY (Next 12 Months)
Available Equity: $[X]M | Max New Debt: $[X]M | Total Capacity: $[X]M
Deals Possible: [X] | SF Acquirable: [X,XXX] SF

GROWTH TRAJECTORY (Base Case)
Year 5  (2031): $[X]M AUM | [X] deals completed | [X,XXX] SF
Year 10 (2036): $[X]M AUM | [X] deals completed | [X,XXX] SF
Year 20 (2046): $[X]M AUM | [X] deals completed | [X,XXX] SF
Year 35 (2061): $[X]M AUM | [X] deals completed | [X,XXX] SF
→ Time to $700M target: [X] years ([Year XXXX])

SCENARIO COMPARISON
              5-yr AUM    10-yr AUM   35-yr AUM   Time to $700M
Bull:         $[X]M       $[X]M       $[X]M       [Year]
Base:         $[X]M       $[X]M       $[X]M       [Year]
Bear:         $[X]M       $[X]M       $[X]M       [Year]
Stress:       $[X]M       $[X]M       $[X]M       [Year]
```

Save full model as `ORA_PortfolioGrowthModel_[YYYY-MM-DD].xlsx`

## Changelog

- **v1.4.1 (2026-11-14):** Wording only: dollar figures in the body now read "USD n" with no dollar sign before a digit, because a skill invoked with arguments has every dollar-digit sequence in its body replaced by an argument token (`tools/lint_skill_dollar_args.py`). No value, rule, threshold or constant changed.
- **v1.4 (2026-11-08, Gabriel in-turn ruling 2026-11-08, under Hard Invariant 4):** The Module 2 DSCR Check divided Year 1 NOI, and v1.3 left the NOI basis open for Gabriel. He chose stabilized NOI, the NOI the refi is sized on (acquisition-underwriting v4.45). The formula now reads Stabilized NOI / debt service on a loan sized to 65% LTV, so a deal flags exactly when DSCR, not LTV, binds; Year-1 DSCR is reported as its own coverage line and is not the floor. The open-question disclosure is removed. No governor value changed (DSCR 1.25x; 40% aggregate; 65% per-property).
- **v1.3 (2026-11-08, Gabriel in-turn ratification 2026-11-08, under Hard Invariant 4):** The Module 2 DSCR Check tested DSCR at the lesser of 65% LTV and 1.25x DSCR, a loan that clears 1.25x by construction, so the check could never flag. It now tests DSCR at a loan sized to 65% LTV at the acquisition-underwriting refi terms (acquisition-underwriting v4.44); equivalently, a deal flags whenever DSCR, not LTV, binds. Lesser-of sizing still sets refi proceeds. Projections (Modules 1, 3, 4) are unchanged. No governor value changed (DSCR 1.25x; 40% aggregate; 65% per-property).
- **v1.2 (2026-11-05, Gabriel in-turn under Hard Invariant 4):** The DSCR Check tested DSCR "at 40% LTV" and the scenario outputs reported "DSCR cushion at 40% LTV". 40% is the portfolio-aggregate governor; per-property debt is sized at the lesser of 65% LTV and 1.25x DSCR. This is the same defect `deal-comparison` v1.2 fixed with Gabriel's approval on 2026-08-21: testing at the lower aggregate LTV overstates DSCR. The Module 2 DSCR Check and the LTV labels now use the per-property refi basis, and a deal that cannot carry debt at 1.25x is FLOOR-FLAGGED under Ruling 5, not dropped. The aggregate equity-capacity formula is unchanged. Same day, also Gabriel in-turn: projections (Modules 1, 3, 4) keep 40% aggregate leverage, so the Module 1 leverage line and the scenario DSCR cushion use that modeled debt, and the 65%/1.25x test is named as the per-deal check only. No governor value changed (DSCR 1.25x; 40% aggregate; 65% per-property).
- **v1.1 (2026-11-03):** Acquisition Range row names the Amendment H portfolio path (2–5 buildings sold together, up to USD 15M) and the two floors Gabriel ratified in-turn 2026-11-03 (USD 1M sourcing filter, USD 500K screen floor). Text only: no model input, formula or governor changed.
- **v1.0:** initial.
