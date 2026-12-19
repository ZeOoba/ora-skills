# Single-/Two-Tenant Path — scorecard row 6, row 7 and IRR add-on (b) (v4.82)

**Operative doctrine, not reporting text.** STAGE 1 add-on (b) and STAGE 2 rows 6 and 7 (`floors-and-scorecard.md`) and the Rollover Block (`underwriting-conventions.md`) point here; this file governs the path's detail. A change to it is a doctrine change (the eval harness's skip gate lists it in `OPERATIVE_REFERENCES`).

- Applied in acquisition-underwriting v4.82 (2026-12-18). Ratifier: Gabriel, 2026-12-18, in-turn ("Draft PR for review", merging is ratification), for decision D23 (2027 pace: about USD 10M over about 5 deals, preferring small single- or two-tenant industrial/flex) and D24 (USD 1–5M per deal).
- Origin: `references/proposed-single-tenant-scorecard-2026-12.md` (the proposal, kept as provenance) and the S1 back-test of 2026-12-18 (no multi-tenant golden moved).
- Items marked **[PROPOSED DEFAULT — confirm on merge]** close gaps the proposal left open. Each is the most conservative reading that still lets the path work. Merging ratifies them as written.

## 1. Scope test — the path applies only when ALL of these hold at close

1. **Tenancy:** one tenant, or two tenants together, hold 100% of in-place rent.
2. **Occupancy:** at least 50% of the building's SF is leased and occupied at close (STAGE 1 add-on (a), majority-vacant, does not fire). A fully vacant building keeps today's arithmetic (Tenancy 0, VA 13). A majority-vacant building with one in-place tenant stays on the standard path. **[PROPOSED DEFAULT — confirm on merge]**
3. **No tenant under notice:** no in-place tenant has given notice of termination or non-renewal, has announced it is vacating, is marketed as leaving, or holds a lease that expires on or before the close date. Any one such tenant takes the whole deal off the path; its space is Lease-Up Block space (Rollover Block precedence, v4.33). **[PROPOSED DEFAULT — confirm on merge]**
4. **Not an alternative asset class:** the deal does not trigger STAGE 0 Gate 6 as an automotive, retail-only or office-only asset (the STAGE 2.9 Alternative Asset Class Track). Those assets keep the standard row 6 and the flat +100 bps add-on (b) and follow their own lens (STAGE 2.9, `retail-underwrite-lens`). The land-share (LOS-1) trigger of STAGE 2.9 does not take an industrial quasi-IOS deal off the path. **[PROPOSED DEFAULT — confirm on merge]**

Any of 1–4 unknown → standard path, tagged `[DATA-GAP: single/two-tenant scope]`; never assume the path. A portfolio (Amendment H) tests each building on its own. Print the result on the scorecard: `Tenancy path: single/two-tenant (v4.82)` or `Tenancy path: standard (<which test failed or is unknown>)`.

The standard path is today's doctrine unchanged: row 6 scores below-market / short-WALT upside, row 7 as written, and add-on (b) is a flat +100 bps for a single tenant or any one tenant over 50% of in-place rent.

## 2. Row 6 "Tenancy & Lease" (7 pts) on the path

Score each in-place tenant on the four sub-factors below; for two tenants, weight each tenant's sub-scores by its share of in-place rent and sum.

