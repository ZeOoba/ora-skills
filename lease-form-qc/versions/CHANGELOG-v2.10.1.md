# lease-form-qc changelog — v2.10.1

### v2.10.1 (2026-10-15, Phase 1 build) — FP anchors widened on real v2.8/v3.1 wording

FP1, FP4 and FP7 failed on the approved v2.8/v3.1 text although the provisions were present
verbatim; their patterns were widened to accept the hyphenated "electric-vehicle" (FP1, FP7),
"not be an eviction or entitle Tenant to any abatement" (FP1) and "energy generation" (FP4).
No other check changed. Every FP check still fails when its own provision is removed (mutation
test on both v2.8 and v3.1). Repo reconcile (2026-10-15): the real v2.8 / v3.1
masters are committed as fixtures and `test_phase1_power_rights_masters_pass_enforced` pins the
hyphenated wording (0 of 68 / 0 of 73, power-rights ENFORCED); `tests/test_lease_qc.py` (145
tests) passes unchanged on the new `_run_scan_cli()` runner (its `run_cli` is a subprocess
helper, not a pin on `ora_doc_qc.run_cli()`).
