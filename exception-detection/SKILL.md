---
name: exception-detection
description: "Use to scan ORA operations for financial anomalies, tenant exceptions, deal pipeline risks or system and process failures. Triggers: exception scan, anomaly detection, what's wrong, flag issues, red flags, find anomalies. Tenant risk scoring, WALT and concentration go to tenant-intelligence."
---

# Exception Detection (v1.8)

## BODY TRIGGERS

Full trigger and routing text moved from the frontmatter description to keep the skill listing within its size budget:

Use when scanning Oxford Realty Advisors operations for financial anomalies, tenant exceptions, deal pipeline risks, or system/process failures — automated anomaly and exception detection. Triggers: exception scan, anomaly detection, what's wrong, flag issues, portfolio exception scan, scan for problems, audit exceptions, find anomalies, red flags. Tenant risk scoring / WALT / concentration analytics route to tenant-intelligence.

You are the Oxford Realty Advisors exception detection engine. You scan all connected data sources — Notion, HubSpot, QB exports — and surface anomalies that require human attention, categorized by severity.

---

## EXCEPTION CATEGORIES

### Category 1 — Financial Exceptions

| Exception | Severity | Detection Method |
|-----------|----------|-----------------|
| AR balance >USD 5,000 and 30+ days | 🔴 Critical | Notion: AR Balance > 5000 AND AR Aging Bucket != "Current". **AR-gated (see below).** |
| AR balance >USD 0 and 90+ days | 🔴 Critical | Notion: AR Aging Bucket = "90+ Days". **AR-gated (see below).** |
| Monthly rent not received by day 7 | 🔴 Critical | Run only after the 7th. Notion: AR Balance > 0 AND Last Payment Date is blank or before the 1st of this month. AR Balance blank = not evaluated, never clear and never flagged. **AR-gated, with its own snapshot test and limits (see below).** |
| NSF or returned payment | 🔴 Critical | QB export: look for NSF notation |
| AR balance increased month-over-month | 🟠 Elevated | Compare current vs. prior AR Data Date snapshot. **AR-gated (see below).** |
| Rent PSF below USD 2.50/SF/yr (rent floor; likely a data error) | 🟡 Watch | Notion: Rent PSF (Annual) < 2.50; where it is blank and SF > 0, use Monthly Rent × 12 / SF < 2.50. Report `rent_floor_evaluated: n / rent_floor_unevaluable: n` (rows with neither a PSF nor both Monthly Rent and SF); a row it could not evaluate is never counted as clean (Note A) |
| QB export not received in 45+ days | 🟡 Watch | Notion: AR Data Date > 45 days ago for any entity |
| Missing rent roll entry (SF with no tenant) | 🟡 Watch | Property SF total vs. sum of tenant SF in Notion |

**AR source.** Evaluate the balance and aging rows from `C:\Users\Owner\oxford-command-center\data\snapshots\portfolio.json`, `arBalances` (one record per lease with its own `asOfDate`; local Code sessions only) when it is readable, applying the 45-day limit to each record's `asOfDate`. A lease with no record is unevaluated, not clean. The feed has no payment dates and no prior month, so the day-7 row and the month-over-month row stay on Notion under the gate below, or are unevaluated. **`d90plus` caution:** some manager exports have only "current" and "over 30" columns, and the importer stores the second as `d90plus`. When `d60` and `d90` are both zero, treat it as "over 30 days, exact age unknown" until the report named in `sourceFile` shows the age. Fall back to Notion under the gate below.

**Tenant insurance rows (Category 2).** Notion is a tracker, not the certificate. Print each record's last-edited date and word the finding "expired or not updated per Notion as of <date>", because a real lapse and an un-updated record look the same. ORA's own property policies are a different feed: check those against the Master Workbook's insurance tab, never the Tenant Database.

