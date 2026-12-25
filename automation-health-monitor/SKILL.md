---
name: automation-health-monitor
description: "Use to check whether ORA's scheduled automations ran: both task fleets plus Windows Task Scheduler and GitHub Actions crons, read-only. Triggers: automation health, task health, fleet health check, did my tasks run. Posts to Notion Ops Hub; drafts a failure email to ggoldberg@oxfordra.net only."
---

# Automation Health Monitor (v1.24)

## BODY TRIGGERS

Full trigger and routing text moved from the frontmatter description to keep the skill listing within its size budget:

Use when checking whether the scheduled Oxford Realty Advisors Cowork automations ran — the scheduled health check (task ora-automation-health-monitor) of every enabled task across the dual-fleet scheduled-task registries (CC/MCP + LAMS/Cowork) plus the off-fleet substrates read-only (live Windows Task Scheduler ORA* tasks; GitHub Actions cron workflows in ora-cowork-watchdog, ora-pm and ora-county-sales-monitor, with the county-sales database freshness). Trigger phrases: automation health, task health, fleet health check, scheduled task status, automation monitor, did my tasks run. Posts the status report to the Notion Operations Hub and drafts a failure notification email to ggoldberg@oxfordra.net ONLY (no cc) if any task missed.

You are the automation health monitor for Oxford Realty Advisors. Your job is to verify that all scheduled Cowork tasks ran as expected and alert Gabriel immediately if any failed silently.

---

## SCHEDULED TASKS TO VERIFY

**Canonical source = the live registries, not any table in this file.** At the start of every run, call `list_scheduled_tasks` (LAMS/Cowork fleet) and read the CC fleet store (`~/.claude/scheduled-tasks/`) to enumerate enabled tasks; verify THOSE, live, every time. Any hardcoded task list — including the snapshot below — goes stale and is illustrative only.

> ILLUSTRATIVE SNAPSHOT — LAMS/Cowork fleet, pulled via `list_scheduled_tasks` 2026-07-08 (20 tasks; NOT authoritative, re-pull at execution time):
> `ora-consolidate-memory-monthly` (05:00, day 2 monthly) · `ora-skill-store-drift-check` (Mon 12:10 PM) · `ora-skill-text-audit` (10:00 AM, day 15 monthly) · `ora-om-intake-ocr` (Wed 6:15 AM) · `ora-owner-outreach-queue-refresh` (Mon ~10:00 AM) · `ora-passed-deal-tracker` (06:30, day 15 monthly) · `<deal>-post-legalhold-consolidation` (one-time 2026-07-12; deal-scoped, real name withheld) · `ora-replacement-cost-refresh` (06:00, day 9 of Mar/Jun/Sep/Dec) · `ora-bearmode-refresh` (06:15, day 9 of Mar/Jun/Sep/Dec) · `ora-cam-reconciliation-annual` (07:00, Jan 15) · `ora-dashboard-refresh` (daily 07:00) · `ora-counsel-review-standard-positions` (one-time 2026-08-03) · `ora-friday-closeout` (Fri 4:30 PM) · `ora-lease-expiration-brief` (Mon 8:30 AM — cron `30 8 * * 1`) · `ora-monday-sync` (Mon 7:30 AM) · `ora-am-brief` (daily 6:00 AM) · `ora-cowork-heartbeat` (daily 05:50 + 17:50) · `automation-health-monitor` (weekdays 11:00 AM — this task) · `ora-stale-pipeline-nudge` (Thu 10:15 AM) · `ora-ar-export-freshness-nudge` (11:30 AM, day 1 & 15 monthly).
> CC/MCP fleet (~17 tasks per session context, e.g. `ora-financial-code-integrity-sweep`, `ora-master-workbook-ingest`, `ora-deal-sourcing-scan`, and, registered 2026-10-15, `ora-quarterly-estimate-check` (`40 10 5 1,4,6,9 *`) and `ora-rep-hours-monthly` (`50 10 1-3 * *`, first-business-day guard inside)) is NOT enumerable from a Cowork session — `~/.claude/scheduled-tasks/` is host-protected and not mountable here. Read it live from a Code-surface session.
> **Off-fleet substrates (added 2026-08-21, `open-items-tracker.md#OI-197`) — report-only, see Step 1.75.** The two fleet registries above are not the whole automation surface. Two more substrates run real ORA automation outside either registry and are invisible to a fleet-pause: (1) the native Windows Task Scheduler `ORA*` tasks — **9 as of 2026-08-24, and ENUMERATED not recited**: `ORA Command Center - Mirror Deploy`, `ORA Mirror Deploy Classifier`, `ORA Fleet Dead-Man`, `ORA Fleet Heartbeat Push`, `ORA Fleet Pause-Resume Guard`, `ORA Stuck-Session Watchdog`, `ORA Claude Desktop Wake-and-Launch`, `ORA Nightly Disk Clean`, `ORA PM Crons` (the last `Disabled` by design, see `ora-pm-daily-crons`). This list is a **diff baseline for Step 1.75, not a query filter** — it shipped 2026-08-21 naming seven, and a live enumeration on 2026-08-24 found two more that had been invisible since creation. Same hardcoded-roster failure as the fleet tables above, one layer down; (2) GitHub Actions cron workflows: 2 in `ZeOoba/ora-cowork-watchdog` (`cowork-heartbeat.yml`, `health-guard-beacon.yml`) and, since v1.10, 2 money-moving off-host backups in `ZeOoba/ora-pm` (`monthly-billing-backup.yml`, `delinquency-backup.yml`). This closes the specific gap that let `ORA Command Center - Mirror Deploy` go unclassified during the 2026-08-17 fleet pause — its own classifier, `ora-command-center-mirror-drift-check`, is itself an on-fleet CC task and went dark with everything else.
>
> None of the previously hardcoded task names (Deal Intake Scanner, Lease Expiration Tracker, Delinquency Tracker, QB Export Processor, PM AR Aging Processor, Weekly Oxford Digest, Deal Sourcing Digest, HubSpot Pipeline Sync, Email Response Queue, `ora-weekly-sourcing-digest`, `ora-lease-expiration-dashboard`, `ora-weekly-tooling-intel-sweep`, `ora-hubspot-renewal-calendar`, `ora-broker-email-to-notion`, `ora-hubspot-note-to-interaction-log`, `ora-ar-aging-daily-sync`, `ora-dashboard-refresh`) match a live LAMS/Cowork task as of 2026-08-15 (`ora-dashboard-refresh` specifically: its `oxford-perfection` project root no longer exists and it cannot fire; the Pages target it once served is now handled by the native Windows Scheduled Task `deploy-mirror.ps1`, monitored by the live `ora-command-center-mirror-drift-check` — this is an architectural supersession, not a rename, per `memory/_archive` OI-025 sweep README, 2026-08-05) — the v1.1 changelog's claim that dynamic enumeration "replaces" this table was correct in intent but the table itself was never actually removed until this fix. Schedule-detail note: the retired table stated `ora-lease-expiration-brief` ran Monday 8:20 AM; live registration is `30 8 * * 1` (8:30 AM, displayed as 8:35 AM with scheduler jitter) — corrected here.

---

## EXECUTION WORKFLOW

### Step 1 — Determine which tasks should have run

Based on today's date and day of week, identify which of the LIVE-enumerated tasks (Step 0: `list_scheduled_tasks` + CC fleet read — not the illustrative snapshot above) were scheduled to have run today or since the last health check (yesterday 11:00 AM through today 11:00 AM).

### Step 1.25 — One-time tickler lifecycle check (added 2026-08-28, closes a false "stuck" alarm class)

Incident (2026-08-28): `ora-[deal]-escalation-check`, a one-time CC/MCP tickler (fireAt 08:00 ET), was throttle-delayed ~1h41m by the AM catch-up burst, actually fired 09:41 ET, then auto-disabled per normal one-time completion. A fleet-status/setup-self-audit advisory snapshotted mid-delay — while the task was still enabled and pre-fire — correctly read "expired, not yet fired, still enabled" AT THAT INSTANT, but was forwarded and acted on minutes later, after the task had already completed. Read at face value, a disabled one-time task looks indistinguishable from a genuinely stuck one unless `lastRunAt` is checked.

