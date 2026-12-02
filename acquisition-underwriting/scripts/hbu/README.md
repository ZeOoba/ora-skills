# HBU strategy engine (acquisition-underwriting HBU mode, v4.66)

Prices every highest-and-best-use strategy of a vacant or owner-user building through the doctrine walk solver
(`../ora_walk`). Each strategy becomes an `ora_walk.components.ComponentDeal`: one component per suite, the building
block as the deal's own fields. The solver therefore owns every doctrine check: input validation, the
`cited_overrides` gate, LOOSER-THAN-DOCTRINE measurement of each departure, the IRR floor and its derived add-ons,
the basis leg (private RCT table, land credit), the stabilization-year guards, the Component Lens Downside and the
binding walk. This package restates none of them. It adds only what the solver cannot express:

| Added here | Fails closed by |
|---|---|
| Yard (outdoor-storage ground lease), land sale, storage conversion (non-core) lines (`overlays.py`) | every input needs a source; an input looser than its HBU default needs a cited override |
| Per-strategy add-on inputs: single tenant (any suite over 50% of suite rent, or a yard over 50% of suite plus yard rent), environmental (site use or an IOS yard; a yard strategy keeps it even with `clean_phase_ii`) | derived, never typed; `building.single_tenant` etc. are refused |
| Land-lever gate (`config.land_gate`) | no governing walk without a survey or site plan, the FEMA determination and, for a sale, 3+ land comps |
| Replace gate (`config.replace_gate`) | a strategy replaces the doctrine walk only with a zoning letter, rent support and its land evidence |
| Demising-layout gate (`layout.py`) | nothing is priced while any breach stands |
| Summary workbook, value bridge, SVG charts and their tie-out | `tieout` fails on any mismatch, any crash and any missing block |

Reference deal: Pursuit P-41 (Des Moines-area vacant plant, 2026-12-01). Its private config and the parity run
against the original engine live outside this repository. `examples/synthetic_deal.json` is a fictional property used
by the tests and as the template for a new deal.

## Run

From `acquisition-underwriting/scripts/`:

```
python -m hbu check  --deal deal.json            # config + layout gate (exit 1 on any problem)
python -m hbu run    --deal deal.json --out DIR  # price, then write results.json, hbu_summary.xlsx, charts/, layouts/
python -m hbu tieout --deal deal.json --out DIR  # summary / bridge / charts vs a fresh run (exit 1 on FAIL)
```

`run` exits 2 when the private RCT table is missing (every strategy NO WALK), 1 on a layout breach (nothing priced). `tieout` exits 2 when it ties out a run that has no walk: blanks tied out, never a price.
`DIR` must resolve outside any git work tree: outputs carry private figures. The RCT table is found the way ora_walk
finds it (`ORA_RCT_TABLE`, or `rct-table.local.json` in the skill folder or the repo root).

Tests: `python hbu/test_hbu.py` (synthetic deal and synthetic RCT table). The solver features this package needs are
tested in `../test_walk_solver.py` (`ComponentV466Extensions`).

## What a strategy is

```
strategy -> ComponentDeal(
    components = the strategy's suites (suite_defaults + suite set + suite_overrides), each with the strategy's exit cap,
    fields     = building block + strategy.building overrides, capex = building capex + strategy capex,
    overlays   = yard / land sale / storage lines (overlays.py),
    single_tenant, environmental_heavy_use       = derived per strategy,
    land_flood_cleared                           = site.flood_determination.result == "clear" (the one flood flag),
    judgment_addons                              = strategy judgment add-ons (positive, reasoned))
```

`ora_walk.components.solve_components` then returns the Base and Downside legs, the floor and the binding walk.
The governing walk is the binding walk, withheld when the land-lever gate is not met (status `SENSITIVITY ONLY`), or
absent when the RCT table is missing (`NO WALK`, never a MIN of the remaining legs).

### Solver features added for this package (ora_walk component mode, v4.66; all opt-in)

With none of them set the model is the v4.61 model, bit for bit (checked on the DC fixture, every tax case, flags
included).

- `recoveries: "nnn"`: tenants reimburse property tax, insurance and R&M on their SF share in rent-paying months only
  (free rent abates recoveries too). Management, reserves and fixed costs are never recovered.
- `property_tax.at_price` extras: `prior_value` + `lag_years` (the seller's assessment taxed while it stays on the
  roll, as MAX(prior, price): it can only raise the bill), `assess_add` (value added after the lag, e.g. a conversion),
  `tiers` (assessment-ratio tiers such as a state rollback: `[[upper bound, ratio], ..., [null, ratio]]`).
