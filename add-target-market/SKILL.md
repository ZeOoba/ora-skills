---
name: add-target-market
description: "Use when Gabriel ratifies a new ORA acquisition target market or cluster (or promotes entry to established): runs the full parity sweep across target-markets.json, acquisition-underwriting, deal-comparison, market-monitor, daily-brief, scan tasks, Notion selects and memory."
---

# Add Target Market (parity sweep) (v1.1.1)

A market is ratified in one sentence and implemented in a dozen places. Louisville (2026-08-05) was reported at full parity while three consumer skills stayed stale for 10 days (`target-markets.json` changelog_1_10). Chicago–Greater Cook County (2026-09-29) touched two skill cards, two Notion selects and a multi-block Code patch. This skill makes the sweep one procedure with a closing proof.

## Preconditions (stop if any is missing)

0. **Cluster freeze, checked first.** Read the `cluster_freeze_*` field in the repo-root `target-markets.json`. While it is in force and its conditions are unmet, STOP for any NEW cluster, even with a ratification in hand: report the freeze and what is still open, and change nothing. Only Gabriel lifting or amending the freeze itself clears this. An entry-to-established promotion is not covered by the freeze and may proceed.

1. **Gabriel's in-turn ratification**, quoted with date. A proposal or a memo recommendation is not ratification.
2. The ratified facts: canonical market name (exact string), tier (entry / established), geographic scope and exclusions, exit cap, and whether a new state enters the footprint.
3. Surface: every repo write happens on **Claude Code** in `ora-skills`. From Cowork, do only the Notion steps and the skill cards, then hand the rest to Code with a base-stamped patch (`acquisition-underwriting` POST-RUN LESSON CAPTURE rule).

## Derived inputs (source every figure; no placeholders in ratified doctrine)

