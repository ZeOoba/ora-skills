---
name: lease-renewal-pipeline
description: "Use to flag upcoming ORA lease expirations and run the renewal cycle. Triggers: renewal pipeline, which leases are expiring, expiring this quarter, renewal tracking. Letters are drafted via document-assembly; tenant risk scoring is tenant-intelligence."
user-invocable: true
allowed-tools: Agent Read Glob Grep Write Bash WebSearch WebFetch mcp__c5f4869f-7d3a-4472-a66a-8e61315feb51__notion-search mcp__c5f4869f-7d3a-4472-a66a-8e61315feb51__notion-fetch mcp__c5f4869f-7d3a-4472-a66a-8e61315feb51__notion-query-data-sources mcp__a3e380ce-2ea9-4b42-92d9-37c588a4b760__search_crm_objects mcp__c0ea3c01-b8f1-4371-aa06-08a1449f59fc__outlook_email_search
---

# Lease Renewal Pipeline (v1.5.2)

## BODY TRIGGERS

Full trigger and routing text moved from the frontmatter description to keep the skill listing within its size budget:

Use when the user mentions upcoming lease expirations, renewal pipeline, which leases are expiring, renewal tracking, expiring leases this quarter, or asks to check/run the lease renewal cycle. Flags upcoming lease expirations across the portfolio and routes renewal-letter drafting through document-assembly. Does not itself draft a letter or score tenant risk — see document-assembly and tenant-intelligence.

## Instructions

Review and manage upcoming lease expirations across the Oxford portfolio.

### Default behavior (no arguments)
Show all leases expiring in the next 6 months.

### With $ARGUMENTS
- A property name → filter to that property
- A timeframe (e.g., "next 90 days", "Q3 2026") → filter to that window
- A tenant name → show that tenant's lease details and renewal status

### Steps

1. **Gather lease data:**
   - **Portfolio ladder:** for a portfolio-wide view, dispatch the `renewal-desk` agent (`model: opus`). It builds the 18-month ladder from the live Master Workbook, with option deadlines and HubSpot stages. It does not check lease sources: before any offer, run the lease-source check below on every tenant it returns and mark SOURCE UNVERIFIED where it applies, offer briefs included. Use this skill for pricing and single-tenant or single-property work.
   - **In-place rent:** take it from the live ORA Master Workbook first, or its snapshot through `ora-rent-roll-snapshot` (recompute the age from `as_of` today; the stored flag is frozen at export), and show the as-of date. Never compute an offer from the Notion rent field. If Notion differs, show both and flag it; if neither workbook nor snapshot can be read, say so and hold the offer.
   - **Lease dates, options, notice periods and status:** Notion Tenant Database, queried via the **Notion MCP** (`notion-query-data-sources` for rows, `notion-search` for lookups, `notion-fetch` for the schema or one page). The former Composio query path (`NOTION_QUERY_DATABASE_WITH_FILTER` against the wrapper ID, with the prefixed-cursor workaround in `references/notion_paginator.py`, now only at `_archive/lease-renewal-pipeline_pre-notionmcp_2026-06-11/references/notion_paginator.py`) is **RETIRED 2026-06-11** — the Composio connector was removed; do not route through it. The paginator is archived under `_archive/lease-renewal-pipeline_pre-notionmcp_2026-06-11/` for history only.
   - **ID routing:** `notion-fetch` and schema introspection → **data source ID** `b12f4cfd-a995-4755-8341-6435ae8173b4` (`collection://b12f4cfd-a995-4755-8341-6435ae8173b4`). Calling `notion-fetch` on the wrapper ID returns `validation_error: "Aggregation property not found in data source"` — a misleading routing quirk, not a data problem (resolved 2026-04-27; see Database ID Map in Knowledge Base). The **database wrapper ID** `8dbbaec0-611a-4617-be07-6a77d0d0307a` remains valid only for browser URLs (`notion.so/{id}`).
   - **Full portfolio scan:** `notion-query-data-sources` on the data source URL above, paging until no cursor is returned; `notion-fetch` on it returns the schema, not rows. On a quota error use `notion-quota-fallback`. Filter on Lease Status. For small targeted lookups (single tenant or property), `notion-search` is sufficient.
   - **Active scope:** Lease Status ∈ {Active, Month-to-Month, Notice Given, Expired}. Exclude Vacant, blank-status stubs, and rows whose Tenant Name contains `⛔` or `DUPLICATE`. Also exclude rows with `Row Retired` checked.
   - **Sparse Notion fields:** take rent from the workbook or its snapshot (above), and dates, options and notice periods from the canonical executed lease. Do not fill gaps from the rent roll files in `Cowork_OS_Workspace`: they are copies, not a source of record. If neither has the field, show it as missing.
   - **Lease-source check (v1.3):** Notion dates and options can trace to a non-canonical copy. Before any renewal terms go to a letter or to Gabriel as fact, confirm the lease against the canonical executed copy using the Notion page `Lease Path Map (Master Lease Database)` (3e96ecd8-9e59-81fe-ad70-fdcd7c2ab885). Read the tenant's `Assignment / Sublet Terms (Lease)` and `Parking Terms (Lease)` source notes: if they say ARCHIVE COPY, UPLOAD COPY or unexecuted, or if there is no source note, mark that tenant's expiration, options and notice period SOURCE UNVERIFIED in the pipeline table. SharePoint search does not index the canonical folders; do not treat "not found in search" as "no lease".

