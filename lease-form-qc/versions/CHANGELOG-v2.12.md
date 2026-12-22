# lease-form-qc changelog — v2.12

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

v2.12 still flagged A1 on both executed-quality v3.0 leases and F21 on one (28 of the 63 new cases failed on v2.12). No other check changed; L1/R1 untouched.

| Check | Before | Now |
|---|---|---|
| **A1** | v2.12: line-based, ORA states only; inline notice/party ZIPs on a Premises line still tripped it | Premises address only: BLI premises/building/project/property lines, the Sec.1 premises ZIP, and the first ZIP after each body locator ("building situated at", "with addresses of", "premises at", "the Premises, 202 ..."), scanned overlapping. ZIP must follow a state name, USPS code or ", Oh." abbreviation; BLI lines also take a bare ZIP after the city, never a street number. Other parties' addresses ignored |
| **F21** | v2.12: a bare fixed date failed (reversed per Gabriel, Prompt 7) | Also passes when the value IS a fixed date, "the later of [date] and the Effective Date / full execution", or "the Effective Date". A date merely mentioned in the value, or one made conditional ("or such later date", "whichever is later", "unless"), does not count. Fails a blank or placeholder date. A BLI cross-reference ("see the Term section") reads the body |
| **F25** | v2.12: two citation patterns | Any letter; fails when a reference (any case, "&", "in/is/are Exhibit", BLI list line) names a different letter than the one attached; generic "laws, rules and regulations" is not a reference |

Tests: new `tests/test_lease_qc_fp_fixes.py` (66 cases; two sanitized v3.0 executed-lease fixtures; negatives per check). v2.12's suites still pass: TestV212Rescopes' bare-date assertion is reversed, the F25 relabel test also relabels the BLI exhibit line. Eight adversarial reviews; all blockers fixed.

Sweep, 290 real lease DOCX vs v2.12: no new flags; A1 cleared 4, still fails all 28 real premises conflicts; F21 cleared 131.

### v2.12 (2026-12-10) — A1/F21/F25 false positives fixed; L1 and R1 added (v3.x)

Requested by the Leases project review. No governor or scored constant changed.
**A1** now reads only premises/building/project address lines, ignores notice, signature and
broker lines, and recognizes ZIPs in every ORA state (it previously counted every Ohio-range
number in the document, so tenant home and broker ZIPs fired it, and MD/MO ZIPs were never
seen); it still fails a wrong premises ZIP (43213 vs 43232). Excluded from the
frozen-oracle parity test by design (`_INTENDED_V212`), asserted by `TestV212Rescopes`.
**F21** accepts "the later of [date] and full execution"; a bare fixed Commencement Date still
fails, because that is the defect F21 exists for. **F25** accepts the Rules under any exhibit
letter and fails when the text cites a different letter. New on v3.x only (v3.0 67, v3.1 75):
**L1** HIGH — Rent collected more than one month in advance (lender prepaid-rent covenant); **R1** LOW — over 9,000 words, average sentence over 32 words,
or more than 10 sentences over 80 words. Ratified position 3 re-ratified as 1×–3× deposit by
credit. Mutation entries added for L1 and R1; all three lease-form-qc suites pass.
