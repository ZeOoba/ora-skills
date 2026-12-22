# acquisition-underwriting — STAGES 2.1-3.5 and outcome feedback (moved VERBATIM from SKILL.md, v4.81)

Moved VERBATIM from SKILL.md in the v4.81 core-first split; the governing core and the REFERENCE INDEX stay in SKILL.md. Paths such as references/x.md are relative to the skill folder.

## STAGE 2.1 — TENANCY BEAR-MODE (v1.1-D; check on EVERY screen)

**Trigger:** submarket **vacancy up >100bps YoY OR two consecutive quarters of negative absorption** (per market-monitor) → (i) halve Tenancy upside points; (ii) add 12 months of downtime carry to lease-up assumptions (flows into all-in basis). **Report the trigger state (ON/OFF + source + date) on every screen.**

- **Authoritative source = the `market-monitor` skill** (live CoStar/CBRE/JLL/Colliers prints). The ranking workbook's Bear-Mode Monitor tab is a **convenience cache only** — stale (>30 days) or absent → query `market-monitor`; on conflict the live print wins.
- **If BOTH sources are unavailable:** record bear-mode state as UNKNOWN, proceed with bear-mode OFF for scoring, but add a flag note that Tenancy upside pts may be overstated if the submarket is distressed — cap the screen at T2 WATCH pending resolution.
- **Data quality (v3.4):** the vacancy figure must be (a) product-segmented — industrial/flex, NOT a blended average with office or speculative bulk — and (b) geography-specific — submarket preferred; MSA-level industrial only when submarket data is unavailable. Document the level used; blended-only → note "BLENDED — may overstate risk for shallow-bay sub-type" and seek product-specific confirmation before calling bear-mode ON.
- **Vendor/operator "state of the market" reports** (co-warehousing operators, brokerage lead-gen, any self-published report with a promotional interest) are DIRECTIONAL-ONLY — never a bear-mode trigger, never an exit-cap input; macro color may be cited in narrative, tagged by source and date.
- **Chicago–Greater Cook County (v4.25):** `market-monitor` v1.6 carries the Cook profile (CoStar Near South Cook baseline, BLENDED — a baseline, not a live print); for bear-mode source a live CoStar or C&W MarketBeat Chicago submarket print (product-segmented where available; tag BLENDED otherwise) and cap the screen at T2 WATCH if neither is available.
- **Grand Rapids MI standing caution:** absorption reversed (−854K SF YTD Q4 2025) — always verify with `market-monitor`; never default to OFF on the headline 3.7% vacancy.
- **Forward supply signal — DECLINED (Gabriel, 2026-07-18). Bear-mode is vacancy/absorption-only, a decided position, not a gap** — do not re-open without a confirmed submarket-resolvable source.

Full sourcing text: `references/doctrine-rationale-and-incidents.md`.

## STAGE 2.2 — P(EXEC) + EXPECTED SCORE (v1.1-B; pipeline sort)

Assign P(execution) from already-collected seller signals. **Operative default bands** — apply on every screen; **calibration-pending** (refined at the December back-test) — do NOT hand-tune beyond the within-band rule. **Within-band placement:** start at the band MIDPOINT; +5 pts per additional independent motivation signal (estate, price cut, DOM>120, failed contract, owner-user-vacating, broker churn); −5 pts per friction (competitive process, expected financing contingency, widening gap); clamp to band edges. A band change requires a structural change (price cut landing, going under LOI) — signals alone never move a deal to the next band.

| Seller situation | P(exec) |
|---|---|
| Institutional call-for-offers, ORA only actionable at a basis-floor price | 10–15% |
| Gap-to-ask >30% | 15–25% |
| Gap 10–25% with motivation signals | 30–50% |
| Motivated seller within 10% of ORA walk | 60–80% |
| Under LOI / PSA | 85–95% |

**Expected Score = Combined × P(exec)** — THE pipeline sort and time-allocation key. Raw Combined remains the quality measure. State the band rationale per deal.