| Sub-factor | Pts | Scale |
|---|---|---|
| Tenant credit | 3 | `tenant-intelligence` credit read of the entity that signs the lease or guarantees it (not a parent brand that does neither): investment-grade or equivalent 3; strong private credit with audited financials 2; small business with 3+ years of operating history 1; under 3 years or unknown 0 |
| Remaining lease term at close | 2 | ≥7 years 2; 4 to under 7 years 1; under 4 years 0 |
| Guaranty and security | 1 | Full corporate or personal guaranty, or deposit / letter of credit of at least 6 months' rent: 1; else 0 |
| Rent to market | 1 | In-place rent within ±10% of executed market comps 1; more than 10% below market 1 (keeps today's upside credit); more than 10% above market 0 (rollover cliff) |

- **Remaining term** runs from the close date to the lease expiry. Unexercised renewal options and non-binding extension LOIs do not count. A tenant termination right ends the term at its earliest exercise date. **[PROPOSED DEFAULT — confirm on merge]**
- **Unknowns:** any sub-factor not supported by a document scores 0 with `[DATA-GAP: <sub-factor>]`, never a silent score. STAGE 2.5 item 7 (single-tenant conditional) still caps the verdict at T2 WATCH on any unknown.
- **No floor at the old score:** a deal on the path can score lower on row 6 than it would under the standard path (a short-term lease loses the short-WALT upside credit). **[PROPOSED DEFAULT — confirm on merge]**
- **Bear-mode (STAGE 2.1)** halves only the rent-to-market point on this path, never credit, term or guaranty.
- Row 6 stays 7 points; its weight does not change.

## 3. Row 7 "Value-Add Optionality" (6 pts) on the path

Unchanged, plus one creditable item: **re-tenanting / demising optionality at expiry** — the building can be demised at natural column lines with doors and restrooms per the HBU layout rules, so it can go multi-tenant at expiry. It earns the points a subdivision play earns today. No new points; the row stays 6 (13 if vacant, which never applies on the path).

## 4. IRR floor add-on (b) on the path — credit- and term-tiered

The tier **replaces the flat +100 bps only where add-on (b) already fires** (a single tenant, or one tenant over 50% of in-place rent). It never creates an add-on where (b) does not fire today: a two-tenant building with no tenant over 50% of rent stays at +0. **[PROPOSED DEFAULT — confirm on merge]**

Read the tier for each in-place tenant from its row 6 credit sub-score (0–3), its remaining term (section 2) and its guaranty. **The highest add-on across the tenants governs.** **[PROPOSED DEFAULT — confirm on merge]** Rows are read top-down and the first match wins, so every combination has exactly one add-on:

| # | Condition (first match wins) | Add-on (b) |
|---|---|---|
| 1 | Remaining term under 4 years, or unknown, whatever the credit | **+100 bps** |
| 2 | Credit 0 or 1, or unknown, whatever the term | **+100 bps** |
| 3 | Credit 3 (term 4 years or more) | **+0 bps** |
| 4 | Credit 2, term 7 years or more, guaranty confirmed | **+0 bps** |
| 5 | Credit 2, term 7 years or more, no guaranty or guaranty unknown | **+50 bps** |
| 6 | Credit 2, term 4 to under 7 years | **+50 bps** |

- **Overlap (S1 blocker):** the proposal's text matched credit 3 with under 4 years of term to both +100 and +0. Row 1 settles it at **+100**: the higher add-on governs. **[PROPOSED DEFAULT — confirm on merge]**
- **Gaps (S1 blocker):** credit 2 with 7+ years and no guaranty had no tier; it takes the next more conservative defined tier, **+50** (row 5). Credit 2 with unknown term takes **+100** (row 1). **[PROPOSED DEFAULT — confirm on merge]**
- The non-renewal cash-flow case (Rollover & Credit Block; STAGE 2.5 item 7(c)) stays in every case.
- **Floor line:** name the tier and its inputs, e.g. `floor 11.00% = 10.50% base + 50 single-tenant tier (credit 2, term 5.2 yrs, guaranty yes)`.
- **Walk solver:** `scripts/ora_walk` takes `single_two_tenant_path: true` with `path_tenant_count` (1 or 2), `vacant_sf_at_close`, and `tenant_credit_score`, `remaining_term_years` and `tenant_guaranty` (plus `tenant2_*` for a second tenant) and applies this table (`single_tenant_tier_premium`), the highest tenant tier governing. It checks scope tests 1–2 it can see: tenant count or occupancy unknown, or a second tenant's inputs missing, keeps the flat +100 with `[DATA-GAP: single/two-tenant scope]`; more than 50% of SF vacant (or fully vacant) keeps the flat +100. When both `remaining_term_years` and `lease_expiry_month` are given, the shorter term always sets the tier; a gap of more than 0.25 yr, or values on opposite sides of 4 or 7 years, is flagged. For two tenants each tenant's term is capped at `lease_expiry_month` (flagged). Without `single_two_tenant_path` it applies the flat +100. Component / HBU mode always applies the flat +100 (HBU fires on vacant or owner-user deals, which are off the path).

## 5. What did not change

Category weights (Quality 55 = Product 20 + Market 12 + Seller 10 + Tenancy 7 + VA 6–13; Economics 45 = Basis 25 + Yield 20); every multi-tenant score and walk; the standard path for every out-of-scope deal; STAGE 2.5 item 7; the Rollover & Credit Block; the clear/loading matrix; Gate 1; every STAGE 1 floor and add-on other than (b); verdict bands; **DSCR 1.25x, LTV 65% per property and 40% aggregate**.

## 6. Evidence and review

- Rule Evidence: RE-4.82-1 (rows 6 and 7) and RE-4.82-2 (add-on (b) tier) in `versions/CHANGELOG.md`. Class RATIFIED-JUDGMENT. Sunset review at the December 2027 back-test: realized renewal and credit loss, and realized unlevered IRR against the floor, of single-/two-tenant acquisitions by credit tier.
- Harness: the S1 deterministic proxy (2026-12-18) moved no multi-tenant golden. The supervised replay run (eval harness Steps 0–5, 18 Opus replays) against this text is required before merge.
