# lease-form-qc — Changelog (moved VERBATIM from SKILL.md, v2.12.3)
Moved VERBATIM from SKILL.md in the v2.12.3 core-first split; the governing core and the REFERENCE INDEX stay in SKILL.md. Paths such as references/x.md are relative to the skill folder.

## Changelog

**Retention rule:** keep the 6 most recent versions as full inline entries, each capped at ~2,000 characters. Adding a 7th compresses the oldest to a one-line pointer here and moves its full text, newest first, into a `versions/CHANGELOG-vA-vB.md` file named for the range it holds (open a new range file once the latest is closed out; repo-only, excluded from packaging), in the same edit that adds the new entry.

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
seen); it still fails a wrong premises ZIP (2802 Banwick 43213 vs 43232). Excluded from the
frozen-oracle parity test by design (`_INTENDED_V212`), asserted by `TestV212Rescopes`.
**F21** accepts "the later of [date] and full execution"; a bare fixed Commencement Date still
fails, because that is the defect F21 exists for. **F25** accepts the Rules under any exhibit
letter and fails when the text cites a different letter. New on v3.x only (v3.0 67, v3.1 75):
**L1** HIGH — Rent collected more than one month in advance (lender prepaid-rent covenant); **R1** LOW — over 9,000 words, average sentence over 32 words,
or more than 10 sentences over 80 words. Ratified position 3 re-ratified as 1×–3× deposit by
credit. Mutation entries added for L1 and R1; all three lease-form-qc suites pass.

### v2.11.2 (2026-11-14) — wording only (v2.11.1 is the 2026-10-17 FP8 resolution recorded in the body)

Wording only: dollar figures in the body now read "USD n" with no dollar sign before a digit, because a skill invoked with arguments has every dollar-digit sequence in its body replaced by an argument token (`tools/lint_skill_dollar_args.py`). No value, rule, threshold or constant changed.

### v2.11 (2026-10-15) — mutation suite; FP7 single-tenant branch

New `tests/test_lease_qc_mutations.py` (see "Mutation suite"): 290 mutation cases over the
v2.7 / v2.8 / v3.0 / v3.1 masters, every active check covered (60 / 68 / 65 / 73), F16 N/A on
v3.x declared, coverage and harness self-tests. `plan_scan()` split so `plan_from_text()` plans
an in-memory document exactly as the CLI does. FP7: single-tenant branch (exclusive parking and
no allocation → the designation right replaces the allocation element; reasonable access still
required), for the OH-SingleTenant-NNN v2.8 template, whose rebase drops the P7 allocation
fragment by Gabriel's decision; 4 new tests in `test_lease_qc_v30.py`. Performance only:
`_sentences`, `_paras` and `_linewise` memoised (pure functions of the text). No other check
changed; `tests/test_lease_qc.py` 145 and `test_lease_qc_v30.py` 27 pass.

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
