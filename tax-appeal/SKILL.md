---
name: tax-appeal
description: "Use to evaluate whether an ORA property tax assessment should be appealed and to run the appeal: assessment, assessed value, tax reduction, protest or grievance, income-approach valuation, or an uploaded tax bill or assessment notice. Rate and base lookups alone go to ora-millage-lookup."
---

# Property Tax Appeal Decision Engine (v1.4.3)

## BODY TRIGGERS

Full trigger and routing text moved from the frontmatter description to keep the skill listing within its size budget:

Use whenever the user mentions: property tax, tax assessment, tax appeal, assessed value, tax reduction, county assessor, millage rate, tax bill, reassessment, tax protest, tax grievance, income approach valuation, or any request to evaluate whether an Oxford Realty Advisors property tax assessment should be appealed. Also trigger when the user uploads a property tax bill or assessment notice.

Systematic tax assessment analysis and appeal recommendation for Oxford Realty Advisors.

---

## 1. ASSESSMENT DATA COLLECTION

When a tax assessment is provided (uploaded bill, manual input, or Notion lookup):

### Required Inputs
| Field | Source |
|-------|--------|
| Property address | User or Notion Property Financials |
| Current assessed value | Tax bill or county assessor website |
| Prior year assessed value | Tax bill or county assessor website |
| Tax rate / millage | Tax bill or county lookup |
| Assessment ratio (assessed value as a share of market value) | County record, or the state's primary source (see Section 3) |
| Taxable base, rate and rate unit | `ora-millage-lookup` |
| Annual tax amount | Tax bill (check: taxable base × rate should reproduce it) |
| Assessment date | Tax bill |
| Appeal deadline | Jurisdiction-specific (see Section 5) |
| Current in-place NOI | Notion Property Financials or user input |
| Property SF | Notion Tenant Database or user input |
| Year built | Notion or county assessor |

### Auto-Calculate
- YoY assessment change: `(Current - Prior) / Prior × 100`
- Effective tax rate: `Annual Tax / Market Value estimate`
- Tax per SF: `Annual Tax / Property SF`
- Tax as % of NOI: `Annual Tax / NOI × 100`

---

## 2. THREE-APPROACH VALUATION

### A. Income Approach (Primary for Oxford properties)
```
Income Approach Value = Stabilized NOI / Market Cap Rate
```

**NOI Determination:**
- Use trailing 12-month NOI from Property Financials (preferred)
- Or construct from: Gross Potential Rent - Vacancy Allowance (5-10%) - Operating Expenses
- Exclude capital expenditures, debt service, depreciation
- Include management fee (even if self-managed, impute 3-5% for valuation)

**Cap Rate Selection:**
- Use the acquisition-underwriting skill's COMP GRID DISCIPLINE section (`rent-comp` retired 2026-08-05; comp-grid mechanics absorbed into acquisition-underwriting v4.11, 2026-08-12 — market-monitor's Sourcing Discipline section covers vendor-report credibility only, not comp-grid method) to pull recent sale comps and extract cap rates
- Or search: "[city] [property type] cap rate [year]"
- Apply appropriate cap rate for property class and condition
- Use cap rate RANGE to establish value range (not single point)

**Output:**
| Metric | Value |
|--------|-------|
| Stabilized NOI | $X |
| Market Cap Rate (low) | X.X% |
| Market Cap Rate (mid) | X.X% |
| Market Cap Rate (high) | X.X% |
| Income Value (low) | $X |
| Income Value (mid) | $X |
| Income Value (high) | $X |

### B. Comparable Sales Approach
- Use the acquisition-underwriting skill's COMP GRID DISCIPLINE section (`rent-comp` retired 2026-08-05; absorbed into acquisition-underwriting v4.11, 2026-08-12) to pull 3-6 recent comparable sales
- Calculate median and mean price/SF from comps
- Apply to subject property: `Comparable Value = Median Price/SF × Subject SF`
- Adjust for: age, condition, location, occupancy, lease quality

### C. Cost Approach (Supporting)
```
Cost Approach Value = Land Value + (Replacement Cost - Depreciation)
```
- **Land value:** County assessor land-only value OR comparable land sales
- **Replacement cost:** `maintenance-analytics` retired 2026-08-05, no successor named — search construction costs directly
- **Depreciation:** `Age / Useful Life × Replacement Cost` (straight-line, 40-year life for industrial), **clamped to a maximum of 90% of Replacement Cost** (a 10% residual floor — conventional appraisal practice; a fully depreciated shell still has salvage/land-assemblage value). Never let Age/Useful Life exceed 1.0 before applying it — ORA's Class B/C buy-box sits at or below the ramp's 1995 vintage endpoint (see acquisition-underwriting/SKILL.md Stage 1), so buildings past the 40-year life are the norm, not the exception, and an unclamped ratio drives Depreciation above 100% of Replacement Cost, making the improvement contribution — and potentially the whole Cost Approach Value — negative. If the subject had a material renovation, use the effective vintage from acquisition-underwriting/SKILL.md's renovation effective-vintage rule (Stage 1) instead of the actual year built, so a renovated older building isn't over-depreciated.