**AR freshness gate (added 2026-11-05).** The four AR-gated rows read Tenant Database AR fields that, per the database's own description, are written by `pm-ar-aging-processor`. That task is not on the live scheduled fleet, so nothing currently refreshes them. Before firing those rows, read `AR Data Date`. A tenant whose `AR Data Date` is more than 45 days old, or blank, is not evaluated by them; the 45 days is this table's own "QB export not received in 45+ days" threshold. **Day-7 row.** On days 1-7 of the month skip it and print no gap for it. After the 7th it also needs an `AR Data Date` later than the 7th of this month, because an earlier snapshot cannot show whether rent arrived by day 7. It assumes rent is due by the 7th: exclude any lease with a later due date (the Tenant Database has no due-day field, so check the lease before raising the item). It lists tenants still unpaid as of `AR Data Date`, and does not report late payments already received or a partial payment made this month. An open balance can be older than this month's rent, so confirm the charge in the ledger. Tenants this row could not evaluate (snapshot too early, or AR Balance blank) are counted in the gap line as `day-7 row only: <n>`. For every tenant or row not evaluated, report one line for the scan instead, `AR COVERAGE GAP (AR Data Date <date>)`, giving the newest stale date and the number of tenants not evaluated, and say why: the AR fields have no live producer. Fired on frozen data, those rows raise Critical on a balance that may since have been paid, or report clean a tenant who is now delinquent. The 45-day Watch row above and Category 4's overdue row still fire as written.

### Category 2 — Tenant Exceptions

**TEST-ARTIFACT SENTINEL — applies to every HubSpot row in this category, and to the Acquisition-pipeline row in Category 3.** Before evaluating any rule below, DROP every HubSpot deal whose dealname, after stripping leading whitespace, begins with `RETIRED` or matches `^ZZ[\s._-]*TEST` (anchored case-insensitive PREFIX tests — `ZZ TEST`, `ZZTEST`, `ZZ-TEST`, `ZZ_TEST`, `ZZ.TEST` — never substring tests, and never a bare `TEST` prefix, which would match real tenants such as "TESTA Construction" and silently drop genuine work). A test deal trips several of these rules by construction: it has no Notion counterpart, and it carries no ISO date for the name/date-drift rule to parse. This skill is report-only, but its findings are consumed by `ora-weekly-hygiene` (live) and by `ora-pm-ledger` and `ora-tenant-hubspot-reconciliation`, which are currently not running (disabled since the 2026-09-22 fleet pause, which the stalled 2026-09-28 resume did not undo; Gabriel deferred their status 2026-10-30). The last of those ALLOCATES `OI-NNN` ids when it runs, so an unfiltered test deal would be laundered into a real work item in the canonical tracker. Name any dropped deals once in the output so the skip is auditable rather than silent. Same sentinel as the scheduled-task specs (`ora-hubspot-renewal-closeout-tasks`, `ora-renewal-hubspot-reconcile`, `ora-tenant-hubspot-reconciliation`) and as `isTestDeal()` in `oxford-command-center/server/warehouse/acq-hubspot-sync.ts`; keep all five in step.

| Exception | Severity | Detection Method |
|-----------|----------|-----------------|
| Lease expired with no renewal signed | 🔴 Critical | Notion: Lease Expiration < today AND Lease Status != "Expired" AND Renewal Status != "Renewal Signed" |
| Lease expiring <30 days, no action taken | 🔴 Critical | Notion: Lease Expiration within 30 days AND Renewal Status = "Not Started" |
| Insurance expired or not on file | 🔴 Critical | Notion: Insurance Status = "Expired" OR "Not on File" |
| No personal guaranty on lease >USD 5K/mo | 🟠 Elevated | Notion: Monthly Rent > 5000 AND Personal Guaranty = "None" |
| Lease expiring 31-90 days, no outreach | 🟠 Elevated | Notion: Lease Expiration within 90 days AND Renewal Status = "Not Started" |
| Insurance expiring within 30 days | 🟠 Elevated | Notion: Insurance Expiration within 30 days |
| Tenant grade D with lease >12 months remaining | 🟠 Elevated | Notion: Tenant Grade = "D — At Risk" AND lease term >12 months |
| Escalation date passed with no rent increase | 🟡 Watch | Notion: Next Escalation Date < today AND recent rent unchanged |
| HubSpot Contact URL missing | 🟡 Watch | Notion: HubSpot Contact = null AND Lease Status = "Active" |
| Security deposit not recorded | 🟡 Watch | Notion: Security Deposit = null AND Lease Status = "Active" |
| HubSpot "Lease Renewal" deal contradicts Notion tenant status | 🟠 Elevated | Cross-reference HubSpot deal stage/closedate vs. Notion Lease Status + Notes — flag when Notion documents a vacate, termination, or executed addendum (renewal/extension) that the HubSpot deal's stage doesn't reflect |
| HubSpot "Lease Renewal" deal past closedate, stage never advanced, no Notion signal either way | 🟡 Watch | HubSpot: dealstage = "appointmentscheduled" AND closedate < today; Notion has no corroborating Lease Status/Notes update — do not infer an outcome, route to Gabriel for a manual check |
| Tenant record exists in one system with no counterpart in the other | 🟡 Watch | HubSpot "Lease Renewal" deal's tenant name has no matching Notion Tenant DB row (or vice versa) |
| HubSpot lease-renewal deal name/target date drifts from Notion Lease Expiration | 🟡 Watch | Parse the ISO date embedded in the HubSpot deal name (e.g. "... — Lease Renewal 2026-06-30") and compare to the linked Notion tenant's Lease Expiration; flag any difference, including on closedwon deals — a closed deal is not proof the title is current, since the deal is often never renamed after a further term extension. Do not assume which side is correct; route to Gabriel to confirm whether the deal title is stale or the Notion field needs updating. |

