---
name: "lease-form-qc"
description: "Pre-execution QC gate (PASS/FAIL) for leases on ORA's own landlord form, NNN or MG, before any lease goes to a tenant or broker. Also the sole path for grading an existing lease against its LOI (LOI-Lease Audit). Triggers: QC this lease, check before signing, does the lease match the LOI."
---

# Lease Form QC — Oxford Realty Advisors own paper (v2.12.13; v2.12.1: A1/F21/F25 hardened, fixed Commencement Date passes F21; v2.12: A1/F21/F25 rescoped, L1 prepaid-rent and R1 readability on v3.x; v2.11: mutation suite — every check must be able to fail; v2.10: v3.0 short-form mode + `--form` + power-rights standard FP1–FP8; v2.9 F19–F21; v2.8 LOI-Lease Audit + --loi-audit)

## BODY TRIGGERS

Full trigger and routing text moved from the frontmatter description to keep the skill listing within its size budget:

Pre-execution QC gate for leases on Oxford Realty Advisors' own landlord form. Use when the user says: QC this lease, check this lease before signing, lease form check, run the lease QC, review our lease draft, or uploads an ORA-form lease DOCX. Run before ANY outbound lease goes to a tenant or broker: 60-75 checks by form line (v2.x NNN long form or v3.x MG short form, auto-detected; --form to force), incl. cross-refs, undefined terms, OpEx, statutory cites, rent arithmetic and the roof/energy/EV power-rights checks, PASS/FAIL. ALSO the sole path for grading an existing lease against its LOI: does the lease match the LOI, LOI vs lease, LOI conformance (LOI-Lease Audit mode; no lease yet = lease-generation). Not legal-intelligence (counterparty paper) or deal-execution 2A (PSA vs LOI).

Pre-execution gate for leases drafted on the ORA landlord form. Run BEFORE a draft
goes to a tenant, broker, or counsel. This is a defect scan of **our** paper — for
counterparty leases and PSAs use `legal-intelligence`.

Two questions, two modes. **"Is this lease clean?"** → the scan below (60 checks on the
v2.7 long-form NNN line, 67 on the v3.0 short-form MG line — form auto-detected, see Step 1).
**"Does this lease match the LOI?"** → the LOI ↔ Lease Audit (standalone mode,
v2.7; scripted v2.8) further down — `--loi-audit` runs the scan and the matrix in one call;
the intake and reverse pass are the work the scanner cannot do. If there is no drafted lease yet, the request is
`lease-generation`, not this skill.

## REFERENCE INDEX (v2.12.3 — the governing core is this file; the sections below moved VERBATIM to references/; "Preventing recurrence" rewritten in v2.12.4)

| Read | When |
|---|---|
| `references/short-form-power-rights-and-mutation-suite.md` — Class 5f (v3.0 short-form mode), Class 5g (power-rights standard FP1-FP8), Mutation suite | Any run with `--form v3.0` or a v3.x short form, any lease with a power-rights rider, any lease whose footer version is v2.8 or later (v2.x line) or v3.1 or later, whether NNN or modified gross, any report that says power-rights ENFORCED, any `--power-rights` run, and before adding or changing any check |
| `references/loi-conformance-and-audit.md` — `--loi-conformance` mode, LOI-Lease Audit standalone mode (Steps A-E), Shipped in v2.8 | Any lease-generation handoff with an LOI, and any request to grade an existing lease against its LOI |
| `references/external-review-and-rationale.md` — External AI review intake, Adjudicating external AI reviews of ORA paper, Why this exists, Preventing recurrence | Whenever an outside AI or reviewer critique of ORA paper is in scope, and before proposing a new check |
| `references/changelog.md` — full changelog | Before any change to this skill or its scanner |

## Ratified standing positions (Gabriel Goldberg, 2026-08-03)

These six were open decision gates. They are now **settled ORA policy** and are baked
into `ORA_MasterLease_ShallowBayIndustrial_v2.3_TEMPLATE.docx`. Apply them by default;
do not re-ask unless the deal presents a specific reason to depart.

