# lease-form-qc — Changelog (moved VERBATIM from SKILL.md, v2.12.3)
Moved VERBATIM from SKILL.md in the v2.12.3 core-first split; the governing core and the REFERENCE INDEX stay in SKILL.md. Paths such as references/x.md are relative to the skill folder.

## Changelog

**Retention rule:** keep the 6 most recent versions as full inline entries, each capped at ~2,000 characters. Adding a 7th compresses the oldest to a one-line pointer here and moves its full text, newest first, into a `versions/CHANGELOG-vA-vB.md` file named for the range it holds (open a new range file once the latest is closed out; repo-only, excluded from packaging), in the same edit that adds the new entry.

### v2.12.13 (2026-12-21) — LOI conformance compares every rent year; deposit and aggregate read from their own clause
- **Rent row** compared only Year 1, so a lease with the right first year and wrong later years read CONFORMS. Every row of the register is now compared with the lease row for the same year, in tables and in the form's own M-04 wording. A different figure is a CONFLICT that names the year; two different figures, or a row not stated, is PARTIAL. Year 1 plus the escalation still conforms when the register's rows follow it to the cent and the lease prints no later rows. Option rows and tables of operating costs or termination fees are not read as the primary term. Any other figure stated as rent that the register does not have, a dollar step, or a year split into two rents is PARTIAL, so a layout the check cannot read never passes unseen.
- **Escalation percent** must be a yearly rent escalation: not "3%" inside "13%", a late charge, a cost cap, a negated, one-time, every-other-year or late-starting step. One the register does not have is PARTIAL, including when it says `none`.
- **Security deposit** and **general aggregate** matched the amount anywhere in the lease (one month's rent, an umbrella limit). The figure is now read from its own words: a different one is a CONFLICT; two different ones, or an equal amount found only elsewhere, is PARTIAL.
- **D2** skipped later rows when no escalation was stated and stopped at a multi-year row. Each such row is now checked against itself; period totals, extra columns, whole-dollar rounding and months abated beside the schedule pass. D2 still reads tables only, not M-04 paragraphs.
- Expect more PARTIAL rows on leases that were passed on Year 1 alone. No other check, severity or `checks_run` changed.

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
Full text: `versions/CHANGELOG-v2.12.md`.

### v2.12.6 (2026-12-19) — section headings found on a PDF that prints their numbers
Full text: `versions/CHANGELOG-v2.12.md`.

### v2.12.5 (2026-12-19) — T1 sees every blank on the masters; rules-file folder corrected
Full text: `versions/CHANGELOG-v2.12.md`.

### v2.12.4 (2026-12-18) — stale template section refreshed
Full text: `versions/CHANGELOG-v2.12.md`.

### v2.12.3 (2026-12-18) — structure only: core-first split
Full text: `versions/CHANGELOG-v2.12.md`.

### v2.12.2 (2026-12-13) — names and loan citations only
Full text: `versions/CHANGELOG-v2.12.md`.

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