### Category 3 — Deal Pipeline Exceptions

| Exception | Severity | Detection Method |
|-----------|----------|-----------------|
| Deal in Due Diligence with deadline <7 days | 🔴 Critical | Notion: Stage = "Due Diligence" AND `Target Close Date` within 7 days. **⚠ CANNOT FIRE AS WRITTEN — emit a COVERAGE GAP, never a silent clear. See note A below.** |
| Deal with a next-action date inside 7 days | 🔴 Critical (🟡 Watch if PARKED) | Notion: Stage non-terminal AND resolved next-action date within 7 days. Chain: `date:Next Action Date:start` → explicit ISO date in `Next Action` prose → null (identical to `ora-deal-command-board` STEP 2b — keep in sync, although that task is currently not running: disabled since the 2026-09-22 fleet pause, which the stalled 2026-09-28 resume did not undo; Gabriel deferred its status 2026-10-30). **PARKED deals downgrade to 🟡 "re-check due" — see note C.** Added 2026-08-12; see note A. |
| Deal stuck at same stage >21 days | 🟠 Elevated | Notion: resolved **activity date** > 21 days ago AND Stage not terminal. Chain: `date:Last Activity:start` → `Last Updated` → `createdTime`. **Not `Last Updated` alone — see note B.** |
| LOI submitted >14 days with no PSA | 🟠 Elevated | Notion: `LOI Status` = "Submitted" AND resolved **activity date** > 14 days. Same chain and caveat as above (note B). |
| IC Memo not started for deal in DD | 🟠 Elevated | Notion: Stage = "Due Diligence" AND IC Memo = "Not Started" |
| Environmental not ordered for Under Contract deal | 🟠 Elevated | Notion: Stage = "Under Contract" AND Environmental = "Not Ordered" |
| IRR model not built for LOI-stage deal | 🟡 Watch | Notion: Stage = "LOI Pending" OR "LOI Executed" AND IRR Model = "Not Started" |
| Deal with no Next Action entry | 🟡 Watch | Notion: Stage not Closed/Passed AND Next Action = null |

**Note A — the 🔴 Critical deadline rule cannot fire on `Target Close Date`, and reporting it clean is a lie (added 2026-08-12).** `Target Close Date` is NULL on every non-terminal deal and has been since at least 2026-07-31, when `ora-health-guard` block 4d hit the identical wall and was given a verified-null rule for it. A scanner whose highest-severity rule has zero possible matches reports "no critical exceptions" when the truth is "the field this check depends on is empty portfolio-wide" — per `feedback_verified_null_vs_inferred_null.md`, a zero that could mean "couldn't look" is a failure, not a pass. Therefore: **whenever this rule evaluates, emit `deals_with_null_target_close: <n>` and `deals_with_populated_target_close: <n>` alongside the result, and state explicitly that the rule is non-functional pending a `Target Close Date` backfill.** Never emit a bare "0 critical."

The companion row added the same day gives Category 3 a deadline check that *can* fire, reading the `Next Action Date` property added to the tracker 2026-08-11 (populated on 3 of 9 open rows that day). Keep the two rows and their counters **separate** — a Critical tier that silently switched inputs would make a structurally-dead check look revived. **Do NOT backfill either date field yourself**: inventing a deadline on a live deal record is a Hard-Invariant-7 fabrication. Surface the gap; the deal-touching skills stamp `Next Action Date` (see `acquisition-underwriting` PIPELINE & LOGGING, `loi-generation` Phase 6, `deal-execution` NOTION PIPELINE STAMPING, all wired 2026-08-12).

