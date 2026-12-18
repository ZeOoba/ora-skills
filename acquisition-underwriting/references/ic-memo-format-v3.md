# ORA IC memo — format v3 (long form)

**Adopted:** Gabriel, 12/07/2026, on reviewing a multifamily IC memo (v24): "This is what I want all of our memos to look like." Carried into acquisition-underwriting at v4.72.
- **Decisions:** keep that memo's structure with the cleanup fixes below; currency is "$"; applies to every FULL / UNDERWRITE memo.
- **Not covered:** SCREEN outputs are unchanged.
- **Replaces:** format v2 (acquisition-underwriting v4.67).
- **Builder:** `scripts/ora_memo_v3.py`.
- **Gate:** `scripts/docx_page_check.py --v3-required`, passed by default by `scripts/release_check.py --memo`.
- **First conversion:** a vacant single-building deal (12/07/2026).

## Page 1 — stands alone, ends with the Recommendation
1. **Eyebrow** (gold, DM Sans 9): `OXFORD REALTY ADVISORS · INVESTMENT COMMITTEE MEMORANDUM · vNN`.
2. **Title:** property name and address, EB Garamond 18 bold navy, two lines at most.
3. **Meta line** (IBM Plex Mono 8.5, grey). It contains:
   - underwrite type and version;
   - date;
   - the version it supersedes;
   - asset facts;
   - parcel;
   - source document.
4. **One-line version note:** the current change only, never a history.
5. Gold rule, then **DEAL AT A GLANCE**.
6. **Verdict bar** (full width, DM Sans bold, white, centered). Red = above the walk, green = at or below the walk, gold = exception. It must state the dollar gap.
7. **KPI grid**, 2 × 4 tiles: navy top rule, parchment fill, IBM Plex Mono 14 value, red when the value fails its floor. The standard tiles are:
   - price tested;
   - ORA walk (binding leg);
   - unlevered IRR (vs floor);
   - yield on cost;
   - stabilized NOI;
   - refinance;
   - levered IRR;
   - one deal-specific lever (concessions, lease-up and so on).
8. **"What has to be true at $X" table**, with columns Required · Base case · Verdict:
   - 3–5 single levers that would each clear the floor;
   - an "all upside levers together" row;
   - a final "…or the price" row.
9. **"Succeeds if… / Fails if…" table**, 4 rows.
10. **Recommendation:** at most 60 words, bold lead.

## Body — numbered, decision first
| § | Content |
|---|---|
| 1. Executive Summary & Recommendation | Verdict paragraph (≤120 words, current position only); metric table at ask / tested / walk; walk chart with a "Reading." line; exception (if any); decisions needed |
| 1A. What Has to Be True | What-moves-the-walk chart; breakeven and refinance; kill criteria and go conditions (Gate · Go condition · Kill trigger) |
| 1B. Key Findings, Scenarios and the 20-Year View | Numbered findings; Bear / Base / Bull; "In 20 years, why it failed [FORECAST]"; "…why it beat expectations [SPECULATIVE]"; "What we would wish we had thought about" |
| 1C. Public-Record Checks | Source · Finding · Implication · Model treatment |
| 1D. (deal-deciding topic) | One deep dive on the issue that decides the deal (for example concessions on a rent-controlled building, lease-up on a vacant one) |
| 2–12 | Thesis · Property · Market & submarket (metro / submarket / lease comps / sale comps) · Tenancy & leases (Lease-Type Register, abstracts, rollover) · Financial analysis (floors, NOI path, sensitivities, tax timing, after-tax every year) · Debt & capital (and alternatives) · Risk register & pre-mortem (P × severity, mitigant / kill) · Value-add, edge scan, pros & cons · Replacement cost · Exit / hold · Recommendation & next steps (diligence by value per hour, open decisions as options with a recommendation, decided and recorded) |
| 12A. Questions for the Broker | Grouped by topic; each question carries a "Why it matters:" line |
| Appendix A. Model Integrity Review | Tie-out, lint, page check, independent checker findings and resolutions; the line `Independent verifier: PASS (agent id, model, date, n findings resolved)` (v4.79, D33; without it the memo is a DRAFT) |
| Appendix B. Revision History | ONE table: version · date · what changed · walk |
| Appendix C+ | Scenarios and scorecard; data conflicts, assumptions and sources; portfolio checks |

## Cleanup rules (Gabriel's 12/07 "with the fixes")
- **No version history in §1–12.** "What moved from vNN" belongs only in Appendix B. The gate flags it as HISTORY.
- **No dated insert sections.** A finding added later folds into its topic section, and a lettered subsection names a topic, not a date.
- **Page 1 holds everything through the Recommendation.** No page except the last ends short; the gate flags SHORT, ORPHAN and BLANK.
- **The revision appendix is one table,** not a page per version.
- **Length follows the required sections, not a page count.** A vacant single-building deal runs about 15 pages; a rent-controlled multifamily deal runs 40+.

## Style
- **Page:** Letter; margins 1.0" left/right, 0.75" top/bottom.
- **Type:**
  - body EB Garamond 11;
  - H1 DM Sans 13 bold navy;
  - H2 DM Sans 11 bold navy.
- **Tables:**
  - navy header row (DM Sans, white) that repeats on each page;
  - body IBM Plex Mono 8.5 on parchment (#F5F3EF);
  - fixed column widths;
  - rows never split.
- **Charts:** 6.3" wide, followed by a **Reading.** paragraph.
- **Footer:** IBM Plex Mono 7, centered: "Oxford Realty Advisors · 9510 Persimmon Tree Road, Potomac MD 20854 · Confidential · Page N".
- **Currency:** "$".
- **Provenance tags:** [EST] [FORECAST] [SPECULATIVE] [DATA-GAP] [UNVERIFIED], shown inline as written.

## Where the skill's other memo items go
- **QUESTIONS FOR GABRIEL:** SKILL.md sends data gaps and open calls there. In a v3 memo they become the decisions needed in §1 and the open decisions in §12 (options with a recommendation; decided items recorded). Questions for the seller's side go in §12A. SCREEN outputs keep their QUESTIONS FOR GABRIEL block.
- **Pre-mortem and edge scan:** §8 and §9 name them, as the CLAUDE.md FULL-memo floor requires.
- **Lease-Type Register:** in §5, in a heading or in the text.
- **Glossary and Bottom line sentences** (format v2) are not part of v3.

## Release check
`scripts/docx_page_check.py memo.docx --v3-required` fails the memo when:
- page 1 lacks DEAL AT A GLANCE, the "What has to be true" table or the Recommendation;
- a section of 1, 1A, 1B, 2–12, 12A and Appendix A has no Word heading (Heading style) that starts with its number and holds its key words ("12A. Broker Questions …" counts as 12A Questions), or the headings are out of order;
- a page other than the first and the last has fewer than 10 body lines and no image (SHORT);
- a body line starts "What moved from v" (HISTORY);
- "pre-mortem", "edge scan" or "Lease-Type Register" appears nowhere (case- and hyphen-insensitive).

The usual BLANK and ORPHAN checks also apply. `release_check.py --memo` passes `--v3-required` by default. `--memo-format v2` checks a memo already released in format v2; `--memo-format plain` checks the layout only.