---

## 3. APPEAL DECISION MATRIX

**Convert to market value before comparing.** Section 2 produces full market value, but many states assess at a fraction of it.

```
Assessor's Market Value = Assessed Value / Assessment Ratio
```

- If the county record states its own market (appraised, true) value, use that and check it against the formula.
- **Ohio: 35%.** Ohio Adm. Code 5703-25-05(B) sets taxable value at 35% of true value in money; ORC 5715.01(B) caps it there (codes.ohio.gov, both retrieved 2026-12-22).
- Any other state: read the ratio from the county record or the state's primary source and cite it with its date. If it cannot be confirmed, write RATIO UNCONFIRMED and follow the rule under Decision Thresholds.
- **Example (Ohio):** assessed value USD 350,000 / 0.35 = USD 1,000,000 market value. Against an income approach of USD 800,000 the gap is 25%, so the criterion scores. Comparing USD 350,000 with USD 800,000 would have hidden it.

Score the appeal opportunity on a 12-point scale:

| Criterion | Points | Condition |
|-----------|--------|-----------|
| Income approach gap | +3 | Assessor's market value > income approach (mid) by >15% |
| Sales comp gap | +3 | Assessor's market value > comparable sales value by >15% |
| YoY spike | +2 | Assessment increased >10% YoY without physical improvement |
| Dollar savings | +2 | Potential annual tax savings > USD 5,000 |
| Timeline | +1 | Appeal deadline is >30 days away |
| Jurisdiction track record | +1 | Jurisdiction has historically favorable appeal outcomes |

### Decision Thresholds
| Score | Recommendation | Action |
|-------|---------------|--------|
| **8-12** | **STRONG APPEAL — Proceed** | Generate full appeal package |
| **5-7** | **MODERATE — Analyze Further** | Refine valuation, consider attorney cost vs. savings |
| **0-4** | **WEAK — Likely Not Worth It** | Document analysis, revisit next reassessment cycle |

**RATIO UNCONFIRMED suspends the verdict.** The two gap criteria and the dollar-savings criterion (8 of the 12 points) cannot be tested, so the thresholds do not apply. Report "NOT SCORED: RATIO UNCONFIRMED", list the criteria that were tested, and get the ratio. Do not call the appeal STRONG, MODERATE or WEAK, and do not generate the package. Still show the filing deadline.
- **Example:** a YoY spike (+2) and a deadline more than 30 days away (+1) make 3 points. That is not WEAK, because 8 points were never tested. The result is NOT SCORED.

### ROI Calculation
```
Taxable Base = Market Value × Assessment Ratio, adjusted for any exemption, phase-in or limit on taxable value
Tax on Value = Taxable Base × Effective Rate, then limited by any cap on the tax itself
Estimated Annual Savings = Tax on Value (current) - Tax on Value (proposed)
Appeal Cost = Attorney fees ($2,000-5,000 typical) + filing fees + appraisal ($1,500-3,000 if needed)
Payback Period = Appeal Cost / Annual Savings
3-Year ROI = (Annual Savings × 3 - Appeal Cost) / Appeal Cost × 100
```

Take the rate, its unit and the current taxable base from `ora-millage-lookup`, and first reproduce the value-based part of the current bill with them. If it does not reproduce, resolve that before stating any savings. Never multiply market value by the rate unless the ratio is 100%.

- **Leave out charges that do not follow value.** Special assessments (ditch, sewer, lighting, improvement districts), fees, penalties and prior balances stay the same after an appeal, unless the county confirms that a charge is set on assessed value. Take them off the bill before comparing.
  - *Example:* a USD 25,700 bill with a USD 1,200 special assessment has USD 24,500 of tax on value. If the new tax on value is USD 19,600, the saving is USD 4,900, not USD 6,100.