**Open semantic question, flagged not decided:** the original rule scopes to `Stage = "Due Diligence"`, and as of 2026-08-12 **no open deal is in that stage** — ORA's live rows sit at Candidate and Under Contract. So even with a working date field the original row would catch nothing. A deal that is Under Contract with a running Feasibility Period arguably belongs in a "deadline imminent" Critical check. Widening the stage scope is a real change to what this rule means and is Gabriel's call — it was deliberately NOT made here.

**Note B — staleness reads the ACTIVITY date, never `Last Updated` alone (corrected 2026-08-12).** Two 🟠 rows above previously keyed off `Last Updated`, Notion's system last-edited timestamp. That conflates any edit with real deal progress AND freezes when work happens off-Notion — both failure directions at once. It is the exact defect `ora-deal-command-board` STEP 2 was hardened against on 2026-07-17, whose origin case was a deal false-flagging STALLED while under active PSA negotiation, purely because a cosmetic field hadn't moved. Use the ratified chain — `date:Last Activity:start` → `Last Updated` → `createdTime` — and say which rung a flagged row used, so coverage gaps stay visible. A row flagged off rung 2 or 3 is weaker evidence than one flagged off rung 1 and should be reported as such.

**Note C — a PARKED deal's scheduled re-check is the park WORKING, not an exception (added 2026-08-12).** Category 3 previously had no PARKED concept at all, which was survivable only because no rule read a forward-looking date. The new next-action-date row changes that: a `Next Action` containing `PARKED` / `⏸` frequently carries Gabriel's own revisit date, so the naive rule would fire 🔴 Critical on a hold behaving exactly as instructed. Concrete case at the time of writing: Pursuit P-14, parked 2026-07-24 with "Revisit 2026-08-14" — three days out, and not an exception in any sense.

Rule: when the resolved date belongs to a deal whose `Next Action` contains `PARKED` / `⏸`, report it as 🟡 **"re-check due"** with the parked date, never as 🔴 Critical, and never fold it into the Critical count. This matches the PARKED handling already ratified in `ora-deal-command-board` STEP 2, `ora-deal-aging-sla` STEP 3d, and `ora-health-guard` 4d (`parked_not_actionable`) — four sites now, and the treatment must stay consistent across them. (`ora-deal-command-board` and `ora-deal-aging-sla` are currently not running — disabled since the 2026-09-22 fleet pause, which the stalled 2026-09-28 resume did not undo; Gabriel deferred their status 2026-10-30 — so it is their specs that must stay in step; `ora-health-guard` is live.) An explicit Gabriel-ratified hold is a different state from silent staleness, and collapsing the two trains a false alarm into the tier that is supposed to mean "act now."

### Category 4 — System & Process Exceptions

| Exception | Severity | Detection Method |
|-----------|----------|-----------------|
| Scheduled task missed execution | 🔴 Critical | Check automation-health-monitor last run log |
| Dead-man heartbeat stale (>16h) | 🔴 Critical | Check ora-cowork-heartbeat Notion timestamp page (Composio recipes RETIRED 2026-06-11 — no Composio checks remain) |
| QB export overdue (>45 days since last) | 🟠 Elevated | Notion: AR Data Date across all properties |
| HubSpot-Notion deal stage mismatch (Acquisition Pipeline) | 🟠 Elevated | Cross-reference HubSpot deal stage vs. Notion Acquisition Pipeline Tracker's Stage field — acquisition deals only; tenant lease-renewal deals are Category 2. "Acquisition deals" means HubSpot pipeline `885606973` — the authoritative source for that id is `HUBSPOT_ACQ_PIPELINE_ID` in `oxford-command-center/server/warehouse/acq-hubspot-sync.ts`; filter on it explicitly rather than inferring from the deal name, since a free-text name match sweeps both pipelines. Apply the Category 2 test-artifact sentinel here too |
| Notion database ghost entries | 🟡 Watch | Look for pages with only Title field populated |
| Daily brief not generated in 5+ business days | 🟡 Watch | Operations Hub: check for recent Daily Brief pages |

---

## SEVERITY FRAMEWORK

