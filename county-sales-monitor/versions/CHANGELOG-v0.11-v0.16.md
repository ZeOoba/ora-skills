# county-sales-monitor changelog archive, v0.11–v0.16

Full-text entries rolled off the inline Changelog under the 6-entry retention rule. Repo-only; excluded from packaging. Open range: later compressions append here, newest first.

- **v0.12 (2026-11-05):** The Geography line said "the other eight ORA clusters
  are Tier B/C". That was true while Tier A held three clusters; with Cook IL
  (v0.10) and the Indianapolis cluster (v0.11) promoted it is six, so the line
  now names no count. Wording only; no county, tier or price rule changed.
- **v0.11 (2026-10-30):** Indianapolis cluster IN (Marion, Hamilton, Boone,
  Hendricks, Johnson, Hancock) promoted to Tier A as a partial-price source. The
  Worker adapter is `src/counties/indiana.ts` + `src/sdf.ts`. Only priced
  disclosures are emitted; confidential ones are counted on coverage. Industrial
  class list 330/340/345/346/350/370 **ratified by Gabriel 2026-10-30**.
  Worker county labels carry the state suffix (`Marion IN` ...) to stay distinct
  from same-named counties elsewhere. No change to scored or governor constants.

- **v0.12.1 (2026-11-14):** Wording only: dollar figures in the body now read "USD n" with no dollar sign before a digit, because a skill invoked with arguments has every dollar-digit sequence in its body replaced by an argument token (`tools/lint_skill_dollar_args.py`). No value, rule, threshold or constant changed.
