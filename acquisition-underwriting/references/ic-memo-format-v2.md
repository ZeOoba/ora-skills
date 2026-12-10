# IC Memo — Format v2 (first-time-reader layout)

> **Superseded on 12/07/2026 by format v3** (`ic-memo-format-v3.md`, Gabriel). Every new FULL / UNDERWRITE memo and the next revision of a v2 memo use v3. This page is kept to read and check a memo already released in v2 (`release_check.py --memo-format v2`).

Piloted on Pursuit P-07 (Kansas City) IC Memo v12 (2026-12-02); acquisition-underwriting v4.67. Gabriel's decisions 2026-12-02: reader = Eric / a first-time reader; one-page summary + 6–7 page body + appendices; provenance as superscript markers with a footer legend; P(exec) on page 1, scorecard in an appendix; **Word .docx only (no PDF)**; pilot then standardize.

**Relationship to the canonical 12 sections (`ic-memo-structure.md`):** v2 is a presentation layer. Every required §1–§12 element stays in the memo (pre-mortem, Lease-Type Register, edge scan, after-tax block, QUESTIONS FOR GABRIEL); v2 changes order and placement as mapped below, and the §-numbers cited elsewhere in SKILL.md keep pointing at the same content.

## Page plan
| Page | Content | Canonical § |
|---|---|---|
| 1 | Kicker + title + one-line description + meta line; **navy verdict banner** (recommendation in caps + one sentence of conditions); **5 KPI tiles** (price/all-in, YoC vs floor, 10-yr IRR vs floor, walk + overage, chance of closing) that read the model's Dashboard cells; **Why buy / What could go wrong** (3 bullets each); **Decisions needed** checkbox box | §1, §2 (Why buy: buy-box fit and path to value) |
| 2 | Deal at a glance: negotiation timeline table; conditions-before-spend table with RED/AMBER/GREEN badges; walk-vs-offers chart; "what changed since vN" box (≤5 bullets); contents | §1, §12 |
| Body | 1 Property and site · 2 Tenants and leases (opens with the Lease-Type Register) · 3 Financials (floor-test table with PASS/FLAG badges, NOI chart + table, scenario IRR chart, price-case table) · **4 Risks and pre-mortem** ("assume the deal failed — why?" framing; likelihood/impact heat badges, sorted by severity) · **5 Upside and edge scan** (category table: income, land and entitlement, renewal, seller, taxes, building systems; then the Discount breakdown) · 6 Exit and hold · 7 Next steps (action/owner/when) ending with the **QUESTIONS FOR GABRIEL** block (open items as multiple choice, recommended option marked; decided items recorded) | §3–§12 |
| Appendices | A Replacement cost and land · B Debt and after-tax · C All scenarios + scorecard · D Data conflicts and sources · E Underwriting rule notes (opens with "Assumptions that decide this deal": the five inputs that move the verdict, with confidence and what-if-wrong; then floor build-up, walk legs, exception, rule references, QC line) · F Glossary · **G Market, location and portfolio checks** (submarket read and bear-mode state, Stage 2.7 location score, Stage 2.3 portfolio LTV and concentration, FORT grade, gate flags) | §4, §6, §7, §10, conflict register |

## Writing rules
- Every section opens with a gold **Bottom line** sentence that states the conclusion.
- A heading in section 2 names the Lease-Type Register and an appendix heading names the Glossary, both in a Word Heading style (`K.h1`, or `K.doc.add_heading(text, 2)` for a sub-heading); any numbering or punctuation is fine. The release check reads the headings from the Word file, so a bold line, a sentence or a table cell does not count.
- Plain language in the body; rule numbers, version tags and code names live only in Appendix E.
- Chart titles state the takeaway ("4 of 11 cases clear the floor — tenant behavior decides the return"), not the content.
- Tables: DM Sans text, IBM Plex Mono numbers right-aligned, navy header, parchment banding; status cells as colored badges.
- Provenance: [EST] [FORECAST] [DATA-GAP] [UNVERIFIED] [SPECULATIVE] render as gold superscripts E F G U S; legend in the footer; header carries "Internal — not for counterparty distribution".
- Glossary covers every term a first-time reader needs (walk price, lease as written vs as operated, NNN, ROFR, purchase option, estoppel, Phase I/II, REC, CERCLA/MRBCA, yield on cost, unlevered IRR, replacement-cost discount, P(exec), downtime/free rent/TI/LC).

## Build and release
- Build with `scripts/ora_memo_kit.py` (title_block, verdict_banner, kpi_tiles, two_col, callout, bottom_line, table with badges, fig, glossary, h1(newpage=True)); figures read the released model.
- Page-1 KPI values must equal the model Dashboard cells (same workbook version named in the meta line).
- Release gate: `docx_page_check.py memo.docx --expect-p1 RECOMMENDATION --expect-p1 "DECISIONS NEEDED" --expect-p2-first "Deal at a glance"` (no blank or orphan pages; the whole summary on page 1: page 2 must open with the Deal at a glance heading, so any spill fails), run by `release_check.py --memo-format v2` together with the model checks; with `--memo-format v2` it passes these three checks (`--expect-p2-first ""` turns the page-2 check off for a memo not built with the kit). The format v2 required content (pre-mortem, edge scan, QUESTIONS FOR GABRIEL, Lease-Type Register, Glossary, Bottom line; case- and hyphen-insensitive) is checked with `--v2-required`, which `release_check.py --memo-format v2` passes (`--memo-format plain` skips it); any missing item is a MISSING finding and blocks release. In a kit run the gate is ora-mf-kit `release_gate.py` (SKILL.md, Release gate and revisions).

## Lesson (2026-12-03)
The first condensed memo (Pursuit P-07 v13) dropped the pre-mortem label, the edge scan and discount breakdown, the market/location/portfolio checks and the QUESTIONS FOR GABRIEL block, and still passed the layout-only page check. v14 restored them, and the page check now fails any memo missing the required content set.
