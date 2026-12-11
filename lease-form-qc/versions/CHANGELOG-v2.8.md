# lease-form-qc changelog archive, v2.8

Full-text entry rolled off the inline Changelog under the 6-entry retention rule (2026-12-10, at v2.11.3). Repo-only; excluded from packaging.

### v2.8 (2026-09-24) — LOI ↔ Lease Audit mechanics scripted

Code release completing v2.7 (`checks_run` 53 → **57**). Additive: no existing check ID, severity, regex or logic
changed; `tools/ora_doc_qc.py` untouched.

| Change | Why |
|---|---|
| **T3** underscore-blank gate (HIGH) with per-blank signing-label exemption | v2.7 handoff said BLOCK; amended to HIGH — a blank `ATTN:`/e-mail line is a curable notice defect, and a BLOCK would also risk false positives on execution copies' blank signature lines. |
| **T4** exhibit/schedule stub gate (BLOCK) | "TO BE ATTACHED" and bare exhibit headings shipped in the [figure: private] draft; T1 sees `[TOKENS]` only. |
| **D1** BLI ↔ body drift (MED) and **D2** rent-schedule arithmetic (HIGH) — named D, not C | The brief called them C1/C2, but `C1`/`C2` already exist (Class 6 no-recording, default-cure); renaming the new checks kept every existing ID intact. |
| `open_items` row in `--loi-conformance`; register schema `open_items` becomes `oneOf [string, {item, resolution, lease_clause, source}]` | Open items were previously never carried through; strings stay valid (unresolved). Example register updated; existing rows unchanged. |
| **`--loi-audit`** composed mode | One command runs Gate 3 + Gate 4 of lease-generation and the standalone audit; exit = max of components. |

Regression evidence: 141 tests (89 at v2.6), full suite green; OH master v2.6 fixture **0 of 57**, T3/T4/D1/D2 silent;
two independent code-review passes — pass 1: 2 Critical (D2 PSF-column and TI-allowance misreads) + 4 Important, all fixed;
pass 2: 2 Important (T3 signature-block layout, initials/witness lines) + 2 Minor, all fixed.
