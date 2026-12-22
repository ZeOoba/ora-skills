# lease-form-qc — LOI conformance and LOI-Lease Audit (moved VERBATIM from SKILL.md, v2.12.3)
Moved VERBATIM from SKILL.md in the v2.12.3 core-first split; the governing core and the REFERENCE INDEX stay in SKILL.md. Paths such as references/x.md are relative to the skill folder.

## `--loi-conformance` mode (added for the lease-generation handoff)

```bash
python3 scripts/lease_qc.py --loi-conformance <deal-terms-register.json> <lease.docx> [--json]
```

Replays lease-generation's own "LOI conformance matrix" gate (that skill's SKILL.md
"3. Gates", item 4) as a scanner-owned, testable output instead of a manual judgment
call: loads a `deal-terms-register.json` (schema at
`lease-generation/references/deal-terms-register.schema.json`), reads the drafted
lease's text, and emits one row per field category — landlord, tenant, co_tenants,
premises, use, term, options, rent, expense_structure, utilities, security_deposit,
parking, landlord_work, maintenance, insurance, broker, signage (17 total) — each a
**CONFORMS / CONFORMS+ / PARTIAL / MISSING / CONFLICT** verdict. Not every schema leaf
has its own row: `special_provisions` (a heterogeneous array of ad-hoc clauses with no
fixed shape to match against) and a handful of already-covered categories' own
sub-fields (`utilities.gas`/`.trash`, `parking.allocation`/`.vehicle_class_cap`) are not
independently verified — treat a CONFORMS row as "the fields this mode checks conform,"
not "every negotiated term in this category was verified," and cross-check those
specific sub-fields by hand. Text and `--json` report shapes both follow the standard
scan mode's conventions. Exit codes: **0** = every row CONFORMS/CONFORMS+, **1** = at
least one PARTIAL/MISSING/CONFLICT row (matches the matrix gate: "nothing ships with
PARTIAL/MISSING/CONFLICT unless Gabriel resolved it"), **2** = usage / register-load /
lease-UNREADABLE error, including a malformed register (not a JSON object) or a missing
lease file — a single malformed FIELD inside an otherwise-valid register degrades just
that row to MISSING (with a `could not evaluate` detail) rather than crashing the whole
matrix. The **rent** row compares every row of the
register's schedule with the lease row for the same year: a different figure is CONFLICT, an
unstated row is PARTIAL, and a lease that states only Year 1 plus the escalation conforms only when
the register's rows follow that escalation to the cent. CONFORMS also needs every figure stated as
rent to be explained by the register: a leftover figure (a dollar holdover rent, say), a different rent
in a block that also names other charges, a dollar step, a second or not-yearly or late-starting
escalation, or a year the register splits into two rents is PARTIAL, to be checked by hand. The **security deposit** and **general
aggregate** are read from their own clause; an equal amount elsewhere in the lease is PARTIAL
(v2.12.13). This is a separate code path from the standard 60-check scan (different question, different
source of truth, different output shape) and does not add to `checks_run`.

---

## LOI ↔ Lease Audit — standalone mode (added v2.7)

**Trigger:** an LOI and a drafted lease arrive together and the question is "do they
match" — whoever drafted the lease (broker, counsel, a prior session, or
`lease-generation`). This is the grading twin of `lease-generation` Gate 4 (which runs
*inside* production) and of `deal-execution` Workflow 2A (PSA vs LOI, buyer side). The
matrix alone answers only "is every LOI term in the lease"; a lease that conforms on the
matrix can still carry a term the LOI never contemplated, an unanswered tenant question,
an exhibit stub, or a blank signature block. Run all five steps; report from the memo
structure in Step E. Deterministic throughout — no clarifying questions unless a
material financial assumption is genuinely ambiguous.

### Step A — LOI intake (the part no scanner can do)