2. **Build the expiration pipeline:**
   - Sort by expiration date (soonest first)
   - For each lease show: tenant, property, unit, SF, current rent, rent/SF, lease start, lease end, renewal options (if any), notice period, and source status (VERIFIED / SOURCE UNVERIFIED)

3. **Flag urgency levels:**
   - **CRITICAL** (red): expires within 60 days, no renewal signed
   - **ACTION NEEDED** (yellow): expires within 120 days, no renewal activity
   - **MONITOR** (green): expires within 180 days, renewal option exists or discussions underway

4. **For CRITICAL and ACTION NEEDED tenants:**
   - Check Outlook/HubSpot for recent communication with the tenant
   - Determine the terms to propose: new term (3-5 years), rent bump (3% annual or market adjustment), key lease terms to update
   - **Price the options with `references/renewal_economics.py`** before proposing or countering: net effective rent, PV at 8%, year-1 NOI and refinance loan capacity per scenario (the tenant's ask, any existing fixed-rate renewal option, ORA's opening and ORA's floor). Pass `--leakage` for landlord costs the lease does not recover and the current refi rate (lender quote when one exists, else 10-yr UST + 200 bps) as `--rate`. Term length usually moves loan capacity more than starting rent; a higher escalator on a lower starting rent raises NER but cuts loan sizing at signing. Before pricing term, ask what term the tenant can sign without board approval.
   - **Default renewal pricing posture (D29, Balanced):** unless Gabriel sets a different posture for that tenant, the renewal offer closes about **50% of the loss-to-lease** at renewal: offer rent = in-place rent + 0.5 × (market rent − in-place rent), with in-place rent from the workbook or its snapshot (Step 1) and market rent from executed comps cited with date (never the tenant's ask). It is **never below the walk-away floor**: the lowest rent ORA accepts for that suite, set from the economics above (the `ORA's floor` scenario: no worse than the vacancy alternative of downtime, free rent, TI and LC at market) and stated with its basis. If 50% capture lands below the floor, the offer is the floor. If in-place rent is at or above market, keep in-place rent plus the standard escalator. Show the loss-to-lease, the 50% offer, the floor and which one governs in the pipeline row and in the terms passed to `document-assembly`.
   - If the counter is a markup of the broker's RFP or proposal, route it to `termsheet-redline`.
   - **Renewal letters are standalone formal documents, not email bodies — per CLAUDE.md's Comms drafting tie-break, route drafting to the `document-assembly` skill's templates, never draft letter prose directly in this skill or hand off to `tenant-email`.** Pass `document-assembly` the tenant name, property, the proposed terms above, and the urgency tier, plus the source status so unverified dates are not stated as fact in the letter.
   - Save the resulting draft to the appropriate property folder

5. **Summary output:**
   - Total leases expiring in window
   - Occupied SF at risk
   - Revenue at risk (annual)
   - Recommended actions prioritized by urgency
   - Count of SOURCE UNVERIFIED tenants in the window

### Output Format
Markdown table for the pipeline, followed by draft renewal letters for any critical expirations.

## Changelog

- v1.5.2 (2026-12-24): Rent roll age is recomputed, not read from the stored flag. No governor constant changed.
- v1.5.1 (2026-12-22): Rows are read with `notion-query-data-sources` (added to allowed-tools); `notion-fetch` on a data source returns only the schema. In-place rent comes from the Master Workbook or its snapshot, not Notion. UPLOAD COPY and blank source notes now count as SOURCE UNVERIFIED. The portfolio ladder goes to the `renewal-desk` agent (`Agent` added to allowed-tools), and the lease-source check applies to what it returns. Rent roll copies in `Cowork_OS_Workspace` are no longer a fallback. No pricing posture, urgency tier or governor constant changed.
- v1.5 (2026-12-18): Added the default renewal pricing posture (decision D29, Balanced; Gabriel, 2026-12-18, in-turn): offer closes ~50% of loss-to-lease per renewal, never below the walk-away floor; loss-to-lease, offer, floor and governing figure shown per row. Matches the acquisition-underwriting renewal-economics convention (50% capture to market). Step 4 and the `renewal_economics.py` docstring now say the refi rate is the lender quote when one exists, else 10-yr UST + 200 bps (acquisition-underwriting v4.79, D26); no calculation changed. No scored or governor constant changed (DSCR 1.25x, LTV 65% per property, 40% aggregate).
- v1.4.1 (2026-12-13): A tenant name in the v1.3 entry removed (public repo). No procedure, check, figure or governor constant changed.
- v1.4 (2026-12-01): added `references/renewal_economics.py` (renewal scenario calculator: NER, PV, year-1 NOI, loan capacity as the lesser of LTV and DSCR sizing) with its unittest suite, a Step 4 instruction to price options with it, a routing line to the new `termsheet-redline` skill, and `Bash` in allowed-tools so the script can run. The script's 65% LTV, 1.25x DSCR, 7.25% cap and 25-year amortization defaults restate existing ORA defaults as overridable flags: NO change to scored or governor constants.
- v1.3.1 (2026-10-29): Pointed the retired `notion_paginator.py` reference at its archived location. This was a reference-path clarification only (wording; no change to procedures, scored or governor constants): NO change to scored or governor constants.
- **v1.3 (2026-09-28):** added the lease-source check to STEP 1 and a source-status column, so renewal terms drawn from Notion are not stated as fact when they trace to an archive or unexecuted copy (archive copies can differ from the canonical Master Lease Database copy). Also excludes `Row Retired` rows from scope. First live case: a tenant with a term ending 10/31/2026, whose Notion terms were read from an archive draft. No detection logic, urgency tier, cadence or handoff behavior changed.
- **v1.2 (2026-09-07):** ORA Automation Audit R23 follow-up — this skill had ZERO trigger phrases in its description, so it could never win a manual, name-based routing decision against tenant-intelligence or document-assembly; only its scheduled-task cron ever ran it. Added trigger vocabulary ("upcoming lease expirations", "renewal pipeline", "expiring leases this quarter", etc.) plus explicit deferrals for drafting (document-assembly) and risk scoring (tenant-intelligence), so it can. No detection logic, cadence, or handoff behavior changed.
- **v1.1 (2026-08-14):** Fixed a live skill-routing collision (ORA Automation Audit Revision 8, `ora-setup-audit`) — Step 4 previously drafted renewal-letter prose directly with no format specified and no reference to CLAUDE.md's ratified comms-drafting tie-break, a silent third path around `document-assembly`/`tenant-email`. Now determines terms only and hands drafting to `document-assembly`, consistent with the tie-break's "tenant-directed formal letters (renewal offers, notices) route to document-assembly" rule. No change to lease-data sourcing or urgency logic.