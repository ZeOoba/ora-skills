# lease-form-qc — Changelog (moved VERBATIM from SKILL.md, v2.12.3)
Moved VERBATIM from SKILL.md in the v2.12.3 core-first split; the governing core and the REFERENCE INDEX stay in SKILL.md. Paths such as references/x.md are relative to the skill folder.

## Changelog

**Retention rule:** keep the 6 most recent versions as full inline entries, each capped at ~2,000 characters. Adding a 7th compresses the oldest to a one-line pointer here and moves its full text, newest first, into a `versions/CHANGELOG-vA-vB.md` file named for the range it holds (open a new range file once the latest is closed out; repo-only, excluded from packaging), in the same edit that adds the new entry.

### v2.12.12 (2026-12-21) — formal definition wordings; one test reaches its target
- F26 also accepts (hereinafter the "Term"), (hereinafter referred to as the "Term"), (hereinafter called "Term") and (collectively the "Term") as definitions; before, a renamed module worded that way failed F26 wrongly (review of v2.12.11, Y-1). None occurs in the real lease folder today.
- The missing-closing-parenthesis test now uses (the "Term" ... with no closing parenthesis, so it reaches the requirement it guards (Y-2).

### v2.12.11 (2026-12-21) — F26 parentheticals must define, not mention
- A parenthetical counts as a definition only as ("Term"), (the "Term") or a short clause and a comma before it, such as (together, the "Term"). With the module deleted, (see the section entitled "Term") or (as to any "Term") no longer keeps it alive (review of v2.12.10, X-1). The pattern matches every definition of these terms in the real lease folder.
- Tests close the review's three gaps (X-3): a long lead-in and a missing closing parenthesis fail after a deletion, and a module defined only by "Term" means passes.

### v2.12.10 (2026-12-21) — F26 counts only real definitions
- A term counts as defined only where it is defined: a parenthetical that ends with it, such as (the "Term") or (together, the "Term"), or "Term" means. With the module deleted, a sentence that merely quotes its terms no longer stands in for it (review of v2.12.9, W-1). When the module is present but a reference names a term it no longer defines, F26 now says that, instead of "module deleted".
- The drafting-note branch now looks for this module's own note. On v3.1 a kept SPECIALIZED EQUIPMENT section failed F26 when the separate backup-power module still had its note (older than v2.12.9; FP checks own that note).
- Two tests close the review's gaps (W-2): a kept SPECIALIZED EQUIPMENT heading with a renamed defined term passes, and a _TEMPLATE file keeps a renamed module's drafting note.

### v2.12.9 (2026-12-21) — F26 accepts a renamed Specialized Equipment module
- A drafter can tailor the module to one machine ("CNC MACHINE." defining "CNC Machine"). F26 looked only for the SPECIALIZED EQUIPMENT heading, so it reported the module deleted and its own terms as seven leftover references. The module now counts as present while its terms (Dedicated Circuit, Approved Consumables) are defined; a reference to a term that is no longer defined, or to "Specialized Equipment" when nothing defines it, still fails, as does a module drafting note left in a finished lease.
- Found on a signed lease that was correct. No other check changed.

### v2.12.8 (2026-12-21) — the Word file is the gate; two PDF follow-ups
- SKILL.md says the scan that counts before signing is the `.docx`, and a PDF report prints a NOTE (and a `note` key in `--json`) saying so. No check changed.
- On a PDF, lines lifted as a page footer stay in the text most checks read, so a clause that repeats like a footer below a page number is still checked.
- Tests: a page that ends a sentence keeps its paragraph break before the next page; on a narrow page FP4 passes a sound lease.

### v2.12.7 (2026-12-19) — footer form version and wrapped premises ZIP read on a PDF
- The shared extractor gives no footer for a PDF, so the form version was unknown there: an old footer on a new form (F0, BLOCK) passed, and on v2.8 / v3.1 the power-rights checks were only PENDING. The tag is now read from the last lines of the pages, and must be on at least two; two different tags also fail F0. The printed footers are lifted out of the text, where they cut sentences in half, and T1 still reads them. A footer is lifted only when every line of it repeats on another page.
- **A1** (BLOCK) read only to the end of the line, so a premises address that wraps lost its ZIP and a conflict passed. On a PDF, a full line is joined to the one it wraps onto; labels, notice and signature blocks are left alone. The power-rights checks, now enforced on a PDF, read joined paragraphs too. How a page breaks can still make FP1 or FP4 fail a lease that has the provision; check those two on the `.docx`.
- A2 no longer takes wrapped prose ("rights reserved / by Landlord.") for the section heading.
- Mutation suite: every mutation also runs laid out as a whole PDF (wrapped lines, pages, footers, numbers). None is missed.
- On real lease PDFs, A1 now agrees with the `.docx` copy on all 63 that have one: 13 newly fail, none wrongly. F0 newly fails 4. `.docx` scans are unchanged.

### v2.12.6 (2026-12-19) — section headings found on a PDF that prints their numbers
- A PDF prints the numbers Word generates ("35.   TENANT BACKUP POWER …", "(a) Definitions."), and every heading check anchors at the line start. On such a PDF the form line could not be read from the structure, FP8 skipped the backup-power clause, and F0, F22 and F26 misread which sections exist. The printed number is now dropped before a heading, in the one text all of these read. This includes a heading at the top of a page, where the PDF text has a form feed first. No `.docx` result changed on 255 real files.
- On a PDF, a phrase split at a line-end hyphen ("preventive-" / "maintenance") is joined again before the checks read it. F17, FP1, FP2, FP7 and FP8 could fail a lease that had the provision.
- A2 also sees the dead "RIGHTS RESERVED BY LANDLORD" reference when a PDF splits it over two lines. On real leases saved both ways, it had missed about 20 that the `.docx` copy fails; now 1.
- Mutation suite: every mutation also runs with printed numbers, and again with hyphen line breaks as a PDF, and must fail exactly the same checks. No check, severity or count changed.

### v2.12.5 (2026-12-19) — T1 sees every blank on the masters; rules-file folder corrected
- **T1** missed two kinds of blank. Long square ones (`[UNIT ADDRESS — 384 to 420]`, `[RENT SCHEDULE TABLE — …]`, the `[OPTIONAL MODULE …]` notes), because `TOKEN_RE` stops at a dash, middle dot, semicolon, underscore or lower-case letter; `LONG_TOKEN_RE` adds them. And `lease-generation` module blanks (`{TARGET_DATE}`, `{a|b}`); `PARAM_RE` adds those. On a PDF only a plain `{PARAMETER_NAME}` counts as a brace blank, because OCR reads "(x)" as "{x}". `TOKEN_RE`, both gates (`_TEMPLATE`, `--allow-tokens`), the counsel-note exemption and the check count are unchanged.
- **FP8** requires the backup-power clause's "include only if" note on a template or working draft only. A finished lease must not carry it: FP8 now fails one that still has the words, with or without the brackets, where requiring them would have made that clause impossible to pass alongside T1. The pending report says "present" when an older form carries a complete clause.
- Mutation suite: its finished copies now have the long blanks filled, and T1 is proven alone on each form for all three kinds of blank.
- LOI conformance matrix: the landlord-work row reads "LANDLORD WORK". It named Exhibit B, which is the Rules and Regulations on every ORA master. Label only; grading unchanged.
- "Preventing recurrence" sent the reader to `Claude Lease Project Outputs/` for the Exhibit B template. It is in the root of `Business/Leases All properties/`, next to the masters.

### v2.12.4 (2026-12-18) — stale template section refreshed
- "Preventing recurrence" (`references/external-review-and-rationale.md`) named a superseded master and Exhibit B by version. It now points to `lease-generation` (which template), `masterlease-jurisdiction-rebase` (which master is current, per form line), and says when a separate Exhibit B is attached and when the template already contains it. It names no current version. The rules stay: never copy the last executed lease, run this QC after filling tokens, re-verify numeric cross-references. No check, class, position or threshold changed. v2.11 moved to `versions/` under the retention rule.

### v2.12.3 (2026-12-18) — structure only: core-first split
- SKILL.md body split: Class 5f/5g and the mutation suite, the LOI conformance and LOI-Lease Audit modes, the external-review intake and rationale sections, and this changelog moved VERBATIM to four `references/` files behind a read-when REFERENCE INDEX, so the governing core (standing positions, how to run, Classes 1-5e and 6-9, decision gates, output) sits in the first ~3,500 words. No check, class, position or wording changed; BODY TRIGGERS stays the first section. Ratifier: Gabriel, by merging the PR (in-turn yes required).

### v2.12.2 (2026-12-13) — names and loan citations only

Tenant and landlord names removed from this file, code comments, tests, the Exhibit B fixture and the
`versions/` files (public repo). A lender name and two covenant citations were removed too, which shortens the
L1 finding text. No check, regex, severity or `checks_run` changed.

### v2.12.1 (2026-12-11) — A1, F21, F25 hardened on top of v2.12
Full text: `versions/CHANGELOG-v2.12.md`.

### v2.12 (2026-12-10) — A1/F21/F25 false positives fixed; L1 and R1 added (v3.x)
Full text: `versions/CHANGELOG-v2.12.md`.

### v2.11.2 (2026-11-14) — wording only (v2.11.1 is the 2026-10-17 FP8 resolution recorded in the body)
Full text: `versions/CHANGELOG-v2.11.md`.

### v2.11 (2026-10-15) — mutation suite; FP7 single-tenant branch
Full text: `versions/CHANGELOG-v2.11.md`.

### v2.10.1 (2026-10-15, Phase 1 build) — FP anchors widened on real v2.8/v3.1 wording
Full text: `versions/CHANGELOG-v2.10.1.md`.

### v2.10 (2026-10-15) — v3.0 short-form mode, `--form`, power-rights standard
Full text: `versions/CHANGELOG-v2.10.md`.

### v2.9 (2026-10-06) — v2.7-standard checks F19–F21
Full text: `versions/CHANGELOG-v2.9.md`.

### v2.8 (2026-09-24) — LOI ↔ Lease Audit mechanics scripted
Full text: `versions/CHANGELOG-v2.8.md`.

### v2.7 (2026-09-24) — LOI ↔ Lease Audit standalone mode
Full text: `versions/CHANGELOG-v2.7.md`.

### v2.6 — T2 + `--loi-conformance` mode (lease-generation handoff)
Full text: `versions/CHANGELOG-v2.5-v2.6.md`.

### v2.5.1 (2026-08-17) — review fixes, before v2.5 ever shipped
Full text: `versions/CHANGELOG-v2.5-v2.6.md`.

### v2.5 (2026-08-17) — retrofit onto the shared `ora_doc_qc.py`
Full text: `versions/CHANGELOG-v2.5-v2.6.md`.
