# lease-form-qc changelog — v2.10

### v2.10 (2026-10-15) — v3.0 short-form mode, `--form`, power-rights standard

v2.7 registry (`CHECKS`, 60) untouched — no ID, severity, title, regex or logic changed; a v2.x
document with no form conflict is scanned with the identical list object. `tools/ora_doc_qc.py`
untouched. Added: form resolution (footer tag → structure → legacy default) and
`--form v2.7|v3.0` (also on `--loi-audit`); **F0** form-mismatch BLOCK; v3.0 registry (65) =
12 re-anchors (A7, B2, B3, B4, B8, F6, F13, F14, F15, F17, F19, F20), F16 N/A, F22–F26 (Class
5f); power-rights standard **FP1–FP8** with PENDING reporting and `--power-rights` (Class 5g).
`main()` now runs `_run_scan_cli()` (same flags, report block and exit codes as
`ora_doc_qc.run_cli()`, plus FORM / N/A / PENDING lines and `form`/`na`/`pending` JSON keys).
`python3 -I` fix: the unmodified v2.9 script could not import `ora_doc_qc` under isolated mode;
the script dir is now put on `sys.path` first. New `tests/test_lease_qc_v30.py` (22 tests:
registry identity, 9-document benchmarks, cross-mode F0, CLI exit codes, 12 mutation tests,
F22/F25/F26, power-rights thresholds/pending/enforced/each-element/FP8/relocation/v2.8).
Finding: the v3.0 run memo's "lease_qc 0/60" was the v2.7 scanner on v3.0 paper with eleven
vacuous passes. Repo reconcile: the corpus is committed
(`lease-form-qc/tests/fixtures/` + `masterlease-jurisdiction-rebase/scripts/fixtures/`) so the
suite runs in CI with zero skips; a missing fixture fails, never skips.