## STAGE 2.3 — PORTFOLIO CONCENTRATION CHECK, Part B (Part A stays in SKILL.md)

**B. Concentration flags (RATIFIED as flags — Gabriel, in-turn, 2026-10-18, v4.33; thresholds re-confirmed at the December back-test):** query current portfolio composition (Notion Acquisition Pipeline Tracker + Tenant DB, or the live Master Workbook) for AUM share by state, by metro/cluster, and top-tenant revenue share (HHI per `tenant-intelligence`); compute the pro-forma post-acquisition delta.

- Any single state > **35% of pro-forma AUM** → **CONCENTRATION-FLAGGED (state)**.
- Any single metro/cluster > **30% of pro-forma AUM** → **CONCENTRATION-FLAGGED (market)**.
- Anchor tenant (alone or with existing top tenants) pushes portfolio tenant HHI above the `tenant-intelligence` amber threshold → **CONCENTRATION-FLAGGED (tenant)**.

**[Part B thresholds ratified 2026-10-18 (v4.33) as binding FLAGS — Ruling 5 applies: a flag needs a compensating factor, never a kill. Part A remains the only Stage 2.3 test requiring Gabriel sign-off.]** Report both states (Present/Absent per category, with pro-forma %) in the verdict block. A Part B flag does not reduce Combined — it feeds `deal-comparison` and Expected-Score sequencing and needs a one-sentence compensating factor in the Exception Register if pursued; a Part A flag needs Gabriel sign-off.

## STAGE 2.5 — DD-CRITICAL SCREEN ITEMS (five base items + three conditionals — condo, single-tenant, pre-1970; any unknown caps verdict at T2 WATCH)

**"Capped at T2" is a CEILING, not a floor:** it blocks **T1 PURSUE** while any DD-Critical item is unknown; it does NOT lift a PASS-band (<60) raw score up to WATCH (raw 45 + unresolved item = PASS-band with the gap noted; raw 80 + unresolved item = T2 WATCH). Same semantics as bear-mode UNKNOWN (Stage 2.1).

1. **FEMA flood determination** — NFHL query (use ora-flood-zoning-dd skill; NFHL REST unreliable → county/state floodplain GIS or browser MSC fallback). Never assert flood status without a source.
2. **Zoning designation + permitted-use check** — municipal GIS/code at screen; formal zoning letter still required pre-LOI. **PD/PUD carve-out (v4.17):** a planned-development designation has no by-right use table — an empty code lookup is a FALSE NEGATIVE, not an UNK; run `ora-flood-zoning-dd` **Step 6A** and report the **amendment tier (minor/administrative vs. major/board)** for the intended change and use.
3. **Roof age/type/remaining life** — [est] OK with stated basis; replacement CapEx priced into all-in basis. **Built before 1970 (v4.88):** the USD 0.50/SF reserve (SKILL.md STAGE 2.10 item 3) is that stated basis, so an undocumented roof is reported and does not cap the verdict.
4. **Deferred-maintenance CapEx estimate** — [est] OK; priced into all-in basis.
5. **Pro-forma reassessed property tax + total carrying cost ($/SF)** — via the State Reassessment Matrix. **Report total stabilized OpEx/SF and the reassessment risk tier (HIGH/MED/LOW) on every screen** — a required output line. In MI, state whether deal structure changes the base. Unknown reassessed tax = capped at T2. **Pre-FULL requirement:** a county-assessor/local-millage pull MUST be attempted before FULL mode — **use `ora-millage-lookup`** (ladder methodology: `references/dd-critical-and-pre-loi.md`).
6. **[CONDO-CONDITIONAL]** Condominium-structure sub-check — fires only when parcels resolve to a condo plat. ANY unknown caps the verdict at T2; never a hard kill. Three-part procedure in `references/dd-critical-and-pre-loi.md`.
7. **[SINGLE-TENANT-CONDITIONAL]** Single-tenant credit + lease-structure sub-check — fires whenever tenancy = single. ANY unknown caps the verdict at T2; never a hard kill. Four-part procedure in `references/dd-critical-and-pre-loi.md`.
8. **[PRE-1970-CONDITIONAL]** Phase I environmental (v4.88; Gabriel, 2026-12-21, in-turn; RE-4.88-3) — fires when the building was built before 1970. No Phase I in hand caps the verdict at T2; never a hard kill.

