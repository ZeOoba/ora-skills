# lease-form-qc — Short-form mode, power-rights standard and mutation suite (moved VERBATIM from SKILL.md, v2.12.3)
Moved VERBATIM from SKILL.md in the v2.12.3 core-first split; the governing core and the REFERENCE INDEX stay in SKILL.md. Paths such as references/x.md are relative to the skill folder.

### Class 5f — v3.0 SHORT-FORM MODE (added v2.10)

The v3.0 multi-tenant modified-gross master (`ORA_MasterLease_ShallowBay_MultiTenantMG_v3.0`,
~6,500 words, embedded one-page Exhibit B, optional SPECIALIZED EQUIPMENT module) is a
rewrite, not an edit of v2.7. The v3.0 registry = the v2.9 registry with:

**Unchanged (wording-agnostic, or defect-presence checks that can only add failures):**
A1, A2, A2b, A3, A4a, A4b, A5a–A5c, A6, A8, A9, A10, A11, B5, B6a–B6c, B7, B11, C1–C8, F1–F5,
F7–F12, F18, F21, T1–T4, D1, D2. (A2/A2b/A3/A9 test v2.7 section titles that v3.0 does not
use; kept active, and F22 now covers v3.0's name-based cross-references.)

**Re-anchored to v3.0 wording** (same ID, label suffix "— v3.0 anchor"; each pinned by a
mutation test proving it fires when the v3.0 provision is broken and that the v2.7 check
was blind to the same mutation):

| ID | v3.0 anchor |
|---|---|
| A7 | base-year stop ("exceed those for the Base Year") must exist, and no "net"/NNN label |
| B2 | "no duty to relet" must carry "except to the extent required by law" in the same sentence |
| B3 | every "Rent for the rest of the Lease Term" remedy clause credits net reletting proceeds / fair rental value |
| B4 | holdover multiplier on arrears, any percentage ("N% of the amount of (a)") |
| B8 | Landlord-provided water needs invoice reimbursement + sub-meter / Proportionate Share / equitable allocation |
| F6 | "(5) Business Days after it is due / late" with "Business Day" undefined |
| F13 | Operating Costs "excluding costs billed directly to any tenant" |
| F14 | property insurance "all risks of physical loss (special form)" |
| F15 | "only out of Landlord's interest in the Project" + member/manager/officer/employee/agent enumeration |
| F17 | HVAC "preventive-maintenance contract" (either spelling) |
| F19 | no premises-only Tenant notice routing; TENANT NOTICE ADDRESS block present |
| F20 | escalation → "set out in the following schedule" + "the Rent Schedule controls" |

**N/A on v3.0 (reported, never failed or passed):** **F16** excess-rent/profit capture —
v3.0 deliberately has none (sole-discretion consent, cost reimbursement only; ratified v3.0
position, 2026-10-08 run memo).

**New v3.0 standards:** **F0** (BLOCK) form/mode mismatch · **F22** (HIGH) dead
"the <Name> section" cross-reference (must resolve to a caps heading or run-in sub-heading —
catches a Specialized Equipment module deleted without its references) · **F23** (HIGH)
relocation right present (v3.0 position: none) · **F24** (MED) financial-statements demand
present (v3.0 position: none) · **F25** (MED) Rules and Regulations exhibit not embedded (any exhibit letter), a stub, or referenced under a different letter than the one attached (v2.12.1) ·
**F26** (HIGH) Specialized Equipment module half-deleted, or its `[OPTIONAL MODULE …]`
instruction left in an execution copy · **L1** (HIGH, v2.12) Rent collected more than one
month in advance — needs lender consent where the loan bars it (read the prepaid-rent
covenant in that property's loan documents); options: lender consent, restate the excess as additional
security deposit, or collect one month · **R1** (LOW, v2.12) readability for small tenants:
over 9,000 words, average sentence over 32 words, or more than 10 sentences over 80 words.

### Class 5g — POWER-RIGHTS STANDARD FP1–FP8 (added v2.10; PENDING until v2.8 NNN / v3.1 MG)

Provisions coming in the next builds. **Off by default:** on a v2.7 or v3.0 form each is
evaluated and printed as `PENDING` with present/absent status — never a failure, never in
the exit code. **Enforced** (normal failures) when the footer declares ≥ v2.8 (NNN line) or
≥ v3.1 (MG line), or when `--power-rights` forces it on (pre-release drafting). A
contradicted `--form` cannot switch it on. Anchors are keyword co-occurrence within one
sentence or one section window, not exact sentences.

| ID | Sev | Requires |
|---|---|---|
| FP1 | HIGH | Landlord reservation of roof/exterior rights for solar, storage, EV, telecom; revenue belongs to Landlord; no abatement; on v3.x **no relocation right** |
| FP2 | HIGH | utility/interconnection easements; planned electrical shutdowns on ≥ twenty-four (24) hours' notice |
| FP3 | HIGH | no tenant application to a utility for new/upgraded service or interconnection without consent; added capacity is part of the Project; carved out of tenant removal |
| FP4 | MED | Operating Costs exclude BOTH costs and revenues of Landlord energy equipment; roof repair/replacement not excluded merely because equipment is on the roof |
| FP5 | MED | tenant utility-data authorization within ten (10) days |
| FP6 | MED | estoppel/acknowledgment to energy-provider lessees/licensees and their financing parties |
| FP7 | MED | Landlord may install EV charging; designated charging spaces excluded from Tenant's parking allocation; Tenant keeps reasonable access for operations. **Single-tenant paper** (exclusive parking AND no parking allocation/share defined — the OH-SingleTenant-NNN conversion): the allocation element is replaced by the designation right alone, because the rebase drops the allocation fragment by Gabriel's 2026-10-15 decision ("Drop allocation sentence"); multi-tenant paper never takes this branch (v2.11) |
| FP8 | HIGH | optional TENANT BACKUP POWER AND ENERGY STORAGE module — if present: bracketed include-only-if instruction, counsel-review note, UL 9540 + UL 9540A, NFPA 855, NFPA 37 + 110, transfer switch, no back-feed. Absent = nothing to verify |

Tested on synthetic v3.1/v2.8 builds of the real masters (`tests/test_lease_qc_v30.py`):
bare v3.1 fails FP1–FP7; full provisions pass; dropping any one element fails its check.
The real Phase-1 masters (v2.8 0 of 68, v3.1 0 of 75 since v2.12, ENFORCED) are committed fixtures and
every FP check has entries in the mutation suite (below).

**Resolved (v2.11.1, Gabriel 2026-10-17):** FP8 requires the module's
`[COUNSEL REVIEW REQUIRED BEFORE FIRST USE]` note, so T1 exempts that exact string
(`T1_EXEMPT_TOKENS`) in execution copies; any other bracketed token still trips T1, and since v2.12.5
that includes the `[OPTIONAL MODULE — INCLUDE ONLY IF …]` note, which FP8 requires on a template or
working draft and fails on in a finished lease. The counsel note
therefore survives into an execution copy until counsel clears it and a human removes it --
neither T1 nor FP8 will prompt for that removal.

### Mutation suite — every check must be able to fail (added v2.11)

`tests/test_lease_qc_mutations.py`, run in CI by `tools/run_skill_suites.sh` (skill-gates
workflow). Why: the v3.0 templates passed 0 of 60 on 2026-10-08 with eleven EMPTY passes — the
v2.7 trigger wording never occurs in v3.0 text, so the checks could not fail. A green scan says
nothing about a check that cannot fail on the paper being scanned.

- **Fixtures:** the four canonical masters in `masterlease-jurisdiction-rebase/scripts/fixtures/`
  — v2.7 (60 active checks), v2.8 (68, power-rights ENFORCED), v3.0 (67), v3.1 (75). Each must
  pass 0 of N unmutated.
- **Table:** `MUTATIONS` = declarative `M(check, forms, ops, expect, why)` entries. Ops edit the
  extracted body / footer / file name **in memory** (`sub`, `re`, `append`, `drop_para`,
  `cut_from`, `drop_between`, `footer_sub`, `footer_append`, `name`, `fill_tokens`); every op
  asserts its anchor exists (`MutationDrift` otherwise), so a mutation cannot pass vacuously.
  Each mutant is re-planned through `lease_qc.plan_from_text()` (the CLI's own form resolution
  and registry) and must fail **exactly** `expect` (default: just the check). Collateral is
  declared, never ignored — e.g. B7 on v3.x also fails F19 (same notice-address line); a
  relocation right on v3.1 fails F23 and FP1; filled execution copies of v2.8/v3.1 also trip
  T1 on the backup-power counsel note (open item above).
- **Coverage gates:** the suite fails if any check active on any fixture has no mutation entry
  for that fixture, if an entry targets a check that is not active there, or if the registry's
  N/A list differs from `NOT_APPLICABLE` (today: F16 on v3.0 and v3.1, with reason).
  `test_harness_catches_an_empty_pass` proves the harness itself: scanning v3.0 with the v2.7
  registry leaves 11 re-anchored mutations undetected, and a stubbed always-pass check is caught.
- **Rule (masterlease-revision-cycle Phase 3):** every new check ships with a mutation entry for
  every fixture where it is active, and the suite must be green before a master is parked. A new
  master revision is added to `FIXTURES` / `ACTIVE_COUNT` with its own entries.
- `MUTATION_REPORT=1 python3 -I -B tests/test_lease_qc_mutations.py` prints the coverage table.
  Runtime ~15 s for 290 mutants (`_sentences` / `_paras` / `_linewise` are memoised).