- `overlays`: precomputed annual lines (years 1-11) for a `yard`, a `land_sale` or an `operating` conversion. The solver
  applies the vacancy floor per use (MAX(5% x GPR, downtime) for the suites as a group and for each overlay on its own, Gabriel ruling 2026-12-02), credit loss, management and (operating only)
  building-cost allocation by SF; caps year-11 NOI at the overlay's exit cap; adds proceeds to cash (never NOI, never
  exit value); adds `allin_capital` and an operating overlay's pre-stabilization deficits to the Basis / Yield all-in;
  moves the stabilization year to the overlay's `first_full_year`; counts a vacant operating overlay toward
  majority-vacant. Yards and land sales are never core: the Lens Downside applies (potential -20%, collections capped
  at 45%, exit cap +100 bp, proceeds -20%) and a cap below the market's industrial cap is refused. A core operating
  overlay below the market cap is a cited departure (`overlay.<name>.exit_cap`), measured like any other. Land-sale
  proceeds are refused under `entity_tax` (no land basis is modeled there).
- `judgment_addons`: `{label: {addon, reason}}`, positive only, added to the floor and listed with the add-ons.

## deal.json (schema 2)

Money in USD, rents in USD/SF/yr, rates as decimals, months counted from closing (month 1 = first month owned),
years 1-11 (year 11 sets the exit).

| Block | Contents |
|---|---|
| `deal` | `id`, `title`, `ask_price`, `market` (aliases allowed), `ust` with `ust_source` (FRED DGS10 trailing 30-day average). |
| `building` | Any `ComponentDeal` field shared by every strategy (`state`, `recoveries`, `capex`, `sale_cost_pct`, `insurance_psf`, `rm_psf`, `property_tax`, `entity_tax`, basis fields, `satellite`, `clean_phase_ii`, `new_operating_competency`, `cited_overrides`), plus `exit_cap` (the lease exit cap; default the market row). Fields the engine derives are refused: `single_tenant`, `environmental_heavy_use`, `land_flood_cleared`, `overlays`, `judgment_addons`, `stabilization_year`, `components`, `market`, `ask_price`, `name`. `satellite` is required outside a tertiary market; `new_operating_competency` is always required (true or false). |
| `site` | `building_sf`, `parcel_sf`, `environmental_heavy_use`, `flood_determination{result: clear | sfha | none, source}` (only `clear` credits land or admits a land lever), `survey_or_site_plan` + `survey_source` + `separable_sf`. |
| `suite_defaults`, `suite_sets` | Suites are `Component` fields (`name`, `sf`, `use_class`, `rent_psf` = market rent at close, `downtime_m`, `lease_term_m`, `renewal_p`, ...). Every leasing strategy's suites sum to `site.building_sf`. |
| `yards.<n>` | `sf`, `rate_psf`, `start_month`, `free_months`, `vacancy`, `rate_growth`, `opex_psf`, `opex_growth`, `capex` (day-1 capital, at close), `exit_cap`, `lc_pct`, `lease_term_m`, `sources{...}`. A leasing commission is booked on each yard lease inside the hold; the first one joins the Basis / Yield all-in. A yard whose first full year is later than the building's own (a late `start_month` or long `free_months`) is the cited departure `overlay.yard_<n>.first_full_year`. |
| `land_sales.<n>` | `sf`, `price_psf`, `cost_pct`, `year`, `comp_count`, `sources{...}`. |
| `storage_profiles.<n>` | `nrsf`, `rate_psf`, `rate_growth`, `occupancy` (by year, non-decreasing; the last value holds), `other_income_pct`, `expense_ratio`, `min_opex`, `opex_growth`, `conversion_cost` (day-1 capital; `nrsf` may not exceed `site.building_sf`; stabilized = the first year within one occupancy point of the final value, and a conversion that stabilizes after the later of the building's own year and Year 3 (the default ramp) is the cited departure `overlay.storage_<n>.first_full_year`; operating cost is MAX(expense ratio x collections, minimum cost) on each case's own collections; the building's tax must use the at_price profile), `exit_cap` (never below the market's industrial cap: a conversion is non-core, Gabriel ruling 2026-12-01), `sources{...}`. The expense ratio is payroll, utilities, marketing and the like only: tax, insurance, R&M, reserves and management are solver building lines. |
| `strategies[]` | `tag`, `name`, `label`, `doctrine` (exactly one: the single-tenant lease), `suites` (set name or list; suites never carry in-place lease fields: `lease_expiry_month`, `in_place_rent_monthly`, `in_place_bump`, `first_bump_month` are refused, since an HBU building is vacant or owner-user at close), `suite_overrides`, `capex`, `yard`, `land_sale`, `storage`, `building` (overrides; never a derived field or citations), `judgment_addons`, `evidence{zoning_letter, rent_support}`. A yard and a land sale on one strategy must fit `site.separable_sf`. |
| `sensitivity` | `bear` and `bull`, each `rent_delta_psf`, `downtime_delta_m`, `exit_cap_delta`, `capex_mult` (bear the downside, bull the upside). Report only. |
| `aftertax` | `land_share`, `ordinary_rate`, `rate_1250`, `cg_rate`, `sources`. Report only; the cost-seg-tax-layer skill owns the FULL-mode after-tax step. |
| `summary.bridge_path` | Optional ordered tags between the doctrine strategy and the recommended one. |
| `layout` | `building{length_ft, depth_ft}` (must equal `site.building_sf` within 2%) and `options[]` (`title`, `strategy`, `budget_items`, `suites[{name, sf, office_sf, docks, restroom, user_type, new_docks, new_restrooms, new_office_sf}]`). |