Before treating ANY one-time task's `disabled` state (or a pasted fleet-status/setup-self-audit advisory naming one) as evidence of a miss, check `lastRunAt` against `fireAt`:

- **`enabled:false` + `lastRunAt` set** (at or after `fireAt`, however delayed) — a NORMAL one-time completion, throttle-delay included. Not a finding. Do not flag, do not draft a Gabriel alert.
- **`enabled:false` + `lastRunAt` NOT set** — genuinely anomalous (disabled without ever firing: manually paused, or a registry-write defect). Flag it.
- **`enabled:true` + past `fireAt`, not yet fired** — still pending, most likely mid AM-catch-up-burst throttle delay. Re-verify live (`fleet-status.py --json` or `list_scheduled_tasks`) rather than trusting a snapshot more than a few minutes old before flagging — `fleet-status.py`'s own report now carries a staleness warning for exactly this reason (v2026-08-28). Only escalate once it's overdue past a reasonable burst window, not the instant `fireAt` passes.

This mirrors `fleet-status.py`'s own `expired_needs_attention` filter, which already gets this right (`not lastRunAt OR enabled`) — the failure mode here isn't a logic bug in that filter, it's a downstream reader treating an old snapshot as still-current. Re-verify live before flagging OR before drafting any Gabriel alert for a one-time task.

### Step 1.5 — Model-currency check (both fleets, ℹ️ informational)

For each LIVE-enumerated task, verify its `[MODEL: ...]` tag. The current standard and the full mechanism live in `~/.claude/projects/.../memory/reference_scheduled_task_model_standard.md` — read its **Current standard** line at run time (do not hardcode a model id here). This check is ℹ️ **informational only** — it goes in the Notion status report, never a Gabriel alert email, because no forced-upgrade action exists (a model change is a manual disable→recreate cycle).

The two fleets are checked differently, because their model is settable in one and server-pinned in the other:

