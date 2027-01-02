# Walk-price validity: which stored walks must be re-solved (v4.90)

**This table is the only list.** Every skill that acts on a stored walk reads it: `loi-generation` QC #23, the `deal-execution` walk-price check, the `acquisition-proposal-generation` price gate, and any later reader. None keeps its own list of versions. Before v4.90 each did, and none was updated for v4.88.

**How to use it**

1. Take the **current walk**: the last `RE-SOLVED v4.37 (YYYY-MM-DD): $X` line in `Notes / Flags` if present, otherwise `Walk Price` (walk-record rules: `references/replacement-cost-and-submarkets.md`, "Pre-v4.37 walks"). `v4.37` in that line is a fixed label. It does not say which version solved the walk; **the date does**.
2. Compare the walk's solve date with each row marked **Yes**. The walk is stale when it was solved before that version **and** the deal matches the row. A walk solved on the version's own date or the day after counts as older unless its record names the version: some versions were committed the day after their date.
3. **Unknown counts as a match.** No solve date, no year built, or no record of how downtime or tenancy was set means re-solve.
4. A stale walk is re-solved under the current version before any price is compared with it. An exception ratified against a stale walk is re-ratified against the new one.
5. If this file cannot be read, stop: do not draft, send or advance at a price.

| Version | Date | Re-solve? | A walk solved earlier is stale when |
|---|---|---|---|
| v4.88 | 2026-12-21 | Yes | (a) the building was built before 1970 (original year, never the renovated one) and is not multifamily: the default capital reserve rose from USD 0.15 to USD 0.50/SF/yr and comes out of NOI. Not stale if the walk already carried at least USD 0.50/SF, or a roof override that STAGE 2.10 item 3 allows is documented. Or (b) the walk rests on lease-up downtime with no signed lease or leasing-broker opinion behind it: the default is now the longer of the metro months-to-lease and the Lease-Up Assumption Block figure. |
| v4.82 | 2026-12-18 | No | The single/two-tenant path can only lower IRR add-on (b), so an older walk is the same or lower. Re-solve to use the higher walk. |
| v4.79 | 2026-12-18 | No | DC multifamily only. Deals first underwritten before 2026-12-18 keep their recorded floor and report both. The refi rate is reported and does not set the walk. |
| v4.71 | 2026-12-06 | Yes | the property is multifamily with an itemized capital plan: reserves fell to USD 0 while the plan gained required items, so the walk can move either way. |
| v4.70 | 2026-12-06 | No | DC multifamily pilot tier, retired for new deals by v4.79; the v4.79 row governs. |
| v4.66 | 2026-12-01 | No | The highest-and-best-use engine prices additional strategies. It does not change the walk of a strategy already solved. Re-solve to have those strategies considered. |
| v4.64 | 2026-12-01 | Yes | recoveries were modeled as one building-wide percentage or from an "NNN" label, not from each lease's own recovery ratio (caps, base years and stops): recoveries are now modeled per suite, which moves NOI. |
| v4.61 | 2026-11-24 | Yes | the property is in DC: the governing property-tax case moved from A to B. |
| v4.60 | 2026-11-24 | Yes | the property is multifamily: the IRR add-on was removed while operating-cost floors and reserves were added, so the walk can move either way. Rows already logged then are re-solved only on Gabriel's instruction (v4.60 changelog); ask before making an offer on one. |
| v4.58 | 2026-11-23 | Yes | the deal meets a Mixed-Use Component Lens trigger (`references/underwriting-conventions.md`, "Fires when") and no `COMPONENT LENS` line carries the walk's date, or the walk is a v4.57 lens walk (IRR leg only). On a lens deal the current walk is the lens's binding walk (the lower of Base and Downside), never the Base walk. |
| v4.55 | 2026-11-16 | Yes | the property is in the Milwaukee area (exit cap 8.75%), or the walk is a portfolio walk that includes an Amendment H premium, or a suite is finished office (longer rollover downtime). |
| v4.54 | 2026-11-14 | Yes | `ora_walk` solved it with rollover inputs: the earlier rollover model was looser than doctrine. |
| v4.53 | 2026-11-14 | Yes | the deal carries a land credit or any IRR add-on introduced then: single tenant or a tenant over 50% of rent, tertiary market or satellite, environmental-heavy use without a clean Phase II, new operating competency. |
| v4.52 | 2026-11-14 | Yes | `ora_walk` solved it for a deal with lease-up or a lease expiring in the hold: the earlier solver did not time cash rent or model rollover. |
| v4.40 | 2026-10-30 | Yes | the building is more than 50% vacant at close (IRR floor +100 bps), or failed marketing is documented (longer lease-up downtime), or the walk is for a portfolio of 2 to 5 buildings (Amendment H). |
| v4.37 | 2026-10-27 | Yes | always. Every walk solved before v4.37 is stale, whatever the deal. |

**Keeping it current.** A doctrine change that can move a walk adds a row here in the same commit, dated as in `references/version-index.md`. `tools/test_walk_validity.py` fails when a version whose "Constants changed" cell is not "none" has no row. It cannot catch a version marked "none" that still moves a walk, as v4.52, v4.54 and v4.64 did, so decide that by hand.