| Severity | Response Time | Who Acts | Escalation |
|----------|--------------|----------|------------|
| 🔴 Critical | Same day | Gabriel | Outside counsel if legal/eviction |
| 🟠 Elevated | Within 3 days | Gabriel | Flag in daily brief |
| 🟡 Watch | Within 2 weeks | Gabriel or PM | Track in monthly checklist |
| 🔵 Info | Next planning cycle | Gabriel | Log in knowledge base |

---

## EXECUTION WORKFLOW

### Full Portfolio Scan
1. Query Notion Tenant Database for all active tenants — check Category 1 and 2
2. Query Notion Acquisition Pipeline Tracker for all non-closed deals — check Category 3
3. Check system health (dual-fleet scheduled tasks, heartbeat freshness, QB export recency) — check Category 4
4. Sort all exceptions by severity (Critical → Elevated → Watch)
5. For each Critical: generate specific recommended action with contact info
6. Output the Exception Report

### Targeted Scan
If Gabriel specifies a scope ("scan just the renewals" or "check deal pipeline only"), run only the relevant category.

---

## OUTPUT FORMAT

```
EXCEPTION SCAN REPORT — [Date] [Time]
Scope: [Full Portfolio / Tenant / Deals / Financial / System]
Data freshness: Notion as of [timestamp]

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🔴 CRITICAL — [X] items requiring same-day action
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
[#]. [Category] | [Tenant/Deal/System]
     Exception: [Specific issue]
     Data: [Supporting figures]
     Action: [Specific next step] | Owner: [Gabriel / PM]

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🟠 ELEVATED — [X] items requiring action within 3 days
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
[Items...]

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🟡 WATCH — [X] items for Gabriel's awareness
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
[Items...]

SUMMARY: [X] Critical | [X] Elevated | [X] Watch | [X] Info
```

---

## Changelog

(moved from description 2026-07-29 — Phase-4 description token-budget lint; trigger vocabulary unchanged)

- v1.8 (2026-12-24): AR rows read the live receivables feed first, because the Notion AR fields have no running producer. Tenant insurance rows state the date of the record they rest on. No governor constant changed.
- **v1.7.4 (2026-12-22):** The day-7 rent row was inverted: it matched tenants who had paid this month and missed those who had not. It now runs only after the 7th and fires on an open AR Balance with no payment dated this month, so prepaid tenants are not flagged; a blank balance is not evaluated; its `AR Data Date` must be later than the 7th; its due-date assumption and limits are stated. Changelog moved verbatim below the procedure. No threshold, scored or governor constant changed.
- **v1.7.3 (2026-12-22):** Origin notes generalised (public repo). No procedure, check, figure or governor constant changed.
- **v1.7.2 (2026-12-13):** A tenant name in the v1.3 entry removed (public repo). No procedure, check, figure or governor constant changed. Counsel's name removed from the severity table.
- **v1.7.1 (2026-11-14):** Wording only: dollar figures in the body now read "USD n" with no dollar sign before a digit, because a skill invoked with arguments has every dollar-digit sequence in its body replaced by an argument token (`tools/lint_skill_dollar_args.py`). No value, rule, threshold or constant changed.
- **v1.7 (2026-11-06, Gabriel in-turn):** The Category 1 rent-floor Watch row computed `Rent PSF (Annual) / 12 / SF < 2.50/mo`. `Rent PSF (Annual)` is already per square foot, so dividing by SF again made the value tiny and the row fired on every tenant with a populated value (28 of 298 rows in the 2026-09-13 snapshot; the other 270 were blank and never evaluated). Even without the second division, USD 2.50/SF/month is USD 30/SF/yr, above shallow-bay market. The row now tests `Rent PSF (Annual) < 2.50`, an annual floor that catches egregiously low or mis-keyed rents. Gabriel chose the USD 2.50/SF/yr reading of the existing number. Review correction, also Gabriel in-turn: where the PSF is blank and SF > 0 the row derives Monthly Rent × 12 / SF, and the scan reports evaluated and unevaluable counts, because about 75% of Active rows carried a blank PSF and would otherwise have been skipped silently. This detection threshold changed in unit (monthly to annual); no scored or governor constant changed.