- **Ohio: use the effective rate, not the voted (gross) rate.** Commercial and industrial property gets its own reduction factors under ORC 319.301, applied levy by levy. Use the parcel's own effective rate for that class and tax year. The statewide averages for tax year 2024 were 100.7 mills before the factors and 66.69 after (Ohio Department of Taxation, Annual Report FY 2025, p. 130, retrieved 2026-12-22); they show the size of the error and are not a rate to use.
  - *Example (made-up rates):* market value USD 1,000,000 to USD 800,000 takes taxable value from USD 350,000 to USD 280,000. At 70 effective mills the saving is USD 4,900. At 100 voted mills it would read USD 7,000.
- **Indiana: the cap limits the tax, not the base.** The credit removes tax above a percentage of gross assessed value: 1% homestead; 2% other residential, long-term care and agricultural land; 3% nonresidential real property and personal property (DLGF Property Tax Caps fact sheet, April 2024, in.gov, retrieved 2026-12-22). ORA's industrial and flex buildings are nonresidential, so 3%; confirm the class on the parcel's tax bill. Work out the capped tax before and after, then subtract. Voter-approved referendum tax sits outside the cap, so calculate it separately and add it to both sides.
  - *Example:* a 3.5% rate with no referendum part, and gross assessed value from USD 1,000,000 to USD 800,000. Before: the lower of USD 35,000 and USD 30,000 is USD 30,000. After: the lower of USD 28,000 and USD 24,000 is USD 24,000. The saving is USD 6,000. Taking the uncapped USD 28,000 from the capped USD 30,000 gives USD 2,000, which is wrong.

Flag if payback period > 2 years (marginal return).

---

## 4. APPEAL PACKAGE GENERATION

If proceeding with appeal (score ≥5):

### Document Assembly
Use the docx skill to produce an appeal letter including:

1. **Cover letter** on ORA letterhead addressed to the appropriate review board
2. **Property description** with photos, SF, year built, condition notes
3. **Income approach analysis** with NOI documentation and cap rate support
4. **Comparable sales** with adjustment grid
5. **Proposed value** with supporting rationale
6. **Exhibits:**
   - A: Rent roll (redacted tenant names if confidential)
   - B: Operating expense summary
   - C: Sale comparable data sheets
   - D: Market report excerpts supporting cap rate
   - E: Photos of deferred maintenance or functional obsolescence (if applicable)

File naming: per ORA's three standing naming schemas (ratified 2026-06-10; ORA Cowork Global Operating Prompt v3.0, 2026-07-16 — do NOT unify; supersedes the archived v2.0/2026-06-11 doc of the same ratified rule). This appeal package is a session/analysis output → use `YYYY-MM-DD_[Topic]_[DocType]_v##.ext` in an `/outputs/` subfolder. (Supersedes the single unified "ORA File-Naming Standard 2026-05-14.md," which predates the 2026-06-10 three-schema ratification and is retained only as historical provenance.)

