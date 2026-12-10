# masterlease-jurisdiction-rebase changelog — v1.5

- v1.5 (2026-08-04): Phase-3 close of the v2.5→v2.6 revision cycle. (1) Parity fixture
  swapped v2.5 → v2.6 (accepted-changes copy of the redline master); v2.6 rebase of all
  four properties ran with ZERO anchor drift — no rekey needed, v1.3 anchor set carries
  forward unchanged. (2) `--out` is now `required=True` in packaged source — closes the
  v1.4 PENDING one-liner. (3) `scripts/ora_docx_redline.py` added (see section above).
  All 6 tests green against the v2.6 fixture.