1. **Operative version.** Read the header stamps ("Landlord Response m/d/yy", "Tenant
   Revised m/d/yy"), the signature block (who signed, title, date) and whether Landlord
   countersigned. A tenant-signed counter without Landlord countersignature is the
   tenant's *offer*; a lease drafted to that version is the operative acceptance — say
   so in the memo. The LOI's non-binding clause does not change this.
2. **Redlined LOI PDFs.** `pdftotext` flattens strikethrough and underline into one
   text stream: every struck phrase reads as live text ("on or about Octoberupon the
   latter of November 1"). Render the pages (`pdftoppm -r 130 -png`) and read the
   images to classify struck vs. inserted before building the register. Never build a
   register from the flattened text of a redline. Same rule for Litera/Workshare LOIs.
3. **Tenant comments embedded in the LOI** ("How are sewer and water being
   sub-metered?") go into the register's `open_items`, one per question. Each must be
   answered by the lease or by a stated property fact. A tenant question the lease
   silently contradicts is a **CONFLICT**, not a MISSING.
4. **Garble and undefined abbreviations** ("and DFH") are open items addressed to the
   drafting broker by name, never guessed at.
5. **Internal LOI contradictions** (inspection right "within 30 days of the
   Commencement Date" beside delivery "prior to the commencement date") are recorded
   as such; note which reading the lease adopted and whether it is the landlord-favorable
   one.

### Step B — Register and matrix

Build `deal-terms-register.json` per `lease-generation/references/deal-terms-register.schema.json`,
every field sourced to an LOI section number. Then:

```bash
python3 scripts/lease_qc.py --loi-audit <register.json> <lease.docx> [--json]
```

One call: the standard 60-check scan (T3/T4/D1/D2/F19–F21 included), then the conformance
matrix (18th row `open_items`: every register open item needs a non-null `resolution`
and its `lease_clause` present in the lease; string items are unresolved), then
`AUDIT: <scan failures> scan failure(s) [<n> BLOCK] · <rows> matrix row(s) · exit <code>`.
Exit = max of the two components (2 > 1 > 0). Decomposed form, same results:
`--loi-conformance <register.json> <lease.docx>` plus `python3 scripts/lease_qc.py <lease.docx>`.

Hand-check the sub-fields the mode documents as unverified (`special_provisions`,
`utilities.gas/.trash`, `parking.allocation/.vehicle_class_cap`).

### Step C — Reverse pass: BEYOND-LOI terms

The matrix is register → lease only. Walk the lease and list every operative term with
no LOI antecedent, classed:

| Class | Meaning | Disposition |
|---|---|---|
| **STANDARD-FORM** | Master boilerplate and ratified positions (late fee / default rate, assignment recapture + profit share, no-recording, relocation right, Tenant Delay, deemed acceptance, landlord-default no-offset) | List once; no action. Flag relocation when the Landlord Work is tenant-specific (custom build-out, shielding, anchoring) — it will be struck and undermines the tenant-facing tone. |
| **NARROWING** | Lease grants an LOI term but bounds it in a way the LOI did not (retaining an existing furnace inside a "new HVAC system"; carving the PM contract out of an HVAC repair cap; a fair-market floor at last-year rent; a designated area where the LOI said "outdoor areas") | Landlord-favorable negotiating positions. Report as positions, not conformance defects, and recommend they be disclosed to the tenant's broker rather than left to be discovered. |
| **USE-CONFLICT** | A form prohibition that may defeat the LOI's stated use (blank/simulated-munitions ban vs. a security training facility; flat Hazardous Materials ban vs. a packaged-chemicals user) | Must be confirmed with the tenant before release. Ratified position 5 is not softened — the *finding* is reported, per the position's own instruction. |
| **MISSING-GRANT** | An LOI grant with no lease clause at all (early access, hose bib, pylon panel) | Conformance defect. Fix before release — draft the clause landlord-bounded per `lease-generation/references/clause-modules.md`. |

### Step D — Mechanics (deterministic; scripted in v2.8 — check IDs below)

1. **Rent schedule arithmetic** (**D2**). PSF × RSF = Year-1 annual; recompute every year under
   the lease's *stated* method (compounding on rounded monthly rent vs. on annual). Any
   cent variance must be explained by the stated rounding rule, and the lease must say
   the schedule controls. Option-term rent basis stated.
2. **Proportionate share** = premises RSF ÷ building RSF, two decimals, building RSF
   verified against the property's executed leases / Notion Property Register, not the
   LOI.
3. **BLI ↔ body** (**D1**). Every Basic Lease Information line has a body counterpart with the
   identical value (watch scope drift: "water" vs. "water and sewer"). Body controls;
   conform the BLI anyway.
4. **Exhibit completeness** (**T4**). Every exhibit the body references exists; any "TO BE
   ATTACHED", "TO BE ATTACHED PRIOR TO EXECUTION", schedule stub, or exhibit consisting
   of placeholder text is an execution blocker. Where an exhibit needs a drawing, confirm
   an image is embedded (`word/media/`) — "outlined in red below" with nothing below is a
   stub.
5. **Blank-field scan** (**T3**). Underscore runs (`_____`), "day of ______, 20__", ATTN / e-mail
   lines, signature-block names and titles. T1 sees `[TOKENS]` only; underscores are
   invisible to it.
6. **Parties.** Entity name and state of organization vs. the LOI — and vs. any LOI
   request that the tenant supply its entity → Secretary of State verification item.
   Landlord signatory vs. the manager of record for the property LLC; notice block
   complete.
7. **Commencement chain.** Each LOI delivery condition maps to a lease Delivery
   Condition; each LOI "no later than" maps to a hard date; each LOI outside date to a
   remedy. A softened condition (CO "or equivalent" widened to "existing certificate or
   final inspection approval") is reported as a NARROWING, not silently accepted.

### Step E — Report

Memo, ORA style guide, named `YYYY-MM-DD_[Tenant]-[Property]_LOI-Lease-Conformance_Memo_v##`,
saved to the Leases project and mirrored to SharePoint when the destination is known:

1. **Bottom line** — one paragraph: economics conform / N deviations / N defects / N blockers.
2. **Conforming terms** — table: LOI § · term · lease clause · ✓ (with any benign
   variance noted inline, e.g. the USD 0.03 rounding case).
3. **Deviations** — numbered, each with LOI § · lease clause · class from Step C ·
   action. Conformance defects (MISSING-GRANT, CONFLICT, unanswered open item) first;
   NARROWING positions second; STANDARD-FORM last.
4. **Execution blockers** — exhibits, blanks, entity/signatory verification,
   countersignature status.
5. **Recommended sequence** — defects fixed before release; positions decided; what to
   concede to hold what.

Reference run: a lease at 9620 E. State Rte 350 Raytown
(2026-09-24) — 17 conforming, 9 deviations (2 conformance defects: water
metering contradicted an open tenant question; early access absent), 6 execution
blockers. Memo: the 2026-09-24 9620 Raytown LOI-Lease Conformance memo, v01
(Leases project).

### Shipped in v2.8

T3, T4, D1, D2, the `open_items` matrix row and `--loi-audit` implement Step D's mechanics and Step B's single entry point.
The reverse pass (Step C) remains a judgment step — no scanner reads a lease for terms the LOI never contemplated.
