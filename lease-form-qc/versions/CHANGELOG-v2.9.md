# lease-form-qc changelog — v2.9

### v2.9 (2026-10-06) — v2.7-standard checks F19–F21

`checks_run` 57 → **60**. Additive: no existing ID, severity, title, regex or logic changed; `tools/ora_doc_qc.py`
untouched. **F19** NOTICES (B) premises-only (HIGH — B7 blind spot), **F20** mandatory controlling rent schedule
(MED), **F21** late-signing commencement clause (MED). Clean benchmark moves to the v2.7 master fixture
(`masterlease-jurisdiction-rebase/scripts/fixtures/…v2.7_TEMPLATE.docx`); the v2.6 fixture is kept and now fails
exactly F19–F21 (asserted). New `TestV27Standards` (fire/silent pair per check); parity helpers exclude F19–F21
like T1–D2. Re-benchmarked: v2.7 master + six property templates 0/60; v2.6 master, MD-Columbia v2.6 and
OH-ST-NNN v2.6 each exactly F19–F21; the 9620 State 350 CLEAN v5 fires F21 only among the three (vintage form, expected).
