---
name: "lease-generation"
description: "Use to turn an LOI, term sheet or typed deal terms into an execution-ready new lease on ORA paper, with a redline and LOI conformance memo. Triggers: generate the lease, draft the lease from this LOI, new lease for a suite. Not amendments (lease-addendum) or grading (lease-form-qc). Draft only."
---

# lease-generation — LOI/term sheet → execution-ready ORA lease (v1.8.2)

## BODY TRIGGERS

Full trigger and routing text moved from the frontmatter description to keep the skill listing within its size budget:

Oxford Realty Advisors NEW-LEASE production skill: LOI, term sheet or typed deal terms to an execution-ready lease on ORA paper, with redline and LOI conformance memo. Use when the user says: generate the lease, draft the lease from this LOI, fill in the lease template, new lease for [suite/tenant], lease from these terms, or uploads an LOI/proposal and wants a lease. NOT amendments (lease-addendum), template maintenance (masterlease-jurisdiction-rebase), counterparty paper (legal-intelligence), LOIs (loi-generation), or grading an EXISTING lease against its LOI (lease-form-qc LOI-Lease Audit mode). Draft only; send needs confirmation.

Per-deal production skill. It sits between the two skills that already exist on either side of it:
`masterlease-jurisdiction-rebase` **maintains** the property templates; `lease-form-qc` **grades** a lease.
This skill **produces** one. It never grades its own output — the QC gate is the independent scanner.
When a lease already exists (broker- or counsel-drafted, or a prior run) and the ask is whether it matches
the LOI, do not enter this pipeline — run `lease-form-qc`'s LOI ↔ Lease Audit mode, which reuses this
skill's register schema and `--loi-conformance` and adds the reverse pass and mechanics.

Proven end-to-end on one real Maryland flex lease (2026-09): legacy draft failed
46/52 scanner checks and conformed to 7 of 16 LOI terms; the produced lease passed 51/52 (F5 Ohio-only), conformed
to every LOI term, with a validator-clean tracked-change redline from the same op list.

## Ratified positions (lease-form-qc, 2026-08-03) — apply by default, log every departure
1 modified gross w/ base year = calendar year of Commencement Date · 2 individuals join as **joint-and-several co-tenants, never a guaranty** · 3 deposit = 1.0× monthly by default, up to 3.0× by credit (when to go above 1×: `lease-form-qc` position 3; record the reason) · 4 late fee 10% + 18% default interest with usury savings clause · 5 flat Hazardous Materials ban, no carve-out · 6 no extension option by default.
An LOI can compel a departure (a gross deal, an option). Record it in the register's `ratified_position_departures` and in the memo. Never depart silently and never re-ask a settled position.

## Hard rules
- **Never fabricate deal facts.** Every register field has a `source`. LOI silent → ORA default (state it) or a bracketed blank, never an invented value. Project name, SF, proportionate share, meter configuration: verify against executed leases at the property / Notion Property Register, not the broker's marketing name.
- **Never draft from the last executed lease.** Template = the rebase output for the property/state. If none exists (legacy-form buildings), say so, use the best executed form at that property as the base, flag "re-paper onto master when available", and expect ~40+ scanner failures to clear via the modules.
- **Placement by heading title, never by section number.** All insertions are sub-level (Heading 2/3) inside existing sections except RIGHTS RESERVED BY LANDLORD, which goes after COVENANTS OF LANDLORD. Any Heading-1 insertion above SUBORDINATION breaks "Section 24"-type references — run the audit.
- **Every tenant ask is granted in full and bounded** by landlord conditions (see `references/clause-modules.md`). Do not strip conditions to "simplify".
- **Tracked changes are real** (`w:ins`/`w:del`/`w:pPrChange`), produced by the engine, validated with the docx skill's `validate.py --author`. Never a clean overwrite presented as a redline.
- **Outbound send = Hard Invariant 1.** Draft only. Sign as the property LLC.

## Procedure

### 0. Intake → DEAL-TERMS-REGISTER
Read the LOI/term sheet/e-mail. Build `deal-terms-register.json` per `references/deal-terms-register.schema.json`
(`references/example-register-synthetic.json` is a filled example). Compute the rent schedule for **every**
lease year including option years (escalation type from the LOI; if the LOI is silent, flat for the primary term and
raise a decision gate for option rent — recommend 3% compounding). Compute proportionate share from Notion Property
Register total SF. Pull landlord entity/notice block from the property's executed leases. List `decision_gates` and
`open_items`. Ask Gabriel **once**, with all gates in one message, only if a gate is material (option rent basis,
escalations not in the LOI, meter basis, personal co-tenant when the LOI names only the entity — position 2 says add
the individual; confirm identity).

