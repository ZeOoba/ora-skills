# lease-form-qc changelog — v2.12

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