### HBU defaults (a looser input needs `building.cited_overrides["<kind>.<name>.<key>"]`)

| Input | Default | Looser when | Basis |
|---|---|---|---|
| yard `vacancy` | 10% | lower | [EST] yard vacancy and turnover |
| yard `free_months` | 2 | lower | Lease-Up Block free rent |
| yard `start_month` | 10 | earlier | Lease-Up Block 9 months downtime |
| yard / storage `rate_growth` | 2.5% | higher | market rent growth Base |
| yard / storage `opex_growth` | 3% | lower | expense growth |
| land sale `cost_pct` | 6% | lower | [EST] commission, plat, survey, legal |
| land sale `year` | 2 | earlier | [EST] plat or lot split first |
| land sale `price_psf` | basis land value per SF (`market_land_value / parcel_sf`) | higher | the basis credits land at that value |
| yard `lc_pct` | 5% of lease rent | lower | Lease-Up Block new-lease LC |
| yard `lease_term_m` | 60 | longer | default lease term (fewer commissions) |
| storage `expense_ratio` | 35% of collections | lower | [EST] Gabriel ruling 2026-12-01 (excludes tax, insurance, R&M, management) |
| storage `other_income_pct` | 5% of rent | higher | [EST] Gabriel ruling 2026-12-01 |
| storage `occupancy` | 0% in Year 1, then a straight line to the stabilized occupancy in Year 3 | any year above the line | [EST] conversion year, then lease-up (Gabriel go 2026-12-01) |
| storage `min_opex`, yard `opex_psf`, yard `capex` | above zero | zero | a zero drops a cost (a token amount is not caught: the input is a sourced fact, accepted limit 2026-12-02) |
| storage stabilized occupancy (last `occupancy` value) | 90% | higher | [EST] Gabriel go 2026-12-02 |
| `recoveries`, `property_tax.tiers`, `property_tax.lag_years` | absent | set | solver departures (cited and measured) |
| lease `exit_cap` (building or strategy) | market row | lower | exit cap convention |

A citation that names no live departure is refused, so a removed input cannot leave a stale citation behind, and a cited departure must carry the same value in every strategy (one citation covers one value).

A land sale cuts the basis land credit by the sold share of the parcel (Gabriel ruling 2026-12-01). The value bridge admits only strategies that may replace the doctrine walk.

## Outputs and tie-out

`hbu_summary.xlsx` sheet `HBU_Summary`, one row per strategy: floor and the six legs as solver values; Base walk
`=MIN(D,E,F)`, Downside walk `=MIN(H,I,J)`, binding `=MIN(G,K)` and governing `=L` (blank for a sensitivity or no walk);
status, gate note, bear, bull, IRR and after-tax IRR at ask, replace eligibility and missing evidence. Then the
recommendation block and the value bridge: the doctrine governing walk, one delta per governing step, and an end cell
`=SUM(...)` that must equal the recommended walk. `HBU_Flags` lists every add-on and solver flag per strategy.
`charts/` holds `chart_data.json` and three SVGs (walk by strategy, value bridge, bear / binding / bull), each carrying
the SHA-256 of the data it was drawn from; `layouts/` the to-scale demising plans.

`tieout` compares the workbook with the one the engine writes: the same zip parts (no drawing, image, comment or VML part), each byte for byte except the `docProps/core.xml` created / modified timestamps (an edited theme or title fails), every layout SVG regenerated and compared, no defined names, and on every cell the value or formula text, number format, whole font, fill, border, alignment and protection objects (theme colour and tint included), comment and hyperlink; column widths, row heights, hidden rows, columns and sheets, sheet view settings and cached formula values; the calculation mode must be automatic. It also compares `results.json` and the full text of each SVG, reads the workbook with its formulas and evaluates them itself (no spreadsheet application, no cached
value), re-runs the engine from `deal.json`, and fails on any difference. Beyond equality it re-verifies every leg at
its price (the floor holds at the leg and fails USD 2 above it), re-derives each floor from MAX(10%, UST + 550 bp) and
the add-ons the deal implies, checks every walk cell's formula text, refuses a governing value on a sensitivity row
and any bridge step that reads a non-governing row, and checks each SVG's data hash.

## Known limitations

- Bear / bull walks flex rent, lease-up downtime, exit cap and capex only; they are report-only and skip the citation
  gate on purpose (they are not walks that govern).
- The after-tax line is a simplified federal pass-through (39-year building, 15-year capital, 1250 recapture), report
  only.
- A storage operator's expense ratio that includes management or R&M double-counts them (stricter, never looser).
- `ora_walk` component mode has no refi or levered lines; the full UNDERWRITE model owns them.