## STAGE 2.6 — PRE-LOI DD RESOLUTION CHECKLIST (v3.5; fires automatically once a deal clears SCREEN at T1 PURSUE)

Four strictly-sequential steps (flood determination -> zoning/permitted-use -> SF/acreage reconciliation -> rent comp pull) before drafting the LOI — never skip ahead or parallelize; an unresolved step blocks LOI handoff to `loi-generation`. **Read `references/dd-critical-and-pre-loi.md` before running it.**

## STAGE 2.7, 2.8, 2.9 — Spatial/Location Analysis, FORG (Functional Obsolescence & Durability Grade), Alternative Asset Class Track

**Read `references/full-mode-advanced-stages.md` before running any of these.** STAGE 2.7 (v3.9) auto-runs in UNDERWRITE/FULL — Acquisition Location Score (1–100) + Last-Mile Suitability, feeds IC MEMO §4/§12. STAGE 2.8 (FORG v1.0; FORT tier RATIFIED as a Basis multiplier, v4.33) runs on every FULL — BDS+LOS → FORT tier (A–D), reported in the verdict block AND applied to Basis points per Stage 2 row 1 (BDS/LOS factor weights unchanged); PAS is a BDS-4 and cure-CapEx input only, never a scorecard line (v4.33 PAS role rule); **FORT-D requires Gabriel's explicit sign-off before an LOI or an Acquisition Proposal**; runs only after 2.7 returns. STAGE 2.9 (v4.6, PROPOSED/pilot) fires on STAGE 0 Gate 6 or LOS-1 ≥40% land share — a second comp-based lens, never replacing the Stage 1 floors; runs only after 2.8 returns.

## STAGE 3 — EDGE SCAN (mandatory dedicated section in every screen and IC memo)

**Minimum coverage — state each category as Present / Absent / Unknown; never silently omit** (Land & Entitlement · Income · Seller-Side · Infrastructure). **Screen floor = ≥3 named, deal-specific edge items total** OR an explicit "none identified — checked X, Y, Z" per empty category. **IC memo floor = ≥1 named item per category (4 minimum)**. Deal-type minimums: **vacant / owner-user-vacating** → lease-up income edge + IOS/yard conversion + tax-reassessment timing; **multi-tenant occupied** → gross→NNN + tax-appeal delta (auditor vs price) + below-market renewal capture; **land-heavy / quasi-IOS** → excess-land/replat + assemblage-adjacent-to-ORA + infrastructure (power/yard/rail). Fewer than 3 items without explicit negatives is INCOMPLETE.

