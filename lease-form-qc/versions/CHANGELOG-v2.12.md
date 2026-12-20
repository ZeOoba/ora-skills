# lease-form-qc changelog — v2.12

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
