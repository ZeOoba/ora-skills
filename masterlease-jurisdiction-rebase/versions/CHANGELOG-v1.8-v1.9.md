# masterlease-jurisdiction-rebase changelog — v1.8 to v1.9

- v1.9 (2026-10-15): v3.0 short-form multi-tenant MG master support. (1) **Form detection** —
  `master_form()`/`is_v3()` read the footer tag; `rebase_one()`, `post_check()` and `main()`
  dispatch on it; filename/footer version mismatch and mixed footer tags abort. (2) **v3.0
  engine** — `build_rules_v30()`, `apply_signature_note_v30()`, `rebase_one_v30()`,
  `post_check_v30()` (tokens, Ohio/OHIO/Revised Code/R.C. residue, state, savings clause,
  footer tag, entity). Anchors from the master↔template diff; see the v3.0 section. (3)
  **Config** — `v3_0` entries for MD-EAS, MD-SBY, MO-RAY, OH-MOR; `v3_signature_note` in the
  MD/MO overlays; **MD-SBY payee/PM fix** (SVN Miller Commercial Real Estate, 206 East Main
  Street, Salisbury, MD 21801 — run-memo open item; old values kept in `_payee_note_2026-10-15`).
  `--all` on a v3.0 master emits only `v3_0` properties. (4) **Tests** — `fixtures/` gains the
  v3.0 master and `fixtures/v3.0_expected/` (the four 2026-10-08 templates, unmodified copies);
  new `V30ParityTests` (12: form detection, config keys, text parity, character-format parity,
  Salisbury pre-fix delta, CLI `--all` set, NNN refusal, anchor drift, duplicated anchor,
  missing signature note, missing `v3_0`, v2.7 path untouched). Fixed: the
  `if __name__ == "__main__"` block sat above `TestFooterFillAllParts`, so `python3 test_rebase.py`
  ran 6 tests, not 7 (discovery ran 7); the CLI subprocess test now runs `-I -B`. Suite: **19
  passed** (script mode and discovery). v2.7 `--all` re-run: six templates, all 0/60 on
  lease-form-qc v2.10; v3.0 `--all`: four templates, all 0/65.
- v1.8 (2026-10-06): v2.7 revision cycle. (1) **Home-state path** — `build_rules_home()` +
  `home_state` config flag; post-check and test branches skip Ohio residue; first property
  OH-MOR (384–420 Morrison Rd, parcel 010-208204). (2) **Footer
  fill fix** — walk every footer part, not `section.footer`; new `TestFooterFillAllParts`
  (red on v1.7 for MD-COL/OH-MOR, green on v1.8). (3) **Config** — MD-EAS ZIP 21601, MO-RAY ZIP
  64133, MD-SBY premises/building/project rebuilt on the SDAT-verified 2203 Marvel Road /
  2205–2207 Northwood Drive addresses with tax map/parcels; SDAT provenance notes. (4) **Parity
  fixture** swapped v2.6 → v2.7 (accepted master; v2.6 retained). Suite: 7 passed / 23 subtests.