- **Land & entitlement:** excess/adjacent land, replat/variance paths, by-right zoning upside, expansion capacity, FAR headroom, assemblage — especially adjacent-to-ORA. **Conversion-supply watch (Columbus/Indianapolis):** competing shallow-bay supply can arrive via subdivision of aging bulk stock, invisible to a construction-pipeline metric — note in the pre-mortem where nearby bulk stock is old enough to be a subdivision candidate.
- **Income:** billboard/cell-tower/solar ground lease, rail spur, IOS conversion, gross→NNN, tax-appeal delta (auditor vs price), TIF/abatement/OZ. Tax & carrying-cost edge: reassessment-cycle timing (buy early in cycle to defer step-up — strongest in TN's 4-yr freeze + OH/MD/MO cycles); abatement/PILOT eligibility (KS IRB/EDX up to 100%/10yr strongest); OH HB 126 school-board-chase protection; MO/KS non-disclosure; cap headroom (IN 3% GAV, IA 90% rollback).
- **Seller-side:** assumable below-market debt, seller-financing appetite, USD 0-basis/1031 dynamics, estate timelines, broker mispricing vs auditor/comps.
- **Infrastructure:** heavy power beyond spec, fiber, water/sewer capacity, crane rails, fenced/secured yard, sprinkler-calc headroom.

**Discount Decomposition (v4.22 — required output block in every screen and IC memo; reported, NOT scored).** State two discounts separately, never netted or summed: **(a)** ask vs the executed resale-comp band ($/SF, cite the grid) and **(b)** all-in basis vs the construction-type-adjusted RCT LOW (cite version and multiplier; carry the §10 figure). Only (a) is decomposed; (b) is stated, never residualized. One row per driver; zero drivers → "none: priced at comp band":

| Driver | Evidence (source) | CURABLE / INCURABLE / UNK | Discount attributed `[est]` + source | Cure cost `[est]` + source | Value restored `[est]` + source |
|---|---|---|---|---|---|

- **Read `references/doctrine-rationale-and-incidents.md` (STAGE 3 section) for the driver vocabulary before filling the table.** Functional drivers import the Stage 2.8 BDS read when it has run — never re-grade it; otherwise UNK unless a priced cure clears the test below.
- **CURABLE** = a named cure whose cost is below the value it restores. **INCURABLE** = no cure, or cure cost ≥ value restored (price it permanently); a BDS low-reversibility factor defaults INCURABLE. **UNK** when evidence is insufficient — a pre-mortem item, not a guess. An environmental cure >20% of price stays GATE-FLAGGED regardless of tag.
- **Cure cost** must tie to the figure already in the all-in basis (Stage 2.5 items 3–4 CapEx, Lease-Up Assumption Block); a cure absent from the basis is **flagged as a candidate missed CapEx input** in QUESTIONS FOR GABRIEL — the basis changes only by re-running Stage 2.5 items 3–4, never from this table or as a side deduction to the walk price.
- **Value restored** is bounded by cited evidence (the $/SF spread between as-is and cured comp sets, or the rent delta capitalized at the **market exit cap**, never going-in); no evidence → UNK, never a free-standing number (Invariant 7).
- **Close-out line:** discount (a) in $ · Σ attributed CURABLE · Σ attributed INCURABLE · Σ attributed UNK · Σ curable cure cost · Σ evidenced value restored · **unexplained residual = (a) − the three attributed sums**. A mispricing row must cite a Seller/Motivation signal, else it stays in the residual; a large residual is itself a finding (mispricing, or a risk not yet found).
- Changes nothing scored — not Basis, Combined, P(exec), offer or walk price; value restored never raises the offer. Cure costs are tied to basis inputs at the QC Gate intra-memo consistency check and independently by `underwriting-checker`.

## STAGE 3.5 — DECISION BLOCKS (v4.69; required output blocks in every SCREEN, UNDERWRITE and IC memo; reported, NOT scored)

None of these blocks changes a score, floor, gate, cap, P(exec), offer or walk price. Placement: SCREEN prints them after the Edge section (OUTPUT FORMATS); UNDERWRITE puts them in the cover note delivered with the XLSX, never as model cells; the FULL IC memo puts A in §8 beside the pre-mortem, B in §12 Next Steps, C and the data-drag line in §1, and D in §9 under Land & Entitlement. Each figure in them comes from this run's model or walk solver at the tested price; a block never introduces a new input.

**A. What you need to believe.** One numbered row per input the Yield floor or the binding walk depends on: market rent, vacancy and credit loss, non-recoverable expense, CapEx, lease-up downtime and cost, land or yard income, and any entitlement or acreage the thesis needs. Each row has four parts, in this order:

| Belief | Evidence (comps or record, with source) | Break-point | Status |
|---|---|---|---|
| e.g. "Building leases at USD 8.50 NNN" | "9 asking comps USD 4.50–12.00, median 9.00; 3 plain warehouses 4.50–8.00" | "Yield floor fails below USD 8.10; at the metro average USD 6.60 the walk is USD 1.18M" | CONFIRMED / ESTIMATE / UNKNOWN |

The break-point is solved at the tested price (SCREEN PACKET rule 3) with the same model (`scripts/ora_walk` where it ran), in one of three forms:
- **Continuous input, floor passes at the input used:** the value at which the Yield floor fails or the binding walk drops below the tested price.
- **Continuous input, floor already fails at the input used:** the value that would clear it, or `NOT CURABLE AT <price>` when no plausible value does; then give the walk at the most favourable plausible value.
- **Binary belief** (an approval, a parcel conveying, a tenant signing): the walk with it and the walk without it.
Name in the pre-mortem every UNKNOWN binary belief, and every UNKNOWN continuous belief whose break-point is within 10% of the input used.

**B. Questions for the broker.** One numbered question per DATA-GAP, Conflict Register row (Rule 4), unresolved STAGE 2.5 item, and `listing-enrichment-gate` flag (`[ENTITLEMENT-UNRECORDED]`, `[PARCEL-UNVERIFIED]`, `[OM-OMISSION]` and the step 0 conflicts). Each question states what the marketing says and what the record shows, then asks for the document that settles it. Order them by how far the answer moves the walk, largest first. It is ONE list: the enrichment gate's questions merge into it, never a second list. This block is the draft input for `communication-intelligence`; it is never sent from this skill (Hard Invariant 1).

**C. Data completeness.** One line: `Inputs: N confirmed (document or public record) · N calculated · N estimated · N unknown — P% confirmed`, counted over the inputs the Yield floor, Basis floor and binding walk use. The same line goes in the screen packet as `notes.completion`, and the data-drag line goes in as `notes.dataDrag` (both strings).

**D. Yard / IOS block (conditional).** Fires when the thesis, the edge scan or the walk counts any yard, outdoor-storage or excess-land income, or when the marketing describes the property as IOS or paved outdoor storage. Report:
- yard area on county-confirmed parcels only (Rule 13 polygon less footprint, parking and setbacks where known; say what was not netted);
- surface: PAVED / STONE / UNIMPROVED only when a site visit, a survey, or a document that names this parcel's yard says so; a capital-list line that does not say where, or neighbouring lots on an aerial, leaves it UNKNOWN. UNKNOWN on a paved-IOS thesis is a question in block B;
- yard rent in USD per acre per month from cited IOS comps, shown as its own line (state whether the income figure is gross or after vacancy) and never added where the building-rent comps already include yard use;
- paving and drainage cost: a cited quote, or `[est]` with its basis, carried apart from the building CapEx line;
- headroom: the most paving, drainage and fencing spend the yard case absorbs before the Yield floor fails at the tested price.
The yard lever governs a walk only under the existing Rule 13(c) and Mixed-Use Component Lens (f) conditions; otherwise it is a sensitivity row.

## OUTCOME FEEDBACK (v1.1-E)

- Score snapshots at screen/LOI/PSA are IMMUTABLE in Notion — re-scores get new fields/rows, never overwrite history.
- **Annual December back-test + passed-deal tracking:** methodology in `references/outcome-feedback-and-backtest.md`.
- **Closed-deal variance review (v4.33):** at 12, 24 and 36 months after each close, compare underwritten vs actual line by line (method in `references/outcome-feedback-and-backtest.md`); a persistent same-sign variance routes to QUESTIONS FOR GABRIEL as a proposed default change, never a self-edit. Weights move ONLY at the December back-test session (recorded exception: the v4.33 FORT Basis multiplier, Gabriel in-turn 2026-10-18, re-confirmed in December).
- **Drift sweep opens the back-test (v4.14):** run `market-monitor` across **all eleven canonical markets** and collect each `DOCTRINE-DRIFT` block into one divergence table — reporting only; constants still move only by ratification. **Read `references/outcome-feedback-and-backtest.md` before convening the back-test.**
