# lease-form-qc changelog — v2.11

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
