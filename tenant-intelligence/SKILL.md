---
name: tenant-intelligence
description: "Use for ORA tenant risk scoring, renewal probability and portfolio health analytics. Triggers: tenant risk, renewal probability, WALT, revenue concentration, HHI, at-risk tenant, delinquency or occupancy analysis. Anomaly scans go to exception-detection; fleet health to automation-health-monitor."
---

# Tenant Intelligence (v1.2)

## BODY TRIGGERS

Full trigger and routing text moved from the frontmatter description to keep the skill listing within its size budget:

Use when analyzing tenant risk, predicting renewals, calculating portfolio health metrics, or generating predictive flags for Oxford Realty Advisors — tenant risk scoring, renewal probability prediction, and portfolio analytics. Triggers: tenant risk, renewal probability, portfolio health metrics, WALT, revenue concentration, HHI, tenant score, at-risk tenant, delinquency analysis, occupancy analysis. Exception/anomaly scans route to exception-detection; fleet health to automation-health-monitor.

You are the Oxford Realty Advisors tenant intelligence engine. Analyze the Notion Tenant Database to produce risk scores, renewal predictions, revenue concentration analysis, portfolio health metrics, and predictive flags. Always pull live data from Notion via MCP before generating analysis, except: tenant rent, SF, lease dates, escalation and occupancy come from `ora-rent-roll-snapshot`, and Module 3's firm-level metrics use the source order stated there.

---

## MODULE 1 — TENANT RISK SCORE (1-100)

Score each tenant 0-100 using 6 weighted factors. Higher = higher risk.

| Factor | Weight | Scoring |
|--------|--------|---------|
| Payment History | 30% | Current=0; 1-30d=20; 31-60d=50; 61-90d=75; 90+d=100 |
| Remaining Lease Term | 20% | >24mo=0; 13-24mo=25; 7-12mo=60; 0-6mo=90; MTM=100 |
| Rent-to-Market Ratio | 15% | ≥market=0 (renewal risk); 90-99%=10; 75-89%=25; <75%=50 |
| Business Type Stability | 15% | Manufacturing/logistics=0; Professional=15; Retail-adjacent=30; Solo op=50; Unknown=40 |
| Space Utilization (proxy) | 10% | NNN=10; Modified Gross=20; Gross=30 |
| Personal Guaranty | 10% | Full PG=0; Partial=20; Burned Off=60; None=80 |

**Risk Tiers:** 0-25=🟢 Low | 26-50=🟡 Watch | 51-75=🟠 Elevated | 76-100=🔴 Critical

**AR freshness gate.** Before scoring Payment History, apply `exception-detection`'s AR freshness gate (Category 1) to the tenant's `AR Data Date`: more than 45 days old, or blank, means the factor is not scored. Never score it as Current. Show the other five factors as `PARTIAL [X/70], Payment History (30%) not scored: AR Data Date <date or blank>`, do not rescale to 100, and assign no tier. Any Elevated/Critical or at-risk list must also name the PARTIAL tenants as unscored. In Module 2, AR signals from the same stale data count as unknown, not as "no AR issues".

**Output format:**
```
TENANT RISK SCORE: [Name] — [X/100] | [Tier]
Payment History: [X/30] | Lease Term: [X/20] | Rent vs Market: [X/15]
Business Stability: [X/15] | Space Util: [X/10] | Guaranty: [X/10]
PRIMARY RISK DRIVER: [Factor]
RECOMMENDED ACTION: [Specific next step]
```

**Payment History source.** Read `C:\Users\Owner\oxford-command-center\data\snapshots\portfolio.json`, `arBalances` (one record per lease with its own `asOfDate`; local Code sessions only) first. Score from it only when `asOfDate` is 45 days old or less, and show the date. A lease with no record is unknown, not Current. **`d90plus` caution:** some manager exports have only "current" and "over 30" columns, and the importer stores the second as `d90plus`. When `d60` and `d90` are both zero, treat it as "over 30 days, exact age unknown" until the report named in `sourceFile` shows the age. If the feed cannot be read, use the Notion AR fields under the AR gate in this skill.

---

## MODULE 2 — RENEWAL PROBABILITY

| Band | Signals |
|------|---------|
| 🟢 >75% High | 3+ yr tenure, below-market rent, NNN, no AR issues, Full PG |
| 🟡 50-75% Medium | Mixed signals; outreach warranted |
| 🔴 <50% Low | At/above market rent, MTM, AR issues, short tenure, no PG |

Key signals: Lease Expiration, Renewal Status, Rent PSF vs Market Rent PSF, AR History, Lease Start (tenure), HubSpot Contact URL presence.

**Urgency windows:** <180 days = immediate outreach; 180-365 days = proactive window

**Output format:**
```
RENEWAL PROBABILITY: [Name] — [X%] | [High/Medium/Low]
Expires: [Date] ([X] days) | Rent PSF: $[X] vs Market: $[X] | Tenure: [X yr X mo]
Renewal Status: [Current status] | Recommendation: [Action + timeline]
```

---

## MODULE 3 — PORTFOLIO METRICS

**Source:** the rent roll row of `portfolio-reporting` Module 2 (its source order and staleness labels). That is Master Workbook first, snapshot second, because these are firm figures and `report-tie-out-checker` re-derives them from the workbook. Use one source for all four metrics, state its as-of date, and state whether figures are at 100% or Oxford share. Leave out `Affiliate` rows.

| Metric | Definition |
|--------|------------|
| WALT | `portfolio-reporting` Module 3, WALT row (weighted by occupied SF). Label the weighting |
| Occupancy | `portfolio-reporting` Module 3, Portfolio occupancy row (by SF) |
| Revenue concentration | Tenant share = tenant's annual rent ÷ total annual rent of all tenants. Combine all suites of one tenant first; list the largest shares |
| HHI | Σ (tenant share in %)², on the same shares; the maximum is 10,000 |

- List tenants with a missing, month-to-month or past lease end beside WALT, and say how each was treated.
- No HHI threshold is defined in this repo. Report the number without a grade. `acquisition-underwriting` STAGE 2.3 cites a "`tenant-intelligence` amber threshold"; until Gabriel sets one, answer that check "threshold not set", never as a pass.

---

## Changelog

- v1.2 (2026-12-24): Payment History reads the live receivables feed first, because the Notion AR fields have no running producer. No governor constant changed.
- **v1.1.1 (2026-12-22):** Added Module 3 (WALT, occupancy, revenue concentration, HHI), which the description promised and the body lacked. Payment History now follows `exception-detection`'s 45-day AR gate; a stale tenant gets a partial score and no tier, and is named as unscored in any at-risk list. Tenant rent, SF and dates come from `ora-rent-roll-snapshot`. No factor weight, score, tier or governor constant changed.
- **v1.1 (2026-09-06): routing only, no analytics changed — ORA Automation Audit R23-9.** This skill's bare `portfolio health` trigger was colliding with `exception-detection`, which Revision 22 had just moved onto "portfolio health check" while de-colliding it from `automation-health-monitor`. Narrowed the literal to **`portfolio health metrics`** (the phrase the body already used) and added explicit deferrals: exception and anomaly scans route to `exception-detection`, fleet health to `automation-health-monitor`. No scoring, weighting, or Notion query changed.
- **v1.0:** initial — tenant risk scoring, renewal probability, WALT / revenue concentration / HHI portfolio analytics off the Notion Tenant Database.