| # | Position | Drafting consequence |
|---|---|---|
| 1 | **Modified gross**, tenant pays its proportionate share of increases over a base year. Base year = **the calendar year in which the Commencement Date occurs.** | Never label rent "net base rent" — that label is the A7 defect. Keep calendar-year accounting (matches Franklin County tax billing and ORA's books). No annualization of the base is needed: the Building incurs a full calendar year of cost regardless of when the tenant takes possession. |
| 2 | **Co-tenancy, not a guaranty.** Individuals are joined as joint-and-several co-tenants. | No guaranty exhibit. Conform insolvency language to "**if Tenant, any person or entity comprising Tenant, or any guarantor of this Lease**…" so it reaches co-tenants. Accept that co-tenants hold full tenant rights (notice, cure, possession). External AI reviewers will recommend a separate personal guaranty — that recommendation is **rejected as settled policy**, not an open question. |
| 3 | **Security deposit = 1.0× monthly rent by default, up to 3.0× by credit** (re-ratified 2026-12-10). | 1× for adequate credit; up to 3× for thin or weak credit, a startup, or where an individual co-tenant is released. Record the reason in the deal log when above 1×. |
| 4 | **Late fee 10% + 18% default interest**, retained. | Known penalty-characterization risk, consciously accepted. Do not silently reduce to 5%. The 18% now carries a lesser-of-maximum-lawful-rate savings clause (added 2026-08-03) — that clause preserves the rate, it does not soften it. |
| 5 | **Flat Hazardous Materials ban — no retail-product carve-out.** | Keep the environmental section absolute. Maximum landlord leverage is the deliberate choice. When the tenant's use plausibly involves packaged chemicals, note the day-one-breach/waiver risk in the report, but do not insert a carve-out. |
| 6 | **No extension option** by default. | Preserves mark-to-market flexibility. If an option is ever added, total possible term may exceed three years, triggering the R.C. 5301.01 acknowledgment (notarization) requirement. |

## How to run

### Step 1 — Automated scan

```bash
python3 -I scripts/lease_qc.py <lease.docx|pdf|txt> [more ...] [--allow-tokens]
                               [--no-ocr] [--json] [--form v2.7|v3.0] [--power-rights]
```

**Run it on the Word file.** The scan that counts before a lease is signed is the `.docx`
(Gabriel, 2026-12-19). A PDF scan is a useful extra and prints a NOTE saying so: a PDF
cannot carry the Word fields F18 and T2 read, and its page layout can fail FP1 or FP4 on a
sound lease. If only a PDF exists, scan it, say so, and ask for the Word file.

**Form mode (v2.10).** Every file is resolved to a form line before it is scanned:
the footer tag (`ORA Master Lease vX.Y`) first, then the section structure (v3.0:
ENTRY AND LANDLORD'S RIGHTS / SUBORDINATION, ATTORNMENT AND ESTOPPEL / embedded
EXHIBIT B / "Definitions. In this Lease:"; v2.7: RIGHTS RESERVED BY LANDLORD /
FINANCIAL STATEMENTS / ESTOPPEL CERTIFICATES / ENTRY FOR INSPECTIONS), then the
legacy v2.7 default. A v2.x document with no conflict is scanned with exactly the
v2.9 registry (60 checks, unchanged). A v3.x document gets the **v3.0 registry**
(65 checks — Class 5f). `--form v2.7|v3.0` forces a line; if the footer tag or the
structure contradicts it, or neither confirms it, **F0 BLOCK fails the scan** (exit 1)
with a `FORM MISMATCH` banner — a wrong-mode scan never silently passes. In auto mode
F0 also fires when footer and structure disagree (a footer carried onto another form).
Each report ends with a `FORM` line, `[N/A]` lines for checks deliberately not run on
that form, and the `PENDING` power-rights block (Class 5g); the same keys (`form`,
`na`, `pending`) are in `--json`. Run with `python3 -I` (isolated mode); the script
puts its own directory on `sys.path` so the co-located `ora_doc_qc.py` imports.

Extraction, the OCR fallback, the UNREADABLE gate, and the report/CLI harness come
from the shared `ora_doc_qc.py` (also used by `pma-qc` and `listing-agreement-qc`). The
module is not vendored inside this skill's `scripts/` directory — `tools/package_skills.py`'s
`SHARED_ROOT_DEPS` injects a copy from the repo root at packaging time, landing at
`scripts/ora_doc_qc.py` inside the packaged `.skill` so lease-form-qc installs and runs
standalone. In a raw repo/worktree checkout, `lease_qc.py`'s sys.path fallback resolves
the repo-root `tools/` copy instead. DOCX is read from `word/document.xml`, PDF via
`pdftotext` with an OCR fallback, and plain text directly — useful for bulk-scanning
historical leases pulled from SharePoint. The report opens with a FILE / EXTRACTION /
ENC / RESULT block, then one line per FAIL with severity (BLOCK / HIGH / MED / LOW).

**Exit codes: 0 = clean, 1 = one or more failures, 2 = usage / extraction /
UNREADABLE.** Exit 2 is the important one: a document that will not yield enough text
to scan (a scanned PDF with no text layer, OCR unavailable) now gets **no QC verdict
at all** rather than a fabricated one. Before v2.5 a PDF was read as if it were UTF-8
prose and reported ~16 mojibake "failures" including BLOCKs. Never report a QC result
for a file that exited 2 — supply a text-layer copy, or install poppler-utils +
tesseract.

Benchmarks (scanner v2.9, 60 checks = 54 defect checks + T1–T4 + D1 + D2): untouched ORA-form lease
fails the v2.8 count **+3** (F19–F21; measured 2026-10-06: 2016 Zettler 4.6.2026 lease 50→**53**, 2824 Banwick
12-25 lease 52→**55** — the older ≈39–48 range predates T3/T4/D1/D2 and is no longer a benchmark); a v2.4.1-derived lease fails exactly F10–F13 (+F14–F21); a
v2.5-derived lease fails exactly **F14–F21**; a v2.6-derived lease fails exactly **F19–F21**;
a v2.7-derived lease = **0 of 60** (v2.9, 2026-10-06: the v2.7 master and all six rebased
property templates — MD-Columbia, MD-Easton, MD-Salisbury, MO-Raytown, OH-Columbus Morrison,
OH-SingleTenant-NNN — re-run directly, all 0 of 60). v2.8 note on the v2.6 master (the OH
master fixture in this repo re-verified directly at v2.8: T2–T4, D1 and D2 do not fire; T2 does not fire — its footer complex
fields are PAGE/NUMPAGES page numbering, not FILENAME/DOCPROPERTY. The five rebased
state-conformed property templates this repo does not carry a local copy of were not
independently re-run for this change; confirm the same 0-of-57 on them before relying
on this benchmark for those files).

Benchmarks (scanner v2.10, measured 2026-10-15, `python3 -I`): auto mode — v2.7 master,
MD-Columbia v2.7, OH-SingleTenant-NNN v2.7 = **0 of 60** (identical to the unmodified v2.9
run); v3.0 master + OH-Columbus Morrison, MD-Easton, MD-Salisbury, MO-Raytown v3.0 =
**0 of 65** (F16 N/A). `--form v2.7` on v2.7 files = 0 of 61 (F0 registered, passes);
`--form v3.0` on the v3.0 files = 0 of 65. Cross-mode: every v3.0 file with `--form v2.7`
= F0 only (1 of 61); every v2.7 file with `--form v3.0` = F0 + 8–9 v3.0 re-anchors/standards
(9–10 of 65). Exhibit B v1.3 (not a lease) = 19 of 60, unchanged. **Why the old "0/60" on
v3.0 was not a benchmark:** the 2026-10-08 v3.0 run memo's "lease_qc 0/60" is the
unmodified v2.7 scanner run on v3.0 paper (reproduced 2026-10-15) — eleven of those
passes were vacuous (A7, B2, B3, B8, F6, F13, F14, F15, F16, F17, F20: the v2.7 trigger
phrase never occurs in v3.0 wording, so the check never looked). v3.0 mode re-anchors them.
The scanner also enforces a **T1 token gate**: any
unfilled `[TOKEN]` or module `{PARAM}` **in the body or the footer** of a file whose name lacks
`_TEMPLATE` is a BLOCK failure (drafted leases must be fully filled; pass
`--allow-tokens` to scan a working draft). The footer half matters — the master's
footer carries `[PREMISES ADDRESS]` and `[TENANT ENTITY]`, and a token fill that
edits only the body leaves them printing on every page. Anything
above 0 on a template-derived lease means a token fill introduced a defect. **Scan clean or accepted documents only** — a tracked-change
redline contains both old and new text and will spuriously fail (~15 checks); run
`accept_changes.py` first.

### Step 2 — Check revision encoding before reporting "no changes"

A Litera / Workshare / Word-compare output carries **zero** `<w:ins>`/`<w:del>`
elements and encodes revisions as strikethrough plus coloured underline. Counsel
comments live in `word/comments.xml` and are invisible to a tracked-change parse.
State the detected encoding at the top of every report.

The scanner does this for you. The ENC line distinguishes all three states:
`tracked changes: <n>` (real OOXML `w:ins`/`w:del`), `compare-tool formatting
(strikethrough), no tracked changes` (Litera/Workshare/Word-compare output — run
`accept_changes.py` before believing the ~15 spurious failures), and `no tracked
changes (clean)`. It also reports `comments.xml: yes|no`.

### Step 3 — Report

Table: Class · Section · Status · Severity · Recommended fix. Then any item where the
deal departs from a ratified standing position above.

---

## Defect classes

### Class 1 — DEAL-BLOCKING

| ID | Defect |
|---|---|
| A1 | **ZIP / address conflict.** The premises address carries more than one ZIP: the BLI premises and building/project lines, the Section 1 premises section, and any body sentence that locates the Building/Project/Premises ("situated at", "with addresses of", "premises at" ...), e.g. the Section 4 building block. Notice, signature, broker and other-party addresses are not read (v2.12.1). Morrison Road = 43213 (county-verified); Zettler Road = 43232. Verify against the Franklin County Auditor parcel record, never against another lease. |
| A6 | **Operating-cost pass-through has no billing machinery** — no estimates, no annual reconciliation, no payment window, no survival. Unenforceable in practice. |
| A7 | **"Net base rent" label on a base-year structure.** Contradicts ratified position 1. Delete "net." |
| A11 | **Audited financial statements** demanded of small tenants who will never produce them — perpetual technical default, worthless covenant. |
| B7 | **Notices fail where they matter.** Tenant's only notice address is the Demised Premises; individual co-tenants get no separate address. Under ratified position 2 co-tenants must be independently noticed. |

### Class 2 — DEAD & FRAGILE CROSS-REFERENCES

- **A2** — "RIGHTS RESERVED BY LANDLORD" cited but the section does not exist in the
  legacy form. Fix by *adding* the section (landlord-protective), not striking the reference.
- **A2b** — "INSPECTIONS, REPAIRS AND INSTALLATIONS" cited; actual heading is "ENTRY
  FOR INSPECTIONS, REPAIRS AND INSTALLATIONS." A second occurrence drops the plural.
- **A3** — "ALL RISK PROPERTY INSURANCE" cited; actual heading is "INSURANCE."
- **A9** — Prevailing-party carve-out cites DEFAULT OF TENANT; the landlord-only fee
  rule lives in REMEDIES.
- **F7 (new)** — **Fragile numeric self-references** ("this Section 24 shall be
  self-operative"): any inserted section shifts auto-numbering and silently breaks
  them. Confirmed live: adding Rights Reserved moved Subordination 24→25. Use "this
  Section" for self-references; verify all remaining numeric refs (2(a), 11) against
  live numbering after ANY section insertion or reorder.

### Class 3 — UNDEFINED OPERATIVE TERMS

`Project`, `Building`, `Premises` (vs. `Demised Premises`), `Business Day`,
`Governmental Agency`, `Lease Term`. Standard definitions block goes under DEMISED
PREMISES (Building = county parcel-cited address + RSF; Project = Building + land +
common areas; Business Day = weekdays excl. Ohio bank holidays; Lease Term = term +
extensions + holdover). Match **any quote style** when testing for a definition —
the form mixes straight and curly quotes.

### Class 4 — OBSOLETE / WRONG STATUTORY CITATIONS

CERCLA: 42 U.S.C. § 9061 → **§ 9601**. HMTA: 49 U.S.C. § 1802 → **§ 5101** (recodified 1994).

### Class 5 — OHIO LAW EXPOSURE

- **B2** — Unqualified no-mitigation disclaimer vs. *Frenchtown Square Partnership v.
  Lemstone, Inc.*, 99 Ohio St.3d 254, 2003-Ohio-3648. Add "except to the extent
  required by applicable law."
- **B3** — Acceleration without reletting-proceeds credit invites a penalty attack.
- **F8 (new)** — 18% default interest should carry a **usury savings clause** (lesser
  of 18% or maximum lawful rate). Preserves the rate under ratified position 4.
- **R.C. 5301.01** — total possible term (including options) over three years requires
  acknowledgment. Position 6 keeps terms short; still check every option.
- Jury waiver and subrogation waiver enforceable; no Ohio commercial deposit statute.

### Class 5a — v2.5 STANDARD PROVISIONS (added v2.2)

- **F10** — venue clause (courts of the county where the Project is located; tokenless, rebase-safe).
- **F11** — indemnity carve-out for losses waived under the INSURANCE waiver of subrogation.
- **F12** — "Governmental Agency" and "Building Standard" defined.
- **F13** — Operating Costs exclude amounts separately billed to / paid directly by tenants.

### Class 5b — v2.6 STANDARD PROVISIONS (added v2.4)

- **F14** — "All Risk (Special Form) Property insurance" — modernized policy-form terminology.
- **F15** — Landlord exculpation enumerates managers, members, officers, employees, agents.
- **F16** — assignment/sublease excess-rent (profit) capture, net of documented brokerage.
- **F17** — continuous prepaid annual HVAC preventative-maintenance contract, copy delivered annually.
- **F18** — footer carries the ORA Master Lease form-version tag (vintage forensics).
- **T1** — unfilled-token gate on non-template files: `[TOKEN]`, long blanks and drafting notes (`[OPTIONAL MODULE …]`), and `{PARAM}` or `{a|b}` from lease-generation modules (BLOCK; `--allow-tokens` to override).

### Class 5c — CROSS-DOCUMENT PROVENANCE (added for the lease-generation handoff)

- **T2** — footer FILENAME/DOCPROPERTY field resolves to a tenant name other than this
  lease's own defined Tenant (BLOCK). Catches a lease cloned from a **different**
  tenant's executed lease as a drafting shortcut (instead of the property template),
  where a stale Word field in the footer still displays the old tenant's name even
  after every `[TOKEN]` has been filled — T1 cannot see this, because a field's cached
  result is not a token, it is ordinary-looking text that happens to be wrong. Handles
  a co-tenant list (ratified position 2) by checking a footer field against every
  listed name, not just the first. No FILENAME/DOCPROPERTY field in the footer at all —
  lease-generation's own output, which replaces the field with static text — passes
  cleanly by design. Can only see a Word **complex** field (`<w:fldChar>` +
  `<w:instrText>`); a **simple** field (`<w:fldSimple w:instr="...">`) stores its
  instruction in a tag attribute the shared extraction module discards along with every
  other tag, and is invisible to this check — a documented limit, not a gap to route
  around inside this file (see `_footer_field_candidates()`'s comment).

### Class 5d — INTERNAL CONSISTENCY / EXECUTION READINESS (added v2.8)

Four checks that read only what the shared extractor already provides (body, footer,
file name); `ora_doc_qc.py` is unchanged. IDs **D1/D2** (the v2.8 brief called them
C1/C2) avoid the existing Class 6 `C1`/`C2`.

- **T3** — unfilled underscore blanks (`_____`, five or more) in body or footer of a
  non-`_TEMPLATE` file (**HIGH**, not BLOCK: a blank tenant `ATTN:` line is a notice
  defect a party can cure by hand, not a fabricated-verdict risk like T1's unfilled
  `[TOKEN]`). Honors `--allow-tokens`. Execution copies legitimately carry blank
  signing lines, so each blank is judged by the label nearest it (the 40 characters
  before it; for a bare rule line the line above, the caption after, and the line
  below): `Signature`, `Signed`, `By:`, `Date:`, `Print Name`, `Name:`, `Title:`,
  `Its:`, `day of`, `, 20__`, `(SEAL)`, Initials, Witness, Notary. `Date:`/`Name:`
  preceded by another word (`Commencement Date:`) is not a signing label. `ATTN:`,
  `Email:`, notice-address lines and blanks inside a rent, deposit, SF, parcel or
  commencement sentence fire. Detail = count + first six matches with leading context.
- **T4** — exhibit / schedule stubs (**BLOCK**, non-template): `TO BE ATTACHED`
  (`… PRIOR TO EXECUTION`), `TO BE INSERTED`, `TO BE PROVIDED`, `[ATTACH`,
  `PLACEHOLDER`, and an `EXHIBIT X` / `SCHEDULE X[-n]` heading with under 40 words of
  content and no embedded drawing. Limits: the drawing test is document-level
  (any `word/media/` part, a letterhead logo included, disables the heading test —
  the phrase test still runs) and needs the file path, which the CLI registers;
  a bare exhibit *list* (consecutive headings, no text) is treated as a list, not stubs.
- **D1** — Basic Lease Information ↔ body drift (**MED**, only when a BLI block
  exists): Security Deposit, Monthly Rent, Annual Base Rent, Proportionate Share,
  Parking, Late Fee, Default Interest (annualized figures only), Escalation, and the
  Utilities scope set vs the SERVICES AND UTILITIES section. Fires once per label that
  the body states differently; an absent body statement or token-valued BLI line is
  silent. Dollars compare to the cent.
- **D2** — rent-schedule arithmetic (**HIGH**, silent when no schedule table): Year 1
  = PSF × RSF (within 2-dp PSF rounding) and annual/12 = monthly; later rows must
  reproduce under ONE method — annual-compounded or monthly-rounded — to the cent.
  A row matching neither, or rows split across the two methods, fail unless the lease
  says the schedule controls. Tables with a PSF column or monthly-before-annual parse
  correctly. From the first multi-year row (`Years 3-5`) on, and where no escalation is stated,
  each row is checked only against itself (monthly x 12 = annual).

### Class 5e — v2.7 STANDARD PROVISIONS (added v2.9)

Lessons from a 2026 negotiation at 9620 State 350, applied to the master on 2026-10-06.

- **F19** (HIGH) — NOTICES (B) still reads "if to Tenant, at the Demised Premises." **B7 cannot see
  this**: B7 passes as soon as any Tenant notice-address paragraph exists, while clause (B) keeps
  routing every Tenant notice to the premises only — useless before occupancy and after abandonment.
  v2.7 wording: notice address set forth below and, from the Commencement Date, also the premises.
- **F20** (MED) — escalating rent ("second Lease Year") with no controlling rent schedule, or the
  v2.6 `[OPTIONAL: ATTACH RENT SCHEDULE …]` bracket left in. The schedule is mandatory from v2.7
  and controls over the escalation sentence; D2 then verifies its arithmetic.
- **F21** (MED) — Commencement Date blank or a placeholder in an execution copy, or no sound
  commencement mechanism. Passes on any of: the v2.7 late-signing clause, a fixed calendar date,
  "the later of [date] and the Effective Date / full execution", or "the Effective Date" itself
  (v2.12.1; v2.12 and earlier failed a bare fixed date). v2.7 shifts the Commencement Date to the
  first full month after full execution when the lease is not signed by the 15th of the preceding
  month (expiration, Lease Years, schedule and base year shift with it). In the standing counsel
  scope. Expected to fire on vintage-form deal leases (e.g. that deal's v5 draft) — informational there.

**Class 5f (v3.0 short-form mode), Class 5g (power-rights standard FP1-FP8) and the Mutation suite:** moved VERBATIM (v2.12.3) to `references/short-form-power-rights-and-mutation-suite.md`; read it per the REFERENCE INDEX.

### Class 6 — MISSING PROVISIONS

No-recording · Landlord default standard · Force majeure · OFAC · Counterparts/
e-signature · Time of the essence · Personal property taxes · Exhibit A premises
depiction with stipulated non-remeasurable SF · Rent schedule table · County parcel
number in the building description.

### Class 7 — OTHER SUBSTANTIVE GAPS

A8 corporation-only authority clause · A10 circular Delay-in-Commencement · B4
ambiguous holdover formula (keep the 200% rate, fix the arithmetic) · B5 unallocated
HVAC replacement (Landlord replaces at end of useful life, amortized into Operating
Costs, unless Tenant's maintenance default) · B6 insurance gaps (CGL aggregate,
Employer's Liability, contractor minimums, annual COI delivery) · B8 water billing
mechanism · B11 guarantor/co-tenant conform per position 2 · Rent proration by actual
days in month, not 1/30th.

### Class 8 — TYPOGRAPHY AND MECHANICS

"his agents" → "its" · "succeeding Lease or succeeding tenant" · "a comparable
publications" · "Interior lighting" stray capital · "tenant shall provide" lowercase ·
"under seal" · missing comma in building address · empty Heading-1 spacer paragraphs
before the signature block · **F9 (new)** non-breaking-space artifacts in operative
text (legacy Word residue; also masks regex-based QC checks) · F6 Business-Day late
fee vs calendar-day cure (passes once Business Day is defined) · blank execution date.

### Class 9 — CLAUSE ORDER

Sequencing defects in the legacy form (Security Deposit after Assignment; Landlord
Cure stranded; Financial Statements after Miscellaneous). Reordering is optional —
if done, re-verify every numeric cross-reference (see F7).

---

## Decision gates — never fix unilaterally

Only genuine departures from the six ratified positions get comments now. Gate rulings
2026-08-04 (Gabriel): ADOPTED into master v2.5 — Basic Lease Information page (body
controls on conflict), relocation right (Rights Reserved clause (h)), assignment
recapture, CC&R compliance. REJECTED as defaults (deal-by-deal concessions only) —
SNDA/non-disturbance (pure subordination remains the landlord default),
affiliate-assignment carve-out. Remaining counsel-pass items: attorney-in-fact
estoppel, R.C. Ch. 1923 self-help/notice-to-quit waiver, acceleration formula,
gross-up methodology.

## Output

- Redline deterministic fixes as **real tracked changes** (`<w:ins>`/`<w:del>` with
  author and date), never clean overwrites.
- **Normalize runs before editing** — split multi-`<w:t>` runs into one-`<w:t>` runs
  first; a splitter that keeps only the first `<w:t>` silently truncates paragraphs.
- Validate with the `docx` skill's `scripts/office/validate.py <out> --original <in>
  --author "<author>"`; must report **All validations PASSED**.
- Deliver the QC report as a DOCX per the ORA Institutional Style Guide (EB Garamond /
  DM Sans / IBM Plex Mono; Navy #1B2A4A, Gold #C9A96E, Parchment #F5F3EF), named
  `YYYY-MM-DD_[Property]_Lease-QC_v##.docx`.