### Attorney Referral
Reference the Gibbs Firm (Oxford's property tax counsel) for jurisdictions requiring legal representation. Include:
- Jurisdiction
- Property parcel number
- Current assessed value
- Proposed value
- Supporting documentation package
- Appeal deadline

---

## 5. JURISDICTION-SPECIFIC PROCEDURES

> **Confirm the MECHANISM with the board, not just the answer (added v1.3, 2026-08-24).** The deadlines and
> processes below are a starting point that goes stale; the per-jurisdiction notes already say to verify them.
> Verifying means more than re-confirming a date. When a board clerk, assessor or county office tells you
> something favorable — "you can still file for that year," "no formal hearing is needed," "we can adjust it
> administratively," "just send it in" — that answers the question you asked and stops there. Before it is
> recorded as resolved, get, in writing where possible, from a **named** person: **which form or complaint
> instrument gets filed · who must sign it (owner, officer, attorney — several states restrict who may file
> on an entity's behalf) · where it is filed and by what date · whether it is decided administratively or at
> a hearing · and what the decision instrument is** (a letter, a board order, a stipulation). An
> administrative adjustment and a BOR complaint carry entirely different calendars, evidence burdens, and
> appeal rights, and "we can just fix that" is said about both. A filing path that has not been named is not
> a filing path, and an appeal whose mechanism is unconfirmed should not be carried in the ROI calc as though
> only the deadline stood between ORA and the reduction. Same discipline as `ora-flood-zoning-dd` Step 6A
> (entitlements) and `ora-millage-lookup` (rate pulls).

**A state not listed below, or a deadline whose primary source cannot be read:** write DEADLINE UNCONFIRMED and stop before advising on timing, until the statute or the state's own form has been read and cited with its date.

### Ohio — Franklin County (Columbus properties)
- **Board:** Franklin County Board of Revision
- **Cycle:** Annual assessment, triennial reappraisal
- **Deadline:** March 31 of the year AFTER the tax year, or the closing date of first-half tax collection for that tax year, whichever is later. Tax year 2026 is due by March 31, 2027 or that closing date. File with the county auditor. Source: ORC 5715.19(A)(1), codes.ohio.gov, version effective 2026-03-20, retrieved 2026-12-22.
- **Process:** Informal hearing → Board of Revision → Board of Tax Appeals → Court
- **One complaint per interim period:** a party that already filed on a parcel for an earlier tax year in the same interim period (from one reappraisal or update year until the next) cannot file again, unless one of these happened after the earlier complaint's tax lien date and was not considered in it: an arm's-length sale, a casualty loss, a substantial improvement, or an occupancy change of at least 15% with a substantial economic impact on the property. Source: ORC 5715.19(A)(2), same retrieval. **Withdrawn complaint:** the bar does not apply if that party withdrew the earlier complaint before the board heard it (ORC 5715.19(A)(5), same retrieval). *Example:* a tax year 2024 complaint withdrawn before its hearing does not stop a tax year 2025 complaint in the same interim period; one withdrawn after the hearing does. Check for an earlier filing first, and choose the year with the strongest evidence.
- **Notes:** Over-assessments can be challenged using income approach.

### Maryland (DC Metro / Baltimore properties)
- **Board:** Maryland State Department of Assessments and Taxation (SDAT)
- **Cycle:** Triennial reassessment (phased in over 3 years)
- **Deadline:** Within 45 days of assessment notice
- **Process:** Written appeal to SDAT → Property Tax Assessment Appeals Board → Maryland Tax Court
- **Notes:** Phase-in means you appeal the final value, not the phased value. Check which triennial group each property falls in.

### Indiana (Indianapolis properties)
- **Board:** County Assessor → Property Tax Assessment Board of Appeals (PTABOA)
- **Cycle:** Annual trending, full reassessment every 5 years (was 4)
- **Deadline (real property, Form 130):** depends on when the county mailed the Form 11 notice of assessment. Mailed before May 1 of the assessment year: June 15 of that year. Mailed on or after May 1: June 15 of the year the tax bill is mailed. Source: State Form 53958 (R9 / 4-26), citing IC 6-1.1-15-1.1, and the DLGF Assessment Appeals fact sheet, both in.gov, retrieved 2026-12-22. The 45-day rule on that form is for personal property.
- **Process:** Informal with assessor → PTABOA → Indiana Board of Tax Review → Tax Court
- **Notes:** Indiana uses a cost approach as the starting point but accepts income approach for commercial.

### Missouri — Jackson County (Kansas City properties)
- **Board:** Jackson County Board of Equalization
- **Cycle:** Biennial reassessment (odd years for commercial)
- **Deadline:** Typically July 1 of reassessment year
- **Process:** Informal with assessor → Board of Equalization → State Tax Commission → Circuit Court
- **Notes:** Jackson County has been controversial for assessment practices. Always verify current procedures via web_search.

**IMPORTANT:** Always use web_search to verify current appeal deadlines before advising. Deadlines change and missing them is fatal to the appeal.

---

## 6. PORTFOLIO-WIDE TAX ANALYSIS

When requested, run the assessment analysis across the entire portfolio:

1. Pull all property assessments (from Notion Property Financials or user upload)
2. Run the 3-approach valuation for each property
3. Score each property using the appeal decision matrix
4. Rank by potential annual tax savings (descending)
5. Produce a priority list: which properties to appeal first
6. Calculate total portfolio tax savings opportunity

Output as XLSX per ORA's three standing naming schemas (ratified 2026-06-10; ORA Cowork Global Operating Prompt v3.0, 2026-07-16 — do NOT unify; supersedes the archived v2.0/2026-06-11 doc of the same ratified rule). This portfolio tax-savings workbook is a session/analysis output → use `YYYY-MM-DD_[Topic]_[DocType]_v##.ext` in an `/outputs/` subfolder. (Supersedes the single unified "ORA File-Naming Standard 2026-05-14.md," which predates the 2026-06-10 three-schema ratification and is retained only as historical provenance.)

## Changelog

- v1.4.3 (2026-12-22): Ohio and Indiana filing deadlines corrected, and Ohio's one-complaint-per-interim-period rule replaces the claim that any year can be appealed; each is cited to its primary source. Assessed value is converted to market value before the gap tests, and savings compare the tax on value before and after through `ora-millage-lookup`: fixed charges left out, the effective rate in Ohio, the capped tax in Indiana. The withdrawn-complaint exception in Ohio is included. An unconfirmed ratio suspends the verdict. An unlisted state stops at DEADLINE UNCONFIRMED. No point value, score threshold or governor constant changed.
- v1.4.2 (2026-12-22): Origin notes generalised (public repo). No procedure, check, figure or governor constant changed.
- v1.4.1 (2026-11-14): Wording only: dollar figures in the body now read "USD n" with no dollar sign before a digit, because a skill invoked with arguments has every dollar-digit sequence in its body replaced by an argument token (`tools/lint_skill_dollar_args.py`). No value, rule, threshold or constant changed.
- v1.4 (2026-11-05): §7 deadline tracking repointed from `ora-pm-ledger`, which is currently not running (disabled since the 2026-09-22 fleet pause, which the stalled 2026-09-28 resume did not undo; Gabriel deferred its status 2026-10-30), to `outlook-calendar-sync`, which puts dated deadlines and hearings on Gabriel's Outlook calendar. No scoring, threshold, or valuation math changed. Review corrections applied the same day: the pause date was corrected, and filing deadlines now also get a reminder-task proposal and a `monthly-close` checklist line. No scored or governor constant changed.
- v1.3 (2026-08-24): Added the **confirm-the-mechanism** rule at the head of §5. The jurisdiction table already told the reader to re-verify deadlines; it said nothing about the far more common failure, which is taking a favorable answer from a board clerk or assessor as a resolved filing path. "You can still file for that year," "no hearing needed," and "we can adjust that administratively" each answer the question asked and stop there — and an administrative adjustment and a formal BOR complaint carry different calendars, evidence burdens and appeal rights. The rule now requires the instrument, the permitted signatory (several states restrict who may file for an entity), the venue and date, whether it is decided administratively or at a hearing, and what the decision instrument is; an appeal whose mechanism is unconfirmed must not be carried in the §3 ROI calc as if only the deadline stood in the way. Sibling rules landed the same day in `ora-flood-zoning-dd` Step 6A (entitlements, the origin case) and `ora-millage-lookup` (rate pulls). No scoring, threshold, or valuation math changed.
- v1.2 (2026-08-15): HIGH fix (Skill Text Audit findings F1/coverage-gap-3). §2.A/§2.B comp-grid pointers repointed from market-monitor (which never had comp-grid mechanics — its "absorbed" claim didn't survive inspection) to acquisition-underwriting's COMP GRID DISCIPLINE section, absorbed there 2026-08-12 per Gabriel's scoped-restore ruling; §7 cross-skill integration line repointed to match. File-naming citations in §4/§6 updated from the archived "ORA Cowork Global Settings v2.0" (2026-06-11) to the current "ORA Cowork Global Operating Prompt v3.0" (2026-07-16) — the underlying three-schema rule is unchanged, only the version/document-name citation. No scoring, threshold, or valuation math changed.
- v1.1 (2026-07-08): HIGH fix (beyond formal Skill Text Audit scope, same doctrine class as finding 5) — both file-naming citations (Appeal package, §4; Portfolio-wide XLSX, §6) repointed from the superseded single "ORA File-Naming Standard 2026-05-14.md" to the ratified three-schema doctrine (ORA Cowork Global Settings v2.0, 2026-06-10/11).

---

## 7. CROSS-SKILL INTEGRATION

- **acquisition-underwriting:** Pull sale comps for comparable sales approach and cap rate data for income approach via its COMP GRID DISCIPLINE section (`rent-comp` retired 2026-08-05, absorbed into acquisition-underwriting v4.11, 2026-08-12)
- **acquisition-underwriting:** Tax analysis is a standard component of deal underwriting — feed assessed value and tax rate into pro forma
- **(no successor):** `maintenance-analytics` retired 2026-08-05 with no successor named — deferred-maintenance depreciation arguments in the cost approach need a manual source until one exists
- **outlook-calendar-sync:** Put each confirmed appeal deadline and hearing date on Gabriel's Outlook calendar; that skill sets no reminder. For each statutory filing deadline, also propose a one-time reminder task through `register-scheduled-task`, the pattern `ora-jackson-boe-prep-reminder` and `ora-wicomico-reassessment-reminder` already use, and list upcoming deadlines in the `monthly-close` checklist. `ora-pm-ledger`, the daily ops ledger this line used to name for deadline tracking, is currently not running (disabled since the 2026-09-22 fleet pause, which the stalled 2026-09-28 resume did not undo; Gabriel deferred its status 2026-10-30), so do not rely on it. (`re-operations` retired 2026-08-05, redundant with named ops siblings.)
- **document-assembly:** Generate appeal letters using the ORA letterhead template