### 1. Template
`python3 scripts/docx_edit_engine.py dump <template.docx>` — confirm it is the property template (footer tag
"ORA Master Lease v…", parcel number in §1) and list paragraph indices/styles. On a template, most fields are `[TOKEN]`s:
`python3 scripts/docx_edit_engine.py fill <template> tokens.json <out>` (body + footers; reports counts; any token
found 0 times is a fill error). Then apply modules for anything the master does not tokenize.

### 2. Ops file → build
Write `ops.json` (format in the engine docstring). Take module text from `references/clause-modules.md`, fill
`{PARAMS}` from the register, refs by `{"match": "HEADING TEXT"}`. Standard op order: §1 defs/as-is carve-out →
§2 term/delivery/option → §3 rent schedule → §4 expense structure → §6/§13/§14 conformity → §10 utilities →
§11 maintenance → §18/§19/§23/§24/§25/§26 conformity → §20 parking → §27 landlord work → §28 broker → §29 notices →
RIGHTS RESERVED insert → MISC (b)/(e)/(f)/(j)/(k)–(p) → seals → exhibits → footer → strip_highlight/strip_nbsp.
```
python3 scripts/docx_edit_engine.py apply <base.docx> ops.json <clean.docx>
python3 scripts/docx_edit_engine.py apply <base.docx> ops.json <redline.docx> --redline --author "Oxford Realty Advisors"
```
Exhibits: A = suite plan (+ office location + Overnight Parking Area) — "TO BE ATTACHED" is acceptable in a draft,
never in an execution copy; B = Rules and Regulations; C = Landlord Work spec, only when the deal has one.
- **Letters follow the base document.** Every ORA master assigns A and B as above. On a legacy executed form, keep the
  letters it already uses and give the Landlord Work spec the next free one. Never use one letter twice.
- **Exhibit B:** if the template already contains the rules, as the multi-tenant modified-gross short form does, use
  those and attach nothing more. If it only refers to them, attach the highest-version
  `ORA_MasterLease_ExhibitB_RulesAndRegulations` template from the root of `Business/Leases All properties/`, the same
  folder as the masters, never from its `archive/`. If that file is not available, list it as an open item; never
  write rules from memory.
- **Adding Exhibit C:** on every master, add it to the "Exhibits:" line of the Basic Lease Information. On the v2.x
  masters, also add it to the list in §1 ("The exhibits to this Lease are: …"). Include the "Landlord Work Exhibit"
  paragraph of module M-09, which makes the spec part of the lease; the gate scripts do not catch it if it is missing.

### 3. Gates (all four, in this order; fix and rebuild until clean)
1. `validate.py <clean> --original <base>` and `validate.py <redline> --original <base> --author "…"` → **All validations PASSED**.
2. `python3 scripts/xref_audit.py <clean.docx>` → section map + findings. Zero HIGH; every "Exhibit referenced but not
   attached" resolved or listed as an open item; any unfilled `[TOKEN]` or module `{PARAM}` = BLOCK.
3. `lease-form-qc` scanner on the clean file. Target **0/52** on a master-derived lease. Acceptable residuals must be
   named and justified in the memo: F5 (Ohio seal check — inapplicable in MD/other seal states), F21 on v3.x with M-02 (see M-02), T1 blanks deliberately
   left for the tenant (or convert to underscores), B7 only if Gabriel chose Premises-only notice.
4. **LOI conformance matrix**: one row per register field → lease section → CONFORMS / CONFORMS+ / PARTIAL /
   MISSING / CONFLICT. Nothing ships with PARTIAL/MISSING/CONFLICT unless Gabriel resolved it as a gate.
   (`lease_qc.py --loi-audit` runs Gate 3 and Gate 4 in one call.)
Render to PDF (`soffice --headless --convert-to pdf`, never Print-to-PDF) and look at the pages: numbering 1…N
continuous, sub-items (a)(b)(c), schedule lines, signature seals, exhibits.