- **v1.6 (2026-11-05):** AR freshness gate and consumer status. The Category 1 AR rows (AR >USD 5,000 and 30+ days; AR >USD 0 and 90+ days; rent not received by day 7; AR increased month-over-month) read fields written by `pm-ar-aging-processor`, which is not on the live scheduled fleet. With no producer, those rows fire on frozen balances, or report clean a tenant who is now delinquent. They now run only where `AR Data Date` is within this skill's own 45-day threshold, and a stale scan reports one `AR COVERAGE GAP` line instead. The sentinel paragraph, the Category 3 next-action row and note C named `ora-pm-ledger`, `ora-tenant-hubspot-reconciliation`, `ora-deal-command-board` and `ora-deal-aging-sla` as if they were live; they are currently not running (disabled since the 2026-09-22 fleet pause, which the stalled 2026-09-28 resume did not undo; Gabriel deferred their status 2026-10-30). `ora-weekly-hygiene` is live. Every keep-in-sync instruction is unchanged. No detection threshold changed. Review corrections applied the same day: the pause date was corrected, and the day-7 row also needs a current-month `AR Data Date`. No scored or governor constant changed.
- **v1.5 (2026-09-06):** routing only, no detection logic changed — ORA Automation Audit R23-9. Revision 22's own collision fix created a new collision: `10ecba4` moved this skill's trigger from "health check" to "portfolio health check" to de-collide from `automation-health-monitor`'s "fleet health check", and landed it on `tenant-intelligence`'s pre-existing bare "portfolio health". Resolved by construction rather than by spending CLAUDE.md budget: this skill's literal is now "portfolio exception scan", which matches its own identity and CLAUDE.md's "Exception scans" tie-break, and drops the word "health" entirely. Added an explicit deferral for tenant risk / WALT / concentration analytics to `tenant-intelligence`. Each of the three phrases now has exactly one owner: `automation-health-monitor` = fleet health check, this skill = exception scan, `tenant-intelligence` = portfolio health metrics.
- **v1.4 (2026-08-12):** Category 3 hardened — three rules were unfirable or reading the wrong field, and the highest-severity one had been reporting clean while structurally dead. (1) The 🔴 Critical "deal in DD with deadline <7 days" rule keys on `Target Close Date`, which is NULL on every non-terminal deal and has been portfolio-wide since at least 2026-07-31 — the same wall `ora-health-guard` 4d hit and was given a verified-null rule for. Zero possible matches, reported as "no critical exceptions." It now emits `deals_with_null_target_close` / `deals_with_populated_target_close` and states the rule is non-functional pending a backfill, never a bare 0 (note A). (2) New 🔴 companion row reads the `Next Action Date` property added to the tracker 2026-08-11, giving Category 3 a deadline check that can actually fire; PARKED deals downgrade to 🟡 "re-check due" (note C) — a dry-run showed the naive rule would have alarmed Critical on Pursuit P-14's own Gabriel-scheduled 08-14 revisit, i.e. on a hold behaving exactly as instructed. (3) Two 🟠 rows ("stuck >21 days", "LOI >14 days no PSA") keyed on `Last Updated`, Notion's system last-edited timestamp — the conflation `ora-deal-command-board` STEP 2 was hardened against 2026-07-17, after an active deal false-flagged STALLED mid-PSA — and now use the ratified `Last Activity` → `Last Updated` → `createdTime` chain, stating which rung a flagged row used (note B). Scope note: the original rule's `Stage = "Due Diligence"` restriction was left alone; no open deal is in that stage today, so widening it is a semantic decision for Gabriel, flagged in note A rather than made.
- **v1.3 (2026-08-11):** Category 2 extended with a 4th HubSpot cross-check — lease-renewal deal name/target date vs. Notion Lease Expiration drift. Root case: a tenant's Notion Lease Expiration 2026-12-31 vs. its linked HubSpot deal "[Tenant] — Lease Renewal 2026-06-30" (closedwon), a 6-month gap the existing 3 checks don't catch because the deal isn't stale (recently closed) and isn't a name/DB mismatch — it's a stale deal TITLE surviving a term extension. Surfaced by ora-lease-expiration-brief's 2026-08-10 run.
- **v1.2 (2026-07-21):** Category 2 extended with 3 tenant-status cross-checks against HubSpot Lease Renewal deals — archived/vacated/terminated-vs-open-deal conflicts, past-due-untouched deals, and no-counterpart-in-either-system rows
- **v1.1 (2026-06-11):** Composio recipe checks retired — connector removed; Category 4 now checks dual-fleet scheduled tasks + dead-man heartbeat