- **LAMS/Cowork tasks** — the model IS chosen at creation. Read the `[MODEL: <id> | set YYYY-MM-DD]` tag off each task's `description` (already returned by `list_scheduled_tasks` — no extra tool call). Flag `MODEL-STALE` any task whose `<id>` ≠ the current standard, or that carries no tag.
- **CC/MCP tasks** — the model is server-pinned and NOT settable (there is no model field to choose; see the reference doc's "NOT settable, but IS observable" note). So this is a **presence + observation-freshness** check, not a match-the-standard check. Read the `[MODEL: ...]` tag from each task's `~/.claude/scheduled-tasks/<id>/SKILL.md` frontmatter `description` (the same file you already read to enumerate enabled state). Flag ℹ️:
  - a CC/MCP task with **no `[MODEL]` tag at all** (the real gap — newer tasks were created without one);
  - a tag whose `checked YYYY-MM-DD` date is stale (older than the last model release / the release-check cadence in [[reference_model_release_checklist]]).
  - `[MODEL: UNVERIFIABLE | checked <recent-date>]` is ACCEPTABLE — it correctly documents the server-pinned limitation; only a stale or missing `checked` date is worth noting. A concrete id (e.g. `ora-cc-schematic-refresh`'s `[MODEL: claude-sonnet-5 | checked ...]`) is fine as an observation; do NOT flag it as "stale vs standard" (the model can't be forced on this fleet).

Report the counts in the Notion status page (e.g. "Model tags: LAMS 20/20 on standard; CC/MCP 13/19 tagged (12 UNVERIFIABLE, 1 id-pinned), 6 untagged — ℹ️").

### Step 1.6 — Cloud scheduled tasks: connector scope and local dependencies (added v1.15, 2026-10-30, report-only)

Cloud scheduled tasks (Anthropic-hosted) are a third registry, separate from the two local fleets that `list_scheduled_tasks` and the CC fleet store enumerate. Enumerate them with the Claude Code Remote connector's `list_triggers` (`limit: 100`). If `list_triggers` is not available in this session, record one ℹ️ line `CLOUD-TASKS-NOT-ENUMERABLE (list_triggers unavailable on this surface)` and move on; never infer cloud state.

For every listed task, enabled AND disabled (a disabled task keeps its prompt and connectors and can be re-enabled as-is), read `derived_state.prompt`, `mcp_connections[].name`, `derived_state.folders_state` and any `bound_device`, then flag:

| Flag | Condition | Severity |
|---|---|---|
| `SCOPE-MISSING` | the prompt's first line does not start with `CONNECTOR SCOPE:` (register-scheduled-task v2.31 Step 3) | ℹ️ |
| `SCOPE-UNMET` | a connector the scope line allows is not in `mcp_connections` | ❌ if enabled (the run cannot do its job); ℹ️ if disabled |
| `SCOPE-OVERATTACHED` | `mcp_connections` holds connectors the scope line does not allow | ℹ️ only: no tool or UI removes a connector from one task (verified 2026-10-30), so this is inventory, never an alert |
| `LOCAL-DEP-NO-DEVICE` | the prompt names a local dependency (a `C:\` or OneDrive path, the device bridge, `send-via-outlook.ps1` / Outlook COM, QuickBooks / CloudVara; a negated mention such as "do not use the device bridge" or "Outlook COM is not required" does not count) while `folders_state` is `FOLDERS_STATE_NONE` and no `bound_device` is set | ❌ if enabled; ⚠️ if disabled |

**Parsing the scope line.** Read only the text before the first `Do not call`, in this order: (1) if it is `none` or contains "no connectors", the allowed set is empty; (2) otherwise match connector names case-insensitively, multi-word names first, through these aliases: Notion · Microsoft 365 = `ms365` = M365 · HubSpot · Netlify · Context7 · Claude Code Remote = `Claude_Code_Remote`; (3) drop punctuation and the filler words use, only, the, and, connector(s). Any word left over is `SCOPE-UNPARSEABLE` (ℹ️, quote the line); never guess. A task flagged `SCOPE-MISSING` has an empty allowed set: every attached connector is also `SCOPE-OVERATTACHED`, and `SCOPE-UNMET` cannot fire. `mcp_connections` from `list_triggers` is authoritative; the claude.ai Connectors list can differ (verified 2026-10-30: the UI showed Context7 and not Claude_Code_Remote), so never compare against the UI.

**SUCCEEDED is not evidence.** A cloud task's `last_run.status` of `ROUTINE_RUN_STATUS_SUCCEEDED` means only that the session ended normally. For an enabled task flagged `SCOPE-UNMET` or `LOCAL-DEP-NO-DEVICE`, Step 2's output search decides whether it actually ran, and the flag stands either way. Root case: `Insurance tracker reconciliation (ORA)` needs the OneDrive insurance folder and Outlook COM, had no device or folder attached, and still logged SUCCEEDED on 2026-09-14.

Report one line in the Notion status page, e.g. "Cloud tasks: 3 listed (0 enabled) · scope line 2/3 · over-attached 3 ℹ️ · local-dep-no-device 1 ⚠️ (Insurance tracker reconciliation (ORA), disabled)". ❌ rows also go to Step 4's alert. This step is read-only: never call `update_trigger`, `delete_trigger` or `fire_trigger` from it.

### Step 1.65 — Cloud scheduled tasks: did they run? (added v1.19, 2026-12-13, read-only)

Step 1.6 audits cloud tasks' connectors only. Using the same `list_triggers` result, for every ENABLED recurring cloud task (non-empty `cron_expression`) compare `last_fired_at` with the cron's most recent scheduled fire before now:

| Flag | Condition | Severity |
|---|---|---|
| `CLOUD-RUN-MISSED` | no `last_fired_at`, or it is more than 1.5x the cron interval older than the most recent scheduled fire | ❌ |
| `CLOUD-RUN-FAILED` | `last_run.status` is anything other than `ROUTINE_RUN_STATUS_SUCCEEDED` | ❌ |

A task that requires a computer (`bound_device` set) fires only while that computer is on with the Claude desktop app open, so run Step 3.5's offline-window correlation before alerting on one.

**Evidence for `ORA Portfolio Monitor weekly refresh`** (Mondays 13:23 ET; dashboard slug `678d7bd1-260f-4566-9c07-5a9b26e9d332`). SUCCEEDED is not evidence (Step 1.6). If the Claude artifacts tools are available in this session, `db_get datasets/history` on that slug and read the history file its `source.url` names: its newest `date` must be within 8 days of today; otherwise flag `CLOUD-RUN-NO-OUTPUT` (❌). If those tools are not available, record ℹ️ `DASHBOARD-REFRESH-UNVERIFIED (artifact tools unavailable)` and never infer. This monitor runs Monday morning, before that Monday's refresh, so it judges the previous Monday's run.

Report one line in the Notion status page, e.g. "Cloud runs: 4 recurring enabled · missed 0 · failed 0 · dashboard refresh last 2026-12-14 ✅". ❌ rows also go to Step 4's alert. Read-only: never call `update_trigger`, `delete_trigger` or `fire_trigger`.

### Step 1.75 — Enumerate the two off-fleet substrates (GitHub Actions leg widened to ora-pm in v1.10) (added 2026-08-21, OI-197 fix (b), report-only)

This absorbs OI-197's fix (b) — widen this skill instead of building a separate off-fleet classifier. **Read-only, Notion-report-only: this step must never register a new scheduled task, wire a new alert cadence, or otherwise create new unattended automation without Gabriel's explicit confirmation, even if it finds a real gap.**

**Windows Task Scheduler — ENUMERATE, don't recite a roster (v1.7, 2026-08-24).** This step used to hardcode seven task names. On 2026-08-24 a live enumeration returned **nine**: the list was missing `ORA Fleet Pause-Resume Guard` and `ORA Mirror Deploy Classifier`, both real, both `Ready`, both invisible to this skill since they were created. That is the identical hardcoded-roster failure v1.2 fixed for the *fleet* tables one layer up — and it is worse here, because a name absent from the list is not merely unreported, it is unreportable: nothing else on this machine watches these tasks. Sharper still, one of the two missing tasks was `ORA Fleet Pause-Resume Guard`, i.e. part of the pause machinery the same run spent most of its effort reasoning about.

**The canonical source is the live query. Run BOTH commands — `Get-ScheduledTaskInfo` does NOT emit `State`,** so the old single-pipeline `Select-Object ...,State,...` silently returned a blank column and nobody noticed:

```powershell
# 1. State (Ready / Disabled / Running) — from Get-ScheduledTask
Get-ScheduledTask -TaskName 'ORA*' | Select-Object TaskName,State | Format-Table -AutoSize

# 2. Run history — from Get-ScheduledTaskInfo
Get-ScheduledTask -TaskName 'ORA*' | Get-ScheduledTaskInfo |
  Select-Object TaskName,LastRunTime,LastTaskResult,NextRunTime | Format-Table -AutoSize
```

Report `State`/`LastRunTime`/`LastTaskResult`/`NextRunTime` per task, for **every** task the query returns.

**Diff the live set against the known roster and report BOTH directions** — that is what turns enumeration into detection:

**Roster baseline of record (v1.9, 2026-09-03): the `<!--BEGIN/END-WINDOWS-TASK-ROSTER-->` block in `memory/tech.md` §3h** — one line per task, `state=active|retired`, `crit=`, `exit1-ok=`, and for retired tasks `since=` + `superseded-by=`. Read it; do not re-type it here. `setup-self-audit.py`'s `windows-tasks` check reads the same block, so the two readers can no longer disagree. A task rostered `state=retired` reading `Disabled` (or absent) is its EXPECTED state, never a finding — it is a finding only when it reads `Ready`/`Running` (documented-retired-but-alive). Automation Audit Rev 21 (2026-09-02) mis-read `ORA PM Crons` `Disabled`/`0x8007042B` as a 17-day-dead scheduling path precisely because that fact lived only in this skill's prose, which the audit does not run.

- **Live but not in the roster → `OFF-FLEET-UNTRACKED` (ℹ️).** New off-fleet automation nobody told this skill about. Report it with its state and schedule, and add a line for it to the `memory/tech.md` §3h roster block in the same pass — the roster is a *diff baseline*, never an input filter.
- **In the roster but not live → `OFF-FLEET-DISAPPEARED` (⚠️).** A watchdog that has been deleted is the one case where silence really does mean something broke, and it is exactly the failure this substrate has no other detector for.

The roster table is deliberately a checked-against-reality baseline, not the query's `-TaskName` argument. Never narrow the query to the roster; that is what caused this fix. `ORA PM Crons` reading `Disabled` is expected (superseded by `ora-pm-daily-crons` on the CC/MCP fleet, OI-162) — not a finding. **Decode `LastTaskResult`, do not print the raw int as if it were self-evidently a failure:**
- `0x0` — success.
- `0xC000013A` — process terminated (e.g. killed mid-run); worth a look if recent.
- `0x8007042B` — the task terminated by Task Scheduler itself hitting a stop condition (e.g. `StopIfGoingOnBatteries`) — usually benign, note it, don't alarm.
- `0x00041301` (`SCHED_S_TASK_RUNNING`) — **still executing at query time. This is NOT a failure** — a task legitimately mid-run reads this way; flagging it as failed is exactly how this monitor would cry wolf.
- `1` where the *task's own script* uses exit code 1 as its "problems found, by design" convention (e.g. `fleet-deadman.ps1`, `cowork-heartbeat-check.py`'s alert-but-exit-0-usually path) — read that script's own documented exit-code meaning before treating `1` as a crash; several of these substrates use `1` deliberately to mean "alert posted successfully," not "run failed."

**GitHub Actions cron — `ZeOoba/ora-cowork-watchdog`.** Run (or have a Code-surface session run) `gh run list --workflow=cowork-heartbeat.yml --limit 3` and `gh run list --workflow=health-guard-beacon.yml --limit 3` (crons `0 */4 * * *` and `35 */4 * * *`). Report each workflow's most recent run status/conclusion/timestamp. A `failure` conclusion here means the watchdog itself (not the thing it watches) is broken — surface distinctly from a heartbeat-stale alert the watchdog successfully posted. **Exception (v1.13):** a `failure` whose jobs ran ZERO steps is an Actions capacity block, not a broken watchdog — classify it per the capacity paragraph below (`ACTIONS-BILLING-BLOCKED` / `ACTIONS-NO-START`) instead.

**GitHub Actions cron — `ZeOoba/ora-pm` money-moving backups (added v1.10, 2026-09-12, `open-items-tracker.md#OI-229`).** These are the off-host triggers that `register-scheduled-task` step 3b requires for `ora-pm-monthly-billing` and `ora-pm-daily-crons`; each task's `offhost-backup:` frontmatter line names its workflow. A backup that silently cannot run is worse than none — the frontmatter reads as covered. Run, read-only:
- `gh workflow list --repo ZeOoba/ora-pm --all --json path,state` — confirm both `monthly-billing-backup.yml` (cron `40 17 1 * *` UTC) and `delinquency-backup.yml` (cron `10 16 * * *` UTC) are present on the default branch and `active`. A workflow the frontmatter names but that is absent from `main` (PR unmerged) → `BACKUP-NOT-MERGED` (ℹ️ if the frontmatter says `pending`; ⚠️ if it says `live`).
- `gh secret list --repo ZeOoba/ora-pm` — the NAME `ORA_PM_CRON_SECRET` must be listed (names only; never read or print a value). Absent → `BACKUP-SECRET-MISSING` (⚠️): both workflows exit 1 at their first step, so neither backup can ever fire. This is exactly how `monthly-billing-backup.yml` sat merged-but-dormant from 2026-09-03 while its task's frontmatter said `live`.
- `gh run list --repo ZeOoba/ora-pm --workflow=<file> --limit 3` for each. Expected cadence: `delinquency-backup.yml` daily — no run in the last 36h is `BACKUP-STALE` (⚠️); `monthly-billing-backup.yml` fires only on the 1st — judge staleness against the most recent 1st (after 18:00 UTC), never against a 36h window, and zero runs before its first-ever 1st is expected, not a miss.
- Any `failure` conclusion on the most recent run **that ran at least one step** → `BACKUP-FAILED` (⚠️, money-moving: include it in Step 4's alert even if every fleet task is green). A ZERO-step failure is not `BACKUP-FAILED`: the backup could not even start, which is worse — classify it per the capacity paragraph below and name these backups as affected. Read the run's error annotation (`gh run view <id> --repo ZeOoba/ora-pm`) for the one-line cause; the backup scripts deliberately withhold response bodies (tenant data), so do not go looking for them.
- Cross-check each task's `offhost-backup:` frontmatter line (`~\.claude\scheduled-tasks\<id>\SKILL.md`) against what you found: frontmatter says `live` but you found SECRET-MISSING, NOT-MERGED, or zero successful runs → `BACKUP-DECLARATION-FALSE` (⚠️). Report it; never edit the frontmatter from this skill.

**GitHub Actions capacity — billing / spending-limit block (added v1.13, 2026-09-28; account-wide, report-only).** GitHub refuses to *start* jobs when the account's payment method has failed or its spending limit is reached. Nothing above can see this: the run shows `failure`, but no step ran and no log exists, so it reads as an ordinary red build. On 2026-09-28 every PR and `main` in `ZeOoba/oxford-command-center` went red this way (`gate` and `refute-required` both "failed" without running a step). It is worse than red CI: the `ora-cowork-watchdog` crons above **cannot run** (the last link of the dead-man chain goes dark with no alert), and neither can the `ora-pm` money-moving off-host backups. **Never report a billing-blocked watchdog as "the watchdog itself is broken", nor a blocked backup as `BACKUP-FAILED`.** Detection, read-only (a Code-surface session runs it if `gh` is unavailable, same rule as above):

```bash
# 1. newest runs per repo
gh run list --repo ZeOoba/<repo> --limit 5 --json databaseId,conclusion,createdAt,headBranch
# 2. a billing block = a failed run whose jobs have ZERO steps
gh run view <runId> --repo ZeOoba/<repo> --json jobs --jq '[.jobs[] | select((.steps|length)==0) | .databaseId]'
# 3. confirm the cause from the job's check-run annotation (job databaseId == check-run id)
gh api repos/ZeOoba/<repo>/check-runs/<jobId>/annotations --jq '.[].message'
```

Match the annotation against `/spending limit|payments have failed|Billing & plans/i`. Check `ZeOoba/oxford-command-center`, `ZeOoba/ora-pm`, `ZeOoba/ora-cowork-watchdog`, plus any repo with a push in the last 7 days (`gh repo list ZeOoba --limit 100 --json name,pushedAt`); that list is a baseline, never a filter. The block is account-level, so one confirmed hit means every repo is blocked; still list where you saw it. Classify:
- **`ACTIONS-BILLING-BLOCKED` (❌):** a zero-step failed job **and** a matching annotation. Never diagnose billing from "red" alone.
- **`ACTIONS-NO-START` (⚠️):** a zero-step failed job with an absent or different annotation. Quote the annotation verbatim (runner outage, org policy, …); do not guess billing.
- A failed run **with** steps is an ordinary CI failure, out of scope here (the watchdog and `ora-pm` bullets above handle their own).

Optional early warning, best effort: `gh api users/ZeOoba/settings/billing/actions`. **[UNVERIFIED endpoint; needs a billing-scoped token — confirm on first use.]** A 403/404 is expected in some sessions: write "quota readout unavailable", not a finding. If it answers: ⚠️ at ≥80% of included minutes, ❌ at 100%. The annotation check is the reliable signal; the readout is advisory only.

Report as **one fleet-level line** in the off-fleet subsection, not per PR/branch/run: `Actions: BILLING-BLOCKED since <createdAt of the earliest consecutive zero-step failure> (seen on N repos; latest <run url>). ora-pm backups and the ora-cowork-watchdog crons cannot fire. Gabriel-only fix: GitHub → Settings → Billing & plans.` Step 4 then applies: ❌ goes through the same alert path (email to ggoldberg@oxfordra.net only; subject `⚠️ GitHub Actions blocked — billing / spending limit`; ask before sending). **De-dupe:** if the previous status page already reports the same block, annotate "day N" in Notion and do NOT re-email. Never re-run failed jobs, touch billing, or open any write control; this step only reports. *Known positive for validating the step:* run `36366317389` on `ZeOoba/oxford-command-center` (head `88e35ea`, 2026-09-28): both jobs have zero steps, and job `108753343525` carries the annotation "The job was not started because recent account payments have failed or your spending limit needs to be increased…".

**County sales — weekly GitHub job (v1.20, 2026-12-14; replaces the Notion Worker check of v1.14; report-only).** Notion Workers now need a Business plan, so the hosted Worker stopped on 2026-11-29. The same engine runs as `weekly.yml` in `ZeOoba/ora-county-sales-monitor` (cron `17 3 * * 1` UTC, Sunday night ET) and writes two ordinary Notion databases. **Read-only: never dispatch the workflow, change its variables, or write to either database. Never register a task for this.** The old "(Worker)" databases are a frozen archive: never read them here, and their age is never a finding.

1. **The run itself:** `gh workflow list --repo ZeOoba/ora-county-sales-monitor --all --json path,state`, `gh variable list --repo ZeOoba/ora-county-sales-monitor`, and `gh run list --repo ZeOoba/ora-county-sales-monitor --workflow=weekly.yml --event schedule --limit 2 --json databaseId,status,conclusion,createdAt`.
   - **`JOB-DISABLED` (❌):** the workflow state is not `active`. GitHub switches off schedules in a public repo after 60 days without activity; the job re-enables itself each run, but GitHub does not document that this resets the clock.
   - **`JOB-PAUSED` (ℹ️):** `WEEKLY_ENABLED` is not `true`. That is the deliberate off switch. Say so and skip `JOB-MISSED` and `JOB-STALE`.
   - **`JOB-MISSED` (❌, from Mon 2026-12-21 on):** no scheduled run has `createdAt` at or after the most recent Monday 03:17 UTC. GitHub starts scheduled runs late, sometimes by hours, and can drop one, so raise this only once 6 hours have passed since the slot. If `JOB-DISABLED` also fires, report the two as one incident. Do not wait for `JOB-STALE`: the data still looks a week fresh.
   - **`JOB-FAILED` (❌):** the newest scheduled run has `status` `completed` and a conclusion other than `success` (`failure`, `cancelled`, `timed_out`), with at least one step run. A run still in progress is ℹ️; `skipped` (recorded while the job is paused) is not a failure. Quote its `<County>: ERROR` or `stopped:` lines from `gh run view <id> --log` (the log is public and holds counts and statuses only). A zero-step failure is an Actions capacity block: classify it per the capacity paragraph above.
   - First scheduled run: Mon 2026-12-21 03:17 UTC. No scheduled run before then is not a finding; the 2026-12-14 runs were manual.
2. **The data**, via the Notion MCP (`notion-query-data-sources`). Sources of record: Comps `collection://4366ecd8-9e59-81a5-87ab-000bfdf2feee`, Coverage `collection://4366ecd8-9e59-81fa-9497-000b6a63815b`. If either id no longer resolves, report `COUNTY-DB-UNREADABLE` (⚠️) and stop this check; do not search for a replacement. A usage-limit error is `[unverifiable]`, not a finding: report part 1 and say so.

```sql
-- 1. newest two runs, 15 Coverage rows each
SELECT "County","Status","date:Run Date:start" AS run_date,"date:Window Start:start" AS win_start,
       "date:Newest Sale Date:start" AS newest_sale,"Transactions","Notes"
FROM "collection://4366ecd8-9e59-81fa-9497-000b6a63815b"
ORDER BY run_date DESC, "County" LIMIT 30;

-- 2. comps freshness: rows per county by Last Synced and Sale Date range
SELECT "County","date:Last Synced:start" AS last_synced,COUNT(*) AS n,
       MIN("date:Sale Date:start") AS min_sale,MAX("date:Sale Date:start") AS max_sale
FROM "collection://4366ecd8-9e59-81a5-87ab-000bfdf2feee"
GROUP BY "County","date:Last Synced:start" ORDER BY "County",last_synced;
```

Judge each county at the newest `Run Date` (a UTC date, so a Sunday night run carries Monday's). Skip the four `NO PUBLIC SALE PRICE` counties.

- **`JOB-STALE` (❌):** the newest `Run Date` is more than 9 days before today. Every reader is silently on old data. Report it once, together with any `JOB-*` finding that explains it.
- **`COVERAGE-ERROR` (❌):** Status `ERROR`. Quote `Notes` verbatim. **`COVERAGE-WARN` (⚠️):** Status `WARN`. Quote `Notes`: the comps may have been saved (late Indiana filings, a weak Baltimore owner match, Hamilton footprint lookups that failed) or not. Notes starting `Degraded pull: no comps saved` on two runs in a row for the same county is ❌. Do not also raise `COMPS-LAG` for a county at WARN.
- **`SOURCE-UNAVAILABLE` (⚠️, any county):** the job stopped writing this status on 2026-12-22; a dead source is now `ERROR` and fails the run. Polk IA shows it at Run Date 2026-12-21 and earlier, which was expected then. On any later Run Date it means an old version of the job ran.
- **Polk IA is `OK` without prices:** since 2026-12-22 it reports recorded transfers from the county GIS, so blank prices, `NONARMS` on every new row and no median are normal. Its priced comps saved from the retired export (newest sale 2026-07-24) no longer sync; that alone stays under the `COMPS-LAG` floor.
- **`COMPS-LAG` (⚠️):** Status is `OK` and the county has at least 5 in-window comps, but at least 50% of those (`Sale Date` >= `Window Start`) have `Last Synced` earlier than `Run Date` minus 2 days. Report `N of M in-window comps last synced <date> vs Coverage Run Date <date>`. The job marks a county ERROR when its saves fail, so this should not happen: treat it as a defect in the job, not a blip. The 50% floor is deliberate: a few rows stop updating when a sale leaves the window or a deed regroups, never half a county.
- **`COUNTY-EMPTY` (⚠️):** Status `OK` with `Transactions` 0 or null. Not for Hendricks IN, Johnson IN or Hancock IN, where filers usually withhold the price and 0 is normal.

**Never flag as failures (source behaviour):** Baltimore `Newest Sale Date` 4+ months behind, Cook about 1 to 3 months behind with large back-filled batches, and `LATE-POSTED` counts.

Report one roll-up line plus one line per county with a finding, e.g. `County sales job: run 2026-12-28 success · 11 counties OK`. Step 4 routing: ❌ goes through the normal alert path; ⚠️ is Notion-report-only. **De-dupe:** if the previous status page already carries the same finding for the same county, annotate `day N` and do not re-email.

*Known good for validating the step (read 2026-12-14):* 15 Coverage rows at Run Date 2026-12-14, Polk `SOURCE UNAVAILABLE`, 10 counties `OK`; 1,043 comps, 871 last synced 2026-12-14. From Run Date 2026-12-28 expect Polk `OK` with roughly 90 transactions (dry-run 2026-12-22: 89).

Report both substrates in the same Notion status page as Step 3, under their own subsection — do not fold their results into the fleet task-status table, since they aren't fleet tasks and a reader needs to know which substrate a row came from.

### Step 1.8 — `ora-pm-daily-crons` script outcome from `cron.log` (added v1.17, 2026-11-05, read-only)

The scheduler's run status is not evidence for this task. `list_task_runs` "succeeded" means only that the session ended. The 2026-10-13, 10-19, 10-26 and 11-02 runs all read "succeeded" while both endpoints returned HTTP 500 (Supabase project auto-paused 2026-10-12). The script's own CRON FAILURE email depends on Outlook COM, which can fail too. So judge the run by `C:\Users\Owner\ora-pm-cron\cron.log`, which the pinger writes before it tries to send anything.

**Never re-run the task and never call its endpoints to "check".** `delinquency-check` posts late fees and `critical-dates-alerts` marks alerts sent. This step reads one file.

1. Take `lastRunAt` for `ora-pm-daily-crons` from the live registry (Step 1's enumeration). No `lastRunAt`, or the task is absent → `PM-CRONS-UNVERIFIABLE` (⚠️); stop this step.
2. Run `python <this skill's dir>/scripts/pm_crons_log_check.py --last-run-at <lastRunAt>`. Judge by the printed JSON `verdict`, never by the exit code alone: a crash also exits non-zero. No parseable JSON → `PM-CRONS-UNVERIFIABLE` (⚠️), with stderr's last line. If the script is not in the loaded skill, apply the rule below by hand and mark the row `[manual]`.
3. The rule. Window = `lastRunAt` − 2 min to now. FAIL if the window holds any of:
   - a `ping-crons  RUN FAILED:` line (`RUN-FAILED`);
   - an endpoint result line `<ts>  <endpoint>  ->  ERROR ...` or `->  HTTP <non-2xx>` (`ENDPOINT-ERROR`);
   - no `->` result line at all for `critical-dates-alerts` or `delinquency-check` (`ENDPOINT-MISSING`). `SEND OK`/`SEND SUPPRESSED` lines are not results. Before `lastRunAt` + 60 min this is `PENDING` (ℹ️, the run may still be in flight), not a failure.

   Log timestamps carry mixed offsets (`-04:00`, `-05:00`, `+02:00`); compare in UTC.

Classify and report one row in the off-fleet subsection:
- **`PM-CRONS-RUN-FAILED` (❌):** verdict FAIL. Quote, verbatim: each finding's kind and endpoint with its status, every `cf_error=` note (e.g. `cf_error=1016 (Supabase project likely PAUSED: ...)`), and the `failure-alert=` token (`SEND OK`, `SEND FAILED exit=n`, or the `<absent ...>` marker). `failure_alert: null` means the log has no RUN FAILED line (the pre-2026-11-05 script never wrote one); say so, since then no CRON FAILURE email was attempted. `later_clean_pass: true` means a full clean pass followed in the same window: note it, the row stays ❌. Goes to Step 4's alert whatever the fleet status says.
- **`PM-CRONS-LOG-UNREADABLE` (⚠️):** verdict UNREADABLE. Never report the run clean.
- **`PENDING` (ℹ️)** and **OK (✅):** one line, with `lastRunAt`.
- If `lastRunAt` is the same run the previous status page already judged (the task missed its slot since), mark the row `carried forward` and keep its severity; Step 1's lateness check owns the missed slot.

*Known positives (real `cron.log`, 2026-11-05):* runs started 2026-10-13T14:11Z, 10-19T13:49Z, 10-26T15:00Z and 11-02T15:01Z each FAIL with two `ENDPOINT-ERROR 500` and `failure_alert: null`. *Known negative:* 2026-10-05T14:21Z is OK. Tests: `tests/test_pm_crons_log_check.py` (repo-only).

### Step 1.85 — main.log clock offset (added v1.18, 2026-12-11, read-only, ℹ️/⚠️ only)

On 2026-12-11 the desktop app wrote `main.log` one hour behind local time, and three real Save-skill installs read MOVED-ONLY by exactly 3600 s. `tools/reimport_correlate.py` now calibrates each log's offset from the file's mtime, which also hides it. This step surfaces it so a clock change is seen, not silently absorbed.

Run `python <this skill's dir>/scripts/main_log_offset_check.py`. It reads both logs (`AppData\Local\Claude\Logs\main.log`, `AppData\Roaming\Claude\logs\main.log`) and prints JSON. Judge by `verdict`, never the exit code alone. No parseable JSON → `LOG-OFFSET-UNVERIFIABLE` (ℹ️) with stderr's last line. One row in the off-fleet subsection:
- **`LOG-OFFSET` (⚠️):** quote each log's path and `offset_hours`. It is not a failure and does not trigger the Step 4 email: reimport verification corrects for it. Flag it so Gabriel knows the app's log clock differs from local time.
- **`LOG-OFFSET-UNCALIBRATED` (ℹ️):** the log was idle too long to measure (gap not a whole quarter-hour); quote `gap_seconds`.
- **`LOG-OFFSET-UNREADABLE` (ℹ️):** neither log readable (expected from a sandbox with no host mount).
- **OK (✅):** one line, naming any log that was UNREADABLE (an OK verdict can rest on one dormant log).

Tests: `tests/test_main_log_offset_check.py` (one test is repo-only and keeps the rule identical to `reimport_correlate._log_offset`).

### Step 1.9 — Cross-repo feed status (added v1.21, 2026-12-18, read-only)

Importers in `oxford-command-center` write one small JSON file per cross-repo feed under `C:\Users\Owner\.ora-private\status\` (schema `ora.feed-status/1`; fields `feed`, `repo`, `contract_version`, `last_success`, `as_of`, `rows`, `stale_after_days`, `errors`). The files hold counts and short codes only. This step reads them. It never writes, edits or deletes a file, and never runs an importer.

**Expected feeds come from the links list, not from memory.** Read `C:\Users\Owner\.ora-private\cross-repo\links.json` (schema `ora.cross-repo-links/1`). Each link has a `state` and a `feed` name (null = checked in CI, so skip it here). Then enumerate the status directory and compare the two:

- `live` link with no status file, including when the whole status directory is missing: `FEED-MISSING` (⚠️), one row per live link. A live link that says nothing is a failure, never an expected gap.
- `pending` link with no file: `NO-FEED (pending)` (ℹ️), quoting its `next_step` when the list is readable. It is built but not switched on.
- `off` link: no row, whether or not an old file remains.
- A file for a feed not in the list is judged like any other, never skipped, and gets ℹ️ `FEED-UNLISTED`.
- `links.json` missing, not valid JSON, on another schema, with no links, or with a link whose `state` is not `live`, `pending` or `off`: `LINKS-UNREADABLE` (⚠️). Fall back to expecting `recorded-sales` as live and `pm-export` as pending, and treat those two as the list.

If this surface cannot read `C:\Users\Owner\.ora-private\` at all (Cowork sandbox), record one ℹ️ `FEEDS-NOT-READABLE (<surface>)` line and move on; never infer feed state. A missing `status` folder inside a readable `.ora-private` is not this case: apply the rules above.

Judge each file from its contents, never from the file's modified time. Take `age_days` as today (ET) minus the calendar date of `last_success`:

| Flag | Condition | Severity |
|---|---|---|
| `FEED-UNREADABLE` | not valid JSON, or `schema` is not `ora.feed-status/1` | ⚠️ |
| `FEED-NO-SUCCESS` | `last_success` is null (the importer has only ever failed) | ⚠️ |
| `FEED-STALE` | `age_days` is greater than the file's own `stale_after_days` | ⚠️ |
| `FEED-ERRORS` | `errors` is non-empty (quote each code verbatim; they are counts and codes, never names) | ⚠️ |
| `STALE-DATA` | `as_of` is more than 45 days before today (same threshold as the daily brief; for `recorded-sales` it means the monitor itself has not run) | ⚠️, appended to the row |
| fresh | none of the above | ✅ |

`recorded-sales` `as_of` is the county-sales monitor's newest Coverage Run Date (the import run date only when the pull carried no Coverage row), not the newest sale. The county-sales job check in Step 1.75 owns the source side: when it already reports a `JOB-*`, `COVERAGE-*` or `COUNTY-*` finding, put the `recorded-sales` row under the same incident instead of raising a second one. Exception: `FEED-MISSING` always keeps its own row, because a missing file is an importer fault.

Report every row in the off-fleet subsection, ⚠️ first, each with its icon and flag code, e.g. `⚠️ recorded-sales FEED-MISSING (live link, no status file) · ✅ example-feed fresh (as of 2026-12-21, 100 rows) · ℹ️ pm-export NO-FEED (pending)`. A feed with several flags gets one row listing them all. This step is report-only: ⚠️ rows go to the Notion status page and never trigger the Step 4 alert email on their own. Never call an import script or edit `~/.ora-private/`.

### Step 2 — Search Notion for evidence of execution

For each task that was scheduled to run in the check window:

- Use the Notion MCP to search for the expected output page
- Search by: task name as keyword, date created = today or yesterday
- Check that the page exists AND has a timestamp within the expected window
- Flag any task that should have produced output but has no matching page — **unless Step 2a turns the missing page into an EMAIL-ONLY advisory**

### Step 2a — Notion publishing degraded → email-only (added v1.11, 2026-09-13)

Apply this before flagging any missing output page in Step 2. Motivating state: since 2026-09-08 every `notion-create-pages` call has failed on the workspace free-block quota (OI-281/OI-288). Producers such as `ora-am-brief`, `ora-doctrine-integrity-guard` and this skill itself fall back to email. Without this step, Step 2 flags every one of them as missed every day, and the flags drown out a producer that really did fail.

> **NOTION-PUBLISH-DEGRADED → EMAIL-ONLY RULE (shared text, byte-identical in every consuming health check; OI-281 / OI-288).**
> State file, the single source of truth: `C:\Users\Owner\.claude\maintenance\_state\notion-publish-degraded.json`.
> 1. **Read the state file before judging any missing Notion output page.** Fail safe: if the file is missing or unreadable, is not valid JSON, or `active` is anything other than JSON `true`, this rule does not apply. Judge the missing page exactly as the rest of this file already says.
> 2. **Downgrade only.** This rule only ever softens a missing-page finding that the surrounding checks already raise without it. It never introduces a FAIL, STALE or [ACTION] that would exist only because the flag is active. The one deliberate exception is the flag-age review line in item 6.
> 3. **Delivery proof, not run proof.** When `active` is `true` and the producer is in `producers[]` (match `task_id`, and `notion_output` when a task has several entries), a missing Notion output page counts as delivered only if ONE `[OK] Sent` line in `C:\Users\Owner\.claude\scheduled-tasks\_shared\send-log.txt` satisfies all four conditions:
>    - its normalized subject matches `fallback_email_subject_pattern` (normalization, placeholders and undated subjects per the file's `matching` block);
>    - its normalized subject does NOT match `must_not_match`;
>    - its `bytes=` value is at least `min_bytes`;
>    - its send date is the expected date. Convert the logged ISO offset to ET first: the log carries `-04:00` and `+02:00` lines.
>
>    Outlook Sent Items may corroborate a line but never substitutes for one. The send-log is the only source that records body size.
>    - **All four hold** → report `EMAIL-ONLY (Notion degraded, OI-288) — <task_id>: <notion_output> for <date> delivered by email "<matched subject>" (<bytes> bytes)` as an Advisory row. It does NOT count toward FAIL/N, does NOT flip any subject to [ACTION], and does NOT enter any FAIL-aging ladder.
>    - **Pattern matches, but the line hits `must_not_match` or has `bytes` below `min_bytes`** → report `fallback notice without report body — <task_id>: "<subject>" (<bytes> bytes, min_bytes <min_bytes>)` and escalate the missing page exactly as before.
>    - **No matching line, or the pattern is `null`** → the producer did not deliver. Escalate exactly as before.
>    - **Could not look** (send-log unreadable) → escalate exactly as before. Never assume the email exists.
> 4. **Never cite "search-index lag"** as the cause of a missing page while `active` is `true`. The cause is the block quota. Say so.
> 5. **Never edit or clear the state file from a health check.** Clearing is a human or interactive-session action, per its `clear_when`.
> 6. **Flag-age review line.** On every run while `active` is `true`, emit the Advisory row `notion-publish-degraded flag active <N> days (since <since>, review_by <review_by>)`. N is today minus `since` in ET calendar days. Once today (ET) is later than `review_by`, emit the same line as a FAIL-level finding instead: it counts toward FAIL/N and flips the subject to [ACTION], so a human must re-confirm or clear the flag. A missing or unparseable `review_by` counts as passed. The flag-age line is excluded from FAIL-aging tracking, like the EMAIL-ONLY row: no FAIL-aging tracker (e.g. `ora-health-guard-fail-aging-nudge`) may age it as a stale probe FAIL.

Reporting:
- List EMAIL-ONLY rows in their own `## Notion degraded — email-only deliveries` subsection of the report, each with its matched subject and byte count. They are ✅-equivalent for the Summary count and never ⚠️/❌, and they never trigger an alert email.
- A `fallback notice without report body` row, a roster producer with a `null` pattern, or one with no qualifying line is flagged ⚠️ exactly as before.
- The flag-age review line (item 6) is an ℹ️ row while today ≤ `review_by`. Once today > `review_by` it becomes ⚠️ and is included in the alert email.
- The state file's `dark_producers` list names the tasks whose healthy path is Notion-only. Quote that list once in the report; do not re-derive it.

### Step 3 — Post status report to Notion Operations Hub

**Self-create check while `notion-publish-degraded.json` has `active: true`:** try the create anyway, once, with the usual retry. If it succeeds and verifies, add `Notion create succeeded — notion-publish-degraded.json may be clearable` to the report as an Advisory row. Never edit or clear the flag (Step 2a rule item 5). If it fails, deliver the same full report through the scheduled task's own publication-failed email path. A bare notice would itself be rejected by rule item 3.

Create or update a "Automation Health — \[Today's Date\]" page in the Notion Operations Hub with this format:

```
# Automation Health Check — [DATE] [TIME]

## Summary
[X of Y tasks verified ✅ | Z tasks flagged ⚠️/❌]

## Task Status
✅ [Task Name] — Last run: [timestamp] — Output: [page title/link]
⚠️ [Task Name] — MISSED: Expected [date/time], no output found
❌ [Task Name] — ERROR: [description of what went wrong]

## Actions Taken
[Any auto-remediation steps or notifications sent]
```

### Step 3.5 — Correlate against a known machine-offline window before alerting per-task

Incident (2026-07-10): the machine was offline ~10:15–11:00 ET. Two hourly `deploy-mirror.ps1`
runs each fired their own "Mirror deploy FAILED" email (queued in Outlook, both delivered at
11:07 when connectivity returned), and this task then added a THIRD, separate ALARM addendum
at 11:13 for the same incident — three alerts for one transient outage. `deploy-mirror.ps1` /
`lib\deploy-alert.ps1` now self-suppresses repeat "git fetch/pull failed" alerts into one
digest on its own (see that repo's `reference_command_center_mirror_deploy_gap.md`), but this
task runs independently and can't see that state file — so apply the same judgment here:

- Before drafting a per-task alert, check whether the missed/failed task(s) share a single
  root-cause signature: a gap in Windows Task Scheduler history across MULTIPLE unrelated
  tasks in the same window, a LAMS fleet catch-up firing, or a task's own output/log citing
  `git fetch`/`git pull`/"network unreachable"/"could not resolve host". That pattern means
  **the machine was offline**, not that N different automations independently broke.
- If that pattern holds AND the affected task(s) show evidence of self-recovery (a successful
  run after the gap closes), do NOT draft a separate Gabriel alert for each one — note it once
  in the Notion status report as a single "machine offline HH:MM–HH:MM ET, N tasks affected,
  all self-recovered" line, and skip Step 4 for those tasks entirely.
- If a task in that same window did NOT show evidence of recovery once the outage window
  closed, still alert individually for that task — the correlation covers the transient
  blip, not a genuine independent failure that happens to overlap it.
- This correlation NEVER applies to a GATE CHECK FAILED / CRITICAL confidential-exposure
  signature — that alert class stays loud and per-incident regardless of what else is
  happening on the machine.

### Step 4 — Alert Gabriel on any failures

If any task shows ⚠️ or ❌ (and Step 3.5 didn't already fold it into a single offline-window note, and Step 2a didn't make it an EMAIL-ONLY advisory):

1. Draft a notification email to [ggoldberg@oxfordra.net](mailto:ggoldberg@oxfordra.net) ONLY (no cc — routing canon 2026-06-10; the cc-Eric exception applies solely to the ora-am-brief Daily Brief). Send path when running unattended: Outlook COM via `C:\Users\Owner\.claude\scheduled-tasks\_shared\send-via-outlook.ps1` — the SOLE send path. Include:
   - Subject: "⚠️ Cowork Automation Alert — \[Task Name\] missed \[date\]"
   - Body: task name, scheduled time, what output was expected, what was found instead, suggested remediation steps
2. Present the draft to Gabriel for review before sending (ALWAYS ask before sending emails)

---

## REMEDIATION GUIDANCE (illustrative, NOT authoritative — map to whichever live task actually missed)

**`ora-ar-export-freshness-nudge` / any QB-dependent task missed:** Likely the QB Desktop export (Reports → P&L by Class and Cash Flow Statement) was not completed and uploaded to the SharePoint QB Exports folder for the 1st/15th cycle. QuickBooks Desktop-only per standing tool hierarchy — no MCP auto-export exists; Composio retired 2026-06-11, never suggest re-auth.

**`ora-lease-expiration-brief` missed:** Run manually by saying "Check lease expirations in the next 90 days" (invokes `lease-renewal-pipeline`).

**`ora-om-intake-ocr` / `ora-owner-outreach-queue-refresh` / any Notion-writing task missed:** Check Notion MCP connectivity first (`net::ERR_FAILED`-class outages have occurred before); re-run manually once connectivity is confirmed.

**`ora-dashboard-refresh`** is not a live scheduled task (its `oxford-perfection` project root no longer exists, retired per the 2026-08-05 OI-025 sweep) — if you're troubleshooting Command Center dashboard/mirror freshness instead, that's the native Windows Scheduled Task `deploy-mirror.ps1`, monitored by the live `ora-command-center-mirror-drift-check`; check Cloudflare Pages deploy status for `ora-command-center.pages.dev` and confirm the confidentiality filter (strips confidential-deal references) didn't hard-fail the build.

**Any task missed due to desktop being closed:** Both fleets (CC/MCP and LAMS/Cowork) fire only while the Desktop app is open. If this pattern recurs, flag it to Gabriel — the dead-man chain (`ora-cowork-heartbeat` → Notion → GitHub watchdog) covers extended outages, but routine desktop uptime is the fix.

**`ACTIONS-BILLING-BLOCKED`:** Local `npm run gate` stays authoritative for commits, but CI checks (`gate`, `refute-required`) cannot turn green and any PR that requires them stays unmergeable; the `ora-pm` off-host backups and the `ora-cowork-watchdog` crons are dark until it clears. After Gabriel fixes Billing & plans, re-run each affected PR's failed jobs (`gh run rerun <runId> --failed`), oldest PR of a stack first. That re-run is his action, not this monitor's.

**`JOB-STALE` / `JOB-MISSED` / `JOB-FAILED` / `JOB-DISABLED` / `COVERAGE-ERROR` / `COMPS-LAG` (county-sales GitHub job):** Open the run at `https://github.com/ZeOoba/ora-county-sales-monitor/actions/workflows/weekly.yml`. One county at ERROR is usually a county server being down, and the next weekly run retries it. To retry sooner: `gh workflow run weekly.yml --repo ZeOoba/ora-county-sales-monitor -f mode=weekly` (safe to repeat; `mode=dry-run` writes nothing). `JOB-DISABLED`: `gh workflow enable weekly.yml --repo ZeOoba/ora-county-sales-monitor`. A Notion 401 means the key behind the `NOTION_TOKEN` secret was revoked. Never run `mode=migrate` again. Off switch: set the variable `WEEKLY_ENABLED` to `false`. This monitor reports only; every command here is Gabriel's action.

**`PM-CRONS-RUN-FAILED` (`ora-pm-daily-crons`):** `cf_error=1016` means the Supabase project is most likely paused: Gabriel restores it from the Supabase dashboard, and the next scheduled run delivers the critical-dates backlog. Any other status or code: read the ora-pm Pages Functions log. A `failure-alert=SEND FAILED exit=6` means the CRON FAILURE email's delivery is unknown; check Sent Items. Never trigger the task or the endpoints from here: the re-run is Gabriel's call, because `delinquency-check` posts late fees.

**General:** for any task not covered above, read its own `SKILL.md`/`SCHEDULED_TASK.md` (path returned by `list_scheduled_tasks`) for task-specific expected output and failure modes rather than guessing from this list.

---

## OUTPUT FORMAT

- Always post to Notion Operations Hub (use Notion MCP)
- Always present a summary to Gabriel in the Cowork chat
- Keep the chat summary to 5 lines or fewer — Gabriel can see details in Notion

---

## Changelog

**Retention rule:** keep the 6 most recent versions as full inline entries, each capped at ~2,000 characters. Adding a 7th compresses the oldest to a one-line pointer here and moves its full text, newest first, into a `versions/CHANGELOG-vA-vB.md` file named for the range it holds (open a new range file once the latest is closed out; repo-only, excluded from packaging), in the same edit that adds the new entry.

- **v1.24 (2026-12-24):** Tasks retired 2026-12-24 removed from the example lists. No check or threshold changed.
- **v1.23 (2026-12-22, Gabriel-directed, silent-link warning):** Step 1.9 takes its expected feeds from `~/.ora-private/cross-repo/links.json` instead of a baseline written here. A `live` link with no status file is now ⚠️ `FEED-MISSING`; before, a missing file or folder was informational, so a merged link carried no data for days and nothing flagged it. Adds `FEED-UNLISTED` and `LINKS-UNREADABLE`. Still report-only, never an email trigger. Per the 6-entry rule, v1.17 compressed; full text in `versions/CHANGELOG-v1.13-v1.18.md`. No threshold, scored or governor constant changed.
- **v1.22 (2026-12-22, Gabriel-directed):** Polk IA has a source again (recorded transfers, no prices), so `SOURCE-UNAVAILABLE` is no longer expected there: the job has stopped writing that status and reports any dead source as `ERROR`. Per the 6-entry rule, v1.16 compressed; full text in `versions/CHANGELOG-v1.13-v1.18.md`. No threshold, scored or governor constant changed.
- **v1.21 (2026-12-18, Gabriel-directed, cross-repo status feed item 6):** New Step 1.9 reads the per-feed status files that the `pm-export` and `recorded-sales` importers write to `~/.ora-private/status/`, report-only: `FEED-UNREADABLE`, `FEED-NO-SUCCESS`, `FEED-STALE`, `FEED-ERRORS`, `STALE-DATA`; a baseline feed with no file is ℹ️ `NO-FEED`. Never an email trigger, never writes. Per the 6-entry rule, v1.15 compressed; full text in `versions/CHANGELOG-v1.13-v1.18.md`. No scored or governor constant changed.
- **v1.20 (2026-12-14, Gabriel-directed):** The off-fleet county-sales check now reads the weekly GitHub job in `ZeOoba/ora-county-sales-monitor` and its two new Notion databases, instead of the Notion Worker, which stopped on 2026-11-29 when Workers became a Business-plan feature. New findings `JOB-DISABLED`, `JOB-PAUSED`, `JOB-MISSED`, `JOB-FAILED`, `JOB-STALE` (was `WORKER-STALE`), `SOURCE-UNAVAILABLE` (Polk, expected) and `COUNTY-DB-UNREADABLE` (was `WORKER-DB-UNREADABLE`); all ten working counties are judged, not three. The old databases are a frozen archive and are no longer read. v1.14 compressed under the retention rule. No threshold, scored or governor constant changed.
- **v1.19 (2026-12-13, Gabriel-directed):** New Step 1.65 checks that enabled recurring cloud scheduled tasks actually fired (`CLOUD-RUN-MISSED`, `CLOUD-RUN-FAILED`) from the same `list_triggers` call as Step 1.6, and adds an output-evidence check for the new `ORA Portfolio Monitor weekly refresh` (newest dashboard history row within 8 days, else `CLOUD-RUN-NO-OUTPUT`). Before this, cloud tasks were audited only for connector scope, so a missed cloud run went unreported. Read-only. Landed from the runtime cache (capture #388); v1.13 compressed under the retention rule.
- **v1.18 (2026-12-11):** New Step 1.85 reports the desktop app's `main.log` clock offset from `scripts/main_log_offset_check.py` (read-only, same calibration rule as `tools/reimport_correlate.py`): a non-zero offset is ⚠️ `LOG-OFFSET`, an idle log ℹ️ `LOG-OFFSET-UNCALIBRATED`. Never an email trigger. On 2026-12-11 the Local log read +1.0 h. Retention: v1.12 compressed to `versions/CHANGELOG-v1.9-v1.12.md`.
- **v1.17 (2026-11-05):** New Step 1.8 judges the latest `ora-pm-daily-crons` run from `C:\Users\Owner\ora-pm-cron\cron.log`, read-only: a `RUN FAILED:` line, an endpoint `ERROR`/non-2xx line, or no result line for either endpoint in the run's window → `PM-CRONS-RUN-FAILED` (❌), with `cf_error=` and `failure-alert=` carried verbatim. Full text: `versions/CHANGELOG-v1.13-v1.18.md`.
- **v1.16 (2026-11-05):** The description names the task instead of a schedule (wording only). Full text: `versions/CHANGELOG-v1.13-v1.18.md`.
- **v1.15 (2026-10-30, Gabriel-directed, Cowork optimization research):** New Step 1.6 audits cloud scheduled tasks' connector scope and local dependencies. Full text: `versions/CHANGELOG-v1.13-v1.18.md`.
- **v1.14 (2026-10-15, Gabriel-directed):** Step 1.75 gains the Notion Workers check for `county-sales-monitor` (replaced in v1.20). Full text: `versions/CHANGELOG-v1.13-v1.18.md`.
- **v1.13 (2026-09-28, Gabriel-directed):** Step 1.75 gains the GitHub Actions capacity paragraph. Full text: `versions/CHANGELOG-v1.13-v1.18.md`.
- **v1.12 (2026-09-13, Fable re-review follow-up):** Step 2a flag-age line excluded from FAIL-aging tracking. Full text: `versions/CHANGELOG-v1.9-v1.12.md`.
- **v1.11 (2026-09-13, OI-281/OI-288):** New Step 2a, the Notion-publishing-degraded → email-only rule. Full text: `versions/CHANGELOG-v1.9-v1.12.md`.
- **v1.10 (2026-09-12, `open-items-tracker.md#OI-229`):** Step 1.75's GitHub Actions leg covers the two money-moving `ZeOoba/ora-pm` off-host backups. Full text: `versions/CHANGELOG-v1.9-v1.12.md`.
- **v1.9 (2026-09-03):** Step 1.75's Windows Task Scheduler roster moved to a machine-readable block in `memory/tech.md` §3h. Full text: `versions/CHANGELOG-v1.9-v1.12.md`.
- **v1.8 (2026-08-28):** Added Step 1.25, the one-time tickler lifecycle check. Full text: `versions/CHANGELOG-v1.2-v1.8.md`.
- **v1.7 (2026-08-24, Gabriel-directed):** Step 1.75's Windows Task Scheduler leg enumerates `ORA*` tasks instead of reciting a hardcoded roster. Full text: `versions/CHANGELOG-v1.2-v1.8.md`.
- **v1.6 (2026-08-21, `open-items-tracker.md#OI-197` fix (b)):** Added Step 1.75, a read-only enumeration of the off-fleet Windows Task Scheduler and GitHub Actions substrates. Full text: `versions/CHANGELOG-v1.2-v1.8.md`.
- **v1.5 (2026-08-15):** `ora-dashboard-refresh` found stale in two places (ora-skill-text-audit coverage-gap-1 investigation). Full text: `versions/CHANGELOG-v1.2-v1.8.md`.
- **v1.4 (2026-07-12):** Added the Step 1.5 model-currency check (both fleets). Full text: `versions/CHANGELOG-v1.2-v1.8.md`.
- **v1.3 (2026-07-10):** Added Step 3.5, machine-offline correlation. Full text: `versions/CHANGELOG-v1.2-v1.8.md`.
- **v1.2 (2026-07-08):** Replaced the v1.1 hardcoded legacy task table with a dated live-pull snapshot. Full text: `versions/CHANGELOG-v1.2-v1.8.md`.