### 4. Deliverables (deal-file naming: `[Address] [Purpose] [MM-YYYY]`)
`<Address> Suite <X> Lease <Tenant> <MM-YYYY> v0N.docx` · `.pdf` (text layer) · `… v0N REDLINE vs <base>.docx` ·
`YYYY-MM-DD_<Property>-<Suite>_LOI-Lease-Conformance-Memo_v0N.docx` (ORA style guide: matrix, numbering audit,
position departures, decision gates, open items, counsel-pass list). Save the register alongside. Present files;
state residual scanner items and open items in ≤6 lines.

### 5. Close-out
Record in memory: decision-gate resolutions (option rent basis, escalations), verified project name/meter basis,
and any new module or template defect discovered → route template defects to `masterlease-revision-cycle`.

## State overlays (minimum; counsel pass remains)
- **MD**: no recording ≤ 7 yrs (RP § 3-101); keep "under seal" + "(SEAL)" (12-yr specialty SOL, CJP § 5-102); no commercial
  duty to mitigate (*Circuit City v. Rockville Pike JV*, 376 Md. 331 (2003)) — qualifier "except to the extent required by law"
  still added; dual-agency consent (BOP § 17-530); e-sign Com. Law § 21-101; venue = county district/circuit court.
- **OH**: total term incl. options > 3 yrs → R.C. 5301.01 acknowledgment; mitigation qualifier required (*Frenchtown v.
  Lemstone*); seals abolished (drop "(SEAL)"); e-sign R.C. Ch. 1306.
- **MO/KS/IN/WI/TN**: use the rebase overlay; if none exists for the state, stop and say so.

## What this skill does not guarantee
Conformance to the LOI, the ratified positions, the scanner and internal consistency — yes. Substitute for state-law
counsel review — no. Every memo ends with a counsel-pass list (acceleration formula, attorney-in-fact estoppel,
notice-to-quit waiver, state-specific items).

## Files
- `scripts/docx_edit_engine.py` — JSON-op editor: set_body / replace_all / sub / sub_all / append / insert_after /
  delete / restyle / fill_tokens / footer ops; clean or tracked-change output; `dump` lists paragraphs.
  Requires `lxml` (non-stdlib): `pip install lxml`.
- `scripts/xref_audit.py` — reconstructs auto-numbering; flags missing numeric/title targets, fragile
  "this Section N", unattached exhibits, undefined quoted terms, unfilled `[TOKEN]`s and `{PARAM}`s (tables, headers and footers too). Also requires `lxml`.
- `references/deal-terms-register.schema.json` — register schema. `references/example-register-synthetic.json` — filled example.
- `references/clause-modules.md` — M-01…M-13 landlord-drafted modules with parameters and scanner-canonical phrasing.

## Handoffs (Code surface)
- `masterlease-revision-cycle`: tokenize M-03 (option), M-05 (gross §4 variant), M-04 (schedule block), M-08
  (overnight parking), M-09 (landlord work + its exhibit), M-01 defs into the master (v2.7) so this skill becomes a pure
  token fill + module toggle; rebase each remaining property template and re-paper its suites over time.
- `lease-form-qc`: ~~FILENAME/DOCPROPERTY check, "LOI conformance" mode, and the v2.7 Code-surface list (T3 blanks,
  T4 exhibit stubs, BLI diff, schedule recompute, `open_items` carry-through, composed `--loi-audit`)~~ — shipped
  in lease-form-qc v2.8.
- `package-and-stage-skill`: package into ora-skills via tools/package_skills.py.

## Changelog
- v1.8.2 (2026-12-22) — ratified position 3 now matches `lease-form-qc` as re-ratified 2026-12-10: deposit 1.0× by default,
  up to 3.0× by credit. It read as a fixed 1.0×. No lease wording, engine, schema or gate change.
- v1.8.1 (2026-12-22) — Worked examples and source notes generalised. No procedure, check, threshold, figure used by a tool, or governor constant changed.
- v1.8 (2026-12-19) — tools only, no lease wording changed. `xref_audit.py` reports an unfilled module `{PARAM}`, a
  leftover `{a|b}` choice, long square blanks and drafting notes (`[UNIT ADDRESS — …]`, `[OPTIONAL MODULE …]`) and half
  a blank, and now reads tables, where a `[TOKEN]` was missed before. The required counsel-review note is LOW, not a BLOCK.
  `docx_edit_engine.py`: inserted headings take the master's style and number without a `templates` override (every ORA
  heading carries its own numbering, which the engine used to skip), it warns when a form has no heading to copy,
  indented paragraphs are valid, restyling keeps a section break, and the documented `PAGEBREAK` paragraph works. Tests run on every repo master: `tests/test_lease_tooling.py`.
