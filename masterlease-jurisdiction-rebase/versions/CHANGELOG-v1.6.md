# masterlease-jurisdiction-rebase changelog — v1.6

- v1.6 (2026-08-04): Single-tenant variant support. `single_tenant_rules()` /
  `convert_to_single_tenant()` + `variant` config field + OH-ST-NNN entry;
  `rebase_one`, `post_check`, `main()` and the parity test all branch on the
  variant; `--all` now emits five templates. First run's ST_ALLOC_DEF constant
  fired ANCHOR DRIFT against the real master (reconstructed from memory instead
  of extracted) — corrected from the document text; the never-loosen discipline
  working as designed. 6/6 tests green; engine variant output text-identical to
  the 2026-08-04 hand-built canonical.