- **Exit cap:** nearest established peer + 25–50 bps for an entry cluster (acquisition-underwriting UNDERWRITING CONVENTIONS), bracketed by live market cap-rate prints. State the peer and the prints.
- **RCT v03 row:** from `acquisition-underwriting/references/cw-2025-construction-costs.json` (fallback `~/.claude/scheduled-tasks/ora-deal-sourcing-scan/skills/cw-2025-construction-costs.json`) using the reference file's own method: `b` from the metro's small/next tiers, premium `(109200/derivation.referenceSf)^b`, POINT = hard × premium × `derivation.softCostMultiplier` × `derivation.escalation` (all three from the derivation block of acquisition-underwriting's private RCT table, see `tools/RCT_TABLE.md`; never write a derivation parameter or any RCT figure into a committed file), LOW = 0.90×, HIGH = 1.10×. Not in the guide → mark [PROXY: nearest metro] and add the market to the always-DENOMINATOR-SENSITIVE list.
- **Reassessment row** if the state is new to the footprint: reset behavior, ratio/cap mechanics, transfer tax, entity-deal note, abatement levers — each sourced.
- **Baseline metrics:** vacancy, YoY change, rent, absorption, pipeline, cap rate — source + date; blended vs shallow-bay stated; unknowns null, never guessed.

## Touch list (all of it, every time)

| # | Target | Change |
|---|---|---|
| 1 | `ora-skills/target-markets.json` (repo root, the ONLY source) | cluster record (including a `replacement_cost_moat` block seeded `UNTESTED`, D53), `acceptable_states` if a new state, version + `updated`, `changelog_1_N` |
| 2 | Consumer packages (acquisition-underwriting, deal-comparison, market-monitor, daily-brief) | **Do NOT copy the JSON into skill dirs.** `tools/package_skills.py` injects the repo-root file at package time (SHARED_ROOT_DEPS); a copy in the skill dir creates a duplicate zip entry. Repackage all four via `package-and-stage-skill`; Gabriel clicks Save |
| 3 | `Investment Candidates -- 2026/target-markets.json` mirror | byte copy of #1 (OneDrive Business write — ask once) |
| 4 | acquisition-underwriting SKILL.md + the private RCT table | SKILL.md: Gate 3 cluster list + Nth-cluster sentence, and the H1 version. RCT row: **never in a committed file**; add it to the private table by `tools/RCT_TABLE.md` "Changing a value" (Gabriel's in-turn ratification required), and add the market's solver key (no figure) to `RCT_MARKETS` in `scripts/ora_walk/rct_table.py`. **Change in the same PR:** `scripts/ora_walk/doctrine.py` (`EXIT_CAPS`, `MARKET_ALIASES`, and `DENOMINATOR_SENSITIVE` if proxy); `scripts/fixtures/rct-table.synthetic.json` (`markets` entry and `markdownTable` row, invented figures only); the pinned lists in `scripts/test_walk_solver.py` and any market count or key in `scripts/test_rct_table.py`; the market order in `tools/RCT_TABLE.md`; and `RCT_MASTER_ALIASES` in `tools/package_skills.py` if the shared table names the market differently. **Order:** merge that code PR first, then update the private table, then repackage. The loader refuses any table whose market list or order differs from `RCT_MARKETS`, so keep the gap between the two short: until both are done, the solver and the packager refuse the table |
| 5 | acquisition-underwriting references + changelog | `underwriting-conventions.md` exit-cap line; `replacement-cost-and-submarkets.md` DENOMINATOR-SENSITIVE list if proxy; `state-reassessment-matrix.md` row if new state; drift-sweep market count in both `screen-stages.md` and `outcome-feedback-and-backtest.md`; `doctrine-rationale-and-incidents.md` mirror lines; `market-and-cost-calibration-data.md` RCT provenance paragraph (no figures); version entry per the rule in `version-index.md` (index row + `versions/CHANGELOG.md`) |
| 6 | deal-comparison SKILL.md | Market Cluster Fit list (entry = 4, established = 6) + changelog |
| 7 | market-monitor SKILL.md | profile block, heading date, cross-market table column + count |
| 8 | daily-brief SKILL.md | Sections 1–2 scope lines + changelog (keep frontmatter version token in step) |
| 9 | Scheduled tasks `ora-entry-market-scan` / `ora-deal-sourcing-scan` | market list in the task SKILL.md only; never re-register, never splice registry JSON; confirm with `fleet-status.py` |
| 10 | `ora-millage-lookup` + `county-parcel-screen` registries | county/assessor endpoints (V with date, or U) |
| 11 | Notion `bcfe4a03` Market select + `caa809b7` Metro select | `ALTER COLUMN ... SET SELECT(...)` listing EVERY existing option with its current color plus the new one; afterwards verify every pre-existing option URL/UUID is unchanged |
| 12 | `ora-skill-text-audit` class (j) | alias mapping for the Outreach Metro label |
| 13 | Memory narrative twin + `event_log.md` | cluster list line; dated history in event_log only |

## Parity proof (the task is not done until this passes)

1. Repo-root `target-markets.json` validates (`python -m json.tool`), carries the new version, and the cluster count matches the count stated in acquisition-underwriting, market-monitor and the drift-sweep line.
2. `git grep -n "<canonical name>"` hits every file in rows 4–10, with two exceptions. The private RCT table is not in git: check it by passing its path to `rct_table.load()`, and report pass or fail, never a figure. The row 4 script, fixture, test and `tools/` files use the solver key, which can differ from the canonical name (`Chicago-Cook IL` for `Chicago–Greater Cook County IL`): grep them for the solver key. Then list any `consumers` entry of `target-markets.json` with no hit.
3. After repackaging, `python tools/reimport_correlate.py precheck` passes for all four consumer packages (the injected JSON byte-matches the repo root, raw or EOL-normalized), and after Gabriel's Save the cache copies do too.
4. Notion selects contain the new option; pre-existing option UUIDs unchanged.
5. `doctrine-integrity-probe` passes (H1 marker matches the new acquisition-underwriting version).
6. Report every row of the touch list as APPLIED / SKIPPED (reason) / PENDING (whose action), with base hashes. "Full parity" may be claimed only when rows 1–13 are APPLIED and checks 1–5 pass.

## Out of scope

Scorecard weights, Stage 1 floors and governor constants never change in this procedure. Promoting a cluster from entry to established also changes Ruling 3 satellite eligibility and deal-comparison's score (4 → 6); run the same touch list with that change.

## Changelog

- v1.1.1 (2026-12-22): Added precondition 0 (cluster freeze). Rows 4 and 5 now point to the files that hold each item since the acquisition-underwriting v4.81 split, and the RCT row goes to the private table only. Row 4 lists the constants, fixture and tests that change with `RCT_MARKETS` and the order (code before private table); parity check 2 exempts the private table and uses the solver key for script files. No market, score, cap or governor changed.
- v1.1 (2026-12-19): D53. Touch-list row 1 seeds the new cluster's `replacement_cost_moat` block as `UNTESTED`; market-monitor's MARKET SELECTION TESTS fills it. No other step changed.
- v1.0: initial parity sweep.