- v1.7 (2026-12-19) — **lease wording changed (Gabriel in-turn 2026-12-19):** on v2.x with M-02, the Lease Year proviso
  now matches the v3.x rule, so a mid-month start no longer leaves the final month outside the last scheduled Lease
  Year. The second definition in the rent section is deleted. Both forms state that the first year's Annual Base Rent
  excludes the prorated partial month. On a mid-month start each escalation falls up to a month
  later than under the old proviso. Says how to keep v2.x schedule dates tied to
  the actual start on NNN, base-year and gross leases. No engine or gate change.
- v1.6 (2026-12-19) — **lease wording changed (Gabriel in-turn 2026-12-19):** M-02 no longer leaves a fixed Commencement
  Date on the front page, which on the v3.x form controls over the body and would override the delivery formula.
  Adds front-page lines for both forms, a v3.x Term paragraph that keeps the form's payment, insurance and early-entry
  terms, and two delay-clause edits: Tenant Delay cannot move the start before the Target Commencement Date, and v3.x
  omits rent for early entry. Five more approved edits: signing and early-entry sums are excepted from the delay
  clause; the v2.x expiry no longer adds a month on a first-of-month start; the v2.x body drops its fixed base year and
  takes effect on full execution; v3.x makes rent for a partial first month due at the start, not at signing. Used only with Landlord Work; it drops the v3.x late-signing clause. Corrects the
  placement instruction, which would have overwritten the v2.x Lease Year definition. Explains what F21 should and
  should not report. No engine or gate change.
- v1.5 (2026-12-19) — **lease wording changed (Gabriel in-turn 2026-12-19):** M-01's as-is carve-out is now written out
  in full for each form, used only with Landlord Work. On the v3.x form it also reaches "no obligation to make any
  alterations or improvements", which the old shorthand left unclear. It now excepts Landlord's obligation to perform
  the work instead of the work itself, so the finished work is accepted under M-09. No engine or gate change.
- v1.4 (2026-12-19) — exhibit letters corrected to match the masters: B = Rules and Regulations, C = Landlord Work
  spec (was B = Landlord Work, C = Rules v1.2). Following the old text on a master would have produced two Exhibit Bs
  or a reference to the wrong one. Names no rules version, so it cannot go stale. Removed the claim that the module
  library carries a fallback rules set; it does not. M-09, the register schema description and the example register
  follow. The register key `exhibit_b_spec` keeps its name so existing registers still load.
  **Lease wording added (Gabriel in-turn 2026-12-19):** M-09 gains a "Landlord Work Exhibit" paragraph, used only
  when a spec is attached. It incorporates the exhibit and makes the Section control over it. No engine or gate change.
- v1.3 (2026-11-08) — the filled example register is now fully synthetic: `references/example-register-synthetic.json`
  (fictional parties marked "Example"/"fictional", Example addresses, round-number rent). The former example
  was built from a real deal and carried tenant data (audit row `tenant-pii-in-shipped-example-register`); it is
  untracked without a history rewrite and kept on disk only. The schema's `deal_id` example is neutralised.
  New CI gate `tools/test_example_registers_synthetic.py`: every `*example*register*.json` outside `_archive/`
  must carry `"_synthetic": true` and example/fictional markers on every party, person, address and email field.
  No procedure, module, engine or governor change.
- v1.2 (2026-09-24) — routing/handoff note only. Gate 4 notes that `lease_qc.py --loi-audit` runs Gate 3 and Gate 4
  in one call; the Code-surface handoff to lease-form-qc is marked shipped (v2.8). The register schema's
  `open_items` gained an object form (`resolution`, `lease_clause`) — see `references/`. No procedure, module or
  engine change.
- v1.1 (2026-09-24) — routing only. Description and intro now send "does the lease match the LOI" (an existing
  lease + LOI) to `lease-form-qc`'s LOI ↔ Lease Audit mode; this skill produces, that one grades. Handoff list
  updated for lease-form-qc v2.6/v2.7. No procedure, module, engine or schema change.
- v1.0 (2026-09-07) — initial. Engine, xref audit, register schema, 13 modules, four-gate procedure. Built from the
  first end-to-end run.
