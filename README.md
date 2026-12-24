# ORA Skills

**The source of truth for Oxford Realty Advisors' custom Claude Code and Cowork skills.**
One folder per skill, each a `SKILL.md` (YAML frontmatter plus Markdown procedure) with optional
`references/`, `scripts/`, `templates/` and `assets/`. Together they cover deal sourcing and
underwriting, leasing and legal, asset management, finance, communications, and the automation and
git tooling that keeps the library itself honest.

[![tools tests](https://github.com/ZeOoba/ora-skills/actions/workflows/tools-tests.yml/badge.svg)](https://github.com/ZeOoba/ora-skills/actions/workflows/tools-tests.yml)
[![skill gates](https://github.com/ZeOoba/ora-skills/actions/workflows/skill-gates.yml/badge.svg)](https://github.com/ZeOoba/ora-skills/actions/workflows/skill-gates.yml)
[![dollar lint](https://github.com/ZeOoba/ora-skills/actions/workflows/dollar-lint-pr.yml/badge.svg)](https://github.com/ZeOoba/ora-skills/actions/workflows/dollar-lint-pr.yml)
[![claude ci fix](https://github.com/ZeOoba/ora-skills/actions/workflows/claude-ci-fix.yml/badge.svg)](https://github.com/ZeOoba/ora-skills/actions/workflows/claude-ci-fix.yml)

> [!IMPORTANT]
> This repository is **public**. Never commit tenant PII, financial statements, QuickBooks backups,
> credentials, or the name of an active confidential deal, in a skill, example, fixture or commit
> message. The `pre-push` hook scans for confidential deal terms and fails closed.

## Contents

- [At a glance](#at-a-glance)
- [Architecture](#architecture)
- [How skills work](#how-skills-work)
- [How skills hand off](#how-skills-hand-off)
- [Skill catalog](#skill-catalog)
- [Repository layout](#repository-layout)
- [Authoring a skill](#authoring-a-skill)
- [Testing and CI gates](#testing-and-ci-gates)
- [Packaging and deployment](#packaging-and-deployment)
- [Shared cross-repo contract](#shared-cross-repo-contract)
- [Git hooks](#git-hooks)
- [Conventions](#conventions)
- [Retiring a skill](#retiring-a-skill)
- [Further reading](#further-reading)

## At a glance

| | |
|---|---|
| Live skills | 117 top-level folders with a `SKILL.md` (recount: `ls */SKILL.md \| wc -l`) |
| Shared data | [`target-markets.json`](target-markets.json), the canonical buy-box market list, injected into 7 skills at package time |
| Shared code | [`tools/ora_doc_qc.py`](tools/ora_doc_qc.py), the document-QC harness, injected into 5 QC skills as `scripts/ora_doc_qc.py` |
| Private data | A replacement-cost table and a county registry overlay, kept outside the repo and added to 7 skills at package time ([`tools/RCT_TABLE.md`](tools/RCT_TABLE.md)) |
| Cross-repo contract | [`contracts/`](contracts): market clusters, county labels, governor mirrors and crosswalk shape shared with two other repos |
| Tooling | [`tools/`](tools): packaging, CI gates, drift and mirror sync, hooks, 41 test files (recount: `ls tools/test_*.py \| wc -l`) |
| CI | [`tools-tests`](.github/workflows/tools-tests.yml), [`skill-gates`](.github/workflows/skill-gates.yml), [`dollar-lint-pr`](.github/workflows/dollar-lint-pr.yml), [`claude-ci-fix`](.github/workflows/claude-ci-fix.yml) |
| Retired skills | [`_archive/`](_archive/README.md), never deleted (`linguist-generated`). Files archived up to 2026-12-13 are in the owner's local archive, not in this tree |

## Architecture

A change is edited once, here, and reaches two kinds of session by two routes. Claude Code reads a
local mirror that the git hooks refresh. Cowork reads an installed copy that changes only when
someone imports a package by hand.

```mermaid
flowchart TB
    subgraph land["1. Check and merge"]
        direction LR
        edit([Edit a skill<br/>in a worktree]) --> pre[pre-commit<br/>skill checks] --> push[pre-push<br/>private-term scan] --> ci[GitHub Actions<br/>gates and tests] --> main[(main<br/>source of truth)]
    end
    subgraph tocode["2a. Reach Claude Code"]
        direction LR
        pull[post-merge hook<br/>on git pull] --> mirror[(Code mirror<br/>~/.claude/skills)] --> code[Claude Code<br/>sessions]
    end
    subgraph tocowork["2b. Reach Cowork"]
        direction LR
        ledger[(Reimport ledger<br/>hook-written)] --> pack[package_skills.py<br/>builds .skill] --> save([Save skill<br/>by hand]) --> store[(Cowork<br/>installed copy)] --> cowork[Cowork<br/>sessions]
    end
    land -->|automatic| tocode
    land -->|manual import| tocowork
    tocode ~~~ tocowork
    classDef actor fill:#6e40c9,stroke:#8957e5,color:#ffffff
    classDef code fill:#1f5fa8,stroke:#388bfd,color:#ffffff
    classDef store fill:#1a7f64,stroke:#2ea98a,color:#ffffff
    classDef ext fill:#57606a,stroke:#8b949e,color:#ffffff
    classDef gate fill:#9a5b00,stroke:#d29922,color:#ffffff
    class edit,save actor
    class pull,pack code
    class main,mirror,ledger,store store
    class code,cowork ext
    class pre,push,ci gate
    style land fill:transparent,stroke:#8b949e,stroke-dasharray:4 3
    style tocode fill:transparent,stroke:#8b949e,stroke-dasharray:4 3
    style tocowork fill:transparent,stroke:#8b949e,stroke-dasharray:4 3
```

**Colour key:** purple trigger · blue code · green data · grey external · amber check · red blocked (later diagrams).

<!-- diagram-verified: 2026-12-22 -->

- **Repo to Code.** After a pull on `main` in the primary checkout, `post-merge` refreshes every skill
  that already has a folder in `~/.claude/skills`. It never creates a new one.
- **Repo to Cowork.** The same hook records which skills are now ahead of Cowork in
  `_staging/PENDING_REIMPORT.md`. Someone packages them and clicks **Save skill**. An older cache
  location is also synced directly, but skills in the current store location are only reported.
- **Cowork back to repo.** A skill saved in Cowork leaves no trace in git. A Windows scheduled task runs
  `capture_runtime_cache.py` every 10 minutes and opens a capture pull request for any content the repo
  has never held, so it can be reconciled.
- **Code-only skills.** Engineering skills listed in `CODE_ONLY_SKILLS` in
  [`tools/package_skills.py`](tools/package_skills.py) are not meant for Cowork and are left out of the
  reimport ledger unless a Cowork copy is installed.

## How skills work

A session never "runs" a skill as code. It scans every `SKILL.md` frontmatter, matches `name` and
`description` against the request, and loads the winning skill's body as instructions for that
turn. The skill may then read its `references/`, run its `scripts/` or fill its `templates/`.

```yaml
---
name: example-skill            # must equal the folder name
description: Use when ...        # <= 300 chars (listing budget), one tie-break max, no versions or dates
---
# Example Skill (v1.0)           # version lives in the body H1, changelog in the body
```

The `description` does all of the routing. It leads with when to use the skill, lists the phrases a
user actually says, and carries at most one tie-break ("X goes to Y") that steers a request to the
narrowest match. Longer trigger lists sit in the body under `## BODY TRIGGERS`.

```mermaid
flowchart TB
    ask([Request]) --> match{Narrowest<br/>match?}
    list[(Skill listing<br/>names + descriptions)] --> match
    match -->|one skill wins| body[SKILL.md body<br/>loaded as instructions]
    body -->|step says read| refs[(references/<br/>rules and data)]
    body -->|step says run| scripts[scripts/<br/>helpers and checks]
    body -->|step says fill| tmpl[(templates/ assets/<br/>documents)]
    refs --> out[Result]
    scripts --> out
    tmpl --> out
    out -.->|next stage| match
    classDef actor fill:#6e40c9,stroke:#8957e5,color:#ffffff
    classDef code fill:#1f5fa8,stroke:#388bfd,color:#ffffff
    classDef store fill:#1a7f64,stroke:#2ea98a,color:#ffffff
    classDef gate fill:#9a5b00,stroke:#d29922,color:#ffffff
    class ask actor
    class body,scripts,out code
    class list,refs,tmpl store
    class match gate
```

<!-- diagram-verified: 2026-12-22 -->

Reference files are read only when a step calls for them, which keeps large rule sets out of the session
until they are needed. `acquisition-underwriting`, for example, keeps a short core in `SKILL.md` and an
index saying which reference file to read before which step.

## How skills hand off

No code connects one skill to the next. Most `SKILL.md` files name the skill that owns the next stage and what
it needs, and the session follows that text. The two main chains are below.

### Deal funnel

```mermaid
flowchart TB
    county([County parcel data]) --> screen[county-parcel-screen]
    screen --> calls[(Ranked owner<br/>call list)]
    target([One named target]) --> recon
    listing([Broker listing]) --> enrich[listing-enrichment-gate<br/>public records]
    enrich -->|pursue or pass?| recon[verified-deal-recon<br/>pre-screen]
    enrich -->|score it| uw
    recon -->|PASS| dead[Stop]
    recon -->|PURSUE or NEEDS MORE| uw[acquisition-underwriting<br/>score and walk price]
    uw -.->|two or more deals| comp[deal-comparison]
    uw -->|walk price + approval| loi[loi-generation]
    uw -->|owner passes| dead
    classDef store fill:#1a7f64,stroke:#2ea98a,color:#ffffff
    classDef actor fill:#6e40c9,stroke:#8957e5,color:#ffffff
    classDef code fill:#1f5fa8,stroke:#388bfd,color:#ffffff
    classDef gate fill:#9a5b00,stroke:#d29922,color:#ffffff
    classDef stop fill:#b62324,stroke:#f85149,color:#ffffff
    class county,listing,target actor
    class calls store
    class screen,uw,comp,loi code
    class enrich,recon gate
    class dead stop
```

<!-- diagram-verified: 2026-12-22 -->

A breached floor or gate in underwriting is a flag for the owner, not an automatic stop.

From an executed LOI onward, `deal-execution` leads and routes title and estoppel work to the skills shown.
`psa-reconciliation` and `deal-retirement` (dotted) are started separately:

```mermaid
flowchart TB
    loi([Executed LOI]) --> exec[deal-execution<br/>PSA to closing]
    exec -->|title work| title[title-exam-abstraction]
    exec -->|tenant certificates| estop[estoppel-request-generation]
    exec -.->|executed or<br/>near-final PSA| psa[psa-reconciliation]
    exec -.->|closed or killed| retire[deal-retirement]
    classDef actor fill:#6e40c9,stroke:#8957e5,color:#ffffff
    classDef code fill:#1f5fa8,stroke:#388bfd,color:#ffffff
    class loi actor
    class exec,title,estop,psa,retire code
```

<!-- diagram-verified: 2026-12-22 -->

`acquisition-underwriting` is the single funnel for screening and pricing. `loi-generation` refuses to
draft without a walk price from it, and an LOI always needs the owner's approval. `deal-comparison` is a side
step for ranking candidates. Inbound PSA drafts enter through `deal-execution`, never directly through
`legal-intelligence` or `psa-reconciliation`.

### Leasing funnel

```mermaid
flowchart TB
    master[masterlease-revision-cycle] --> rebase[masterlease-jurisdiction-rebase]
    rebase -->|templates| gen[lease-generation]
    terms([LOI or<br/>deal terms]) --> gen
    gen --> qc[lease-form-qc]
    qc -->|FAIL| gen
    qc -->|PASS| ready[Draft ready<br/>to send]
    classDef actor fill:#6e40c9,stroke:#8957e5,color:#ffffff
    classDef code fill:#1f5fa8,stroke:#388bfd,color:#ffffff
    classDef gate fill:#9a5b00,stroke:#d29922,color:#ffffff
    class terms actor
    class master,rebase,gen,ready code
    class qc gate
```

<!-- diagram-verified: 2026-12-22 -->

Once the lease is signed, what happens next depends on the event:

```mermaid
flowchart TB
    signed[(Lease in effect)] -->|record it| abs[lease-abstraction-pipeline]
    signed -->|expiry nears| renew[lease-renewal-pipeline]
    signed -->|terms change| add[lease-addendum]
    renew -->|offer| letter[document-assembly<br/>renewal letter]
    renew -->|their markup| ts[termsheet-redline]
    add --> aqc[addendum_qc.py<br/>until no blocks]
    classDef code fill:#1f5fa8,stroke:#388bfd,color:#ffffff
    classDef store fill:#1a7f64,stroke:#2ea98a,color:#ffffff
    classDef gate fill:#9a5b00,stroke:#d29922,color:#ffffff
    class signed store
    class abs,renew,add,letter,ts code
    class aqc gate
```

<!-- diagram-verified: 2026-12-22 -->

`lease-generation` runs its own validation, cross-reference and LOI-conformance gates, and uses the
`lease-form-qc` scanner as its form gate. Once a lease is in
effect, `lease-addendum` is the only path for changing it, and it runs its own QC script. Counterparty
lease paper goes to `legal-intelligence` instead. Every document in this chain is a draft until a person sends it.

## Skill catalog

117 skills, grouped by domain; expand a group to browse it. Purposes are condensed from each skill's
frontmatter `description`, and the `SKILL.md` is authoritative. One more, `personal-portfolio`, is
gitignored and stays local.

<details>
<summary><strong>Acquisitions: sourcing and markets</strong> (10)</summary>

| Skill | Purpose |
|---|---|
| `county-parcel-screen` | Off-market sourcing: scores a county's industrial parcels against the buy-box and builds owner call lists |
| `parcel-data-recovery` | Recovers missing building SF, value, year built and delinquency from county GIS/CAMA sources into a screen workbook |
| `owner-outreach` | Weekly off-market owner letter and call-sheet cycle, deduplicated against the outreach ledger (draft only) |
| `county-sales-monitor` | Recurring digest of recently recorded industrial sales and transfers; market intelligence, not sourcing |
| `listing-enrichment-gate` | Verifies a broker listing's SF, year built, construction, use and ownership history against public records before scoring |
| `verified-deal-recon` | Adversarially verified single-target pre-screen with a pursue/pass call; hands off to underwriting |
| `market-monitor` | Industrial market conditions across target markets: vacancy, rent growth, supply, absorption, cap-rate trends |
| `submarket-spatial-analysis` | Drive-time, demographic, access and locational scoring for a submarket or site |
| `street-listing-roster` | Verified roster of for-sale industrial listings on a named street or corridor, with a pricing-driver read; does not score |
| `add-target-market` | Parity sweep when a new target market is ratified: `target-markets.json`, consumer skills, scan tasks, Notion selects and memory |

</details>

<details>
<summary><strong>Acquisitions: underwriting</strong> (13)</summary>

| Skill | Purpose |
|---|---|
| `acquisition-underwriting` | The single funnel for deal evaluation: SCREEN, SNAPSHOT, COMPS, UNDERWRITE and FULL modes against the buy-box scorecard |
| `acquisition-underwriting-eval-harness` | Golden-set regression check for doctrine edits to `acquisition-underwriting`; never a live screen |
| `retail-underwrite-lens` | Retail strip and neighborhood-center lens tabs for FULL-mode underwriting |
| `multifamily-underwrite-pipeline` | Build procedure for a multifamily FULL underwrite: engine, live-formula workbook, charts and IC memo, after `acquisition-underwriting` |
| `cost-seg-tax-layer` | After-tax returns: cost-segregation allocation, recapture and a per-state tax layer |
| `ora-millage-lookup` | Resolves a parcel's tax rate, assessed value and tax history from verified government sources |
| `property-tax-timing` | Year-by-year tax line when the first year is billed on the seller's base (DC, Michigan): reset tax year and A/B/C/PW cases |
| `ora-flood-zoning-dd` | FEMA flood determination and zoning/permitted-use verification for DD-critical screen items |
| `deal-comparison` | Side-by-side comparison of two or more candidates and portfolio-fit scoring |
| `model-bulk-edit` | Changes one input safely across many financial models and audits workbooks with no cached values |
| `underwrite-research-ingest` | Folds new third-party material (CoStar, Phase I, market research, assessor record) into an existing model and IC memo as a new version |
| `peer-underwrite-reconciliation` | Audits outside underwrites (other LLMs, broker pro formas) against source documents and ORA's model; adopted and rejected ledger |
| `deal-log-refresh` | Refreshes the Notion Deal Sourcing Log entry after a model or IC memo version bump |

</details>

<details>
<summary><strong>Acquisitions: offer through closing</strong> (13)</summary>

| Skill | Purpose |
|---|---|
| `loi-generation` | The sole path for letters of intent, with QC gate and state overlays |
| `acquisition-proposal-generation` | Two-page, principal-to-principal business-terms offer; the short alternative to a formal LOI |
| `deal-execution` | Executed LOI through closing: PSA drafting and review (Workflow 2A inbound, 2B outbound), DD and closing checklists |
| `psa-reconciliation` | Extracts canonical PSA facts and cascades them into the workbook, IC memo and other deliverables |
| `title-exam-abstraction` | Abstracts title commitments and recorded instruments into tracked deal-terms items |
| `municipal-permit-portal-recon` | Reconciles permit and certificate-of-occupancy records into a diligence register |
| `estoppel-request-generation` | Builds tenant estoppel requests pre-filled from lease abstracts, with known defects put to the tenant (draft only) |
| `settlement-basis-extraction` | Extracts HUD-1/ALTA settlement statements into a capitalizable-basis register |
| `exhibit-package-builder` | Signature-ready combined PDF: front instrument plus stamped, page-verified exhibits |
| `deal-folder-intake` | Archives a multi-file deal package into a permanent, hash-verified deal folder; does not underwrite |
| `deal-retirement` | Retires a closed or killed deal's artifacts, scheduled tasks and staging records |
| `municipal-record-recon` | Parcel lookup, deed chain and land-evidence sweep for PD agreements and use restrictions; drafts the public-records request |
| `seller-ca-generation` | Locked seller-side confidentiality agreement for prospective buyers of ORA assets; counterparty block is the only variable |

</details>

<details>
<summary><strong>Leasing and legal</strong> (14)</summary>

| Skill | Purpose |
|---|---|
| `lease-generation` | New leases on ORA landlord paper from an LOI or deal terms, with redline and LOI conformance memo |
| `lease-addendum` | The sole path for amending, extending or modifying a lease already in effect (draft only) |
| `lease-form-qc` | Pre-execution QC gate for ORA-form leases (long and short form) and the LOI-to-lease audit |
| `masterlease-jurisdiction-rebase` | Rebases state-conformed lease templates onto a new master lease revision |
| `masterlease-revision-cycle` | Adjudicates external AI reviews of the master lease into a new revision with rebased templates |
| `lease-abstraction-pipeline` | Abstracts one or many leases into structured fields and updates the rent roll |
| `lease-renewal-pipeline` | Flags upcoming expirations, prices renewal options (`renewal_economics.py`) and routes renewal letters to `document-assembly` |
| `termsheet-redline` | Counters a broker's RFP, proposal or term sheet as tracked changes on their own .docx from a short change list (draft only) |
| `legal-intelligence` | Counterparty-paper review: redlines, clause comparison, blacklines, loan and vendor documents |
| `listing-agreement-qc` | Pre-execution QC gate for broker listing agreements where ORA is owner |
| `pma-qc` | Pre-execution and pre-renewal QC gate for third-party property management agreements |
| `deal-decision-log` | One running decision log per multi-round lease, amendment or PSA negotiation; read before every redline |
| `external-review-premise-check` | Verifies the factual premises of an outside grade, critique or redline before weighing its recommendations |
| `tenant-consent-request` | Lease-clause analysis and consent-request reply for sublet, assignment, added occupant, use or parking requests (draft only) |

</details>

<details>
<summary><strong>Asset and property management</strong> (18)</summary>

| Skill | Purpose |
|---|---|
| `tenant-intelligence` | Tenant risk scoring, renewal probability, WALT, concentration and portfolio health metrics |
| `exception-detection` | Anomaly and exception scan across financial, tenant, pipeline and system data |
| `rent-roll-qc` | Final quality audit and institutional formatting of a rent roll before external delivery |
| `rent-roll-reconciliation` | Reconciles the tenant database against an authoritative rent-roll or PM export |
| `ora-rent-roll-snapshot` | Reads the shared weekly owned-asset rent-roll snapshot and enforces its 45-day stale flag |
| `pm-portal-pnl-export` | Bulk-downloads and merges monthly P&L exports from property-manager portals |
| `capex-budgeting` | Multi-year capital plans and reserve studies |
| `asset-business-plan` | One plan per owned asset, then a quarterly plan-vs-actual review against ratified variance flags |
| `capital-asset-register` | Building-system asset register: nameplate data, remaining useful life, replacement pipeline |
| `capital-bid-comparison` | Levels competing contractor bids, code-checks them and recommends an award |
| `quote-intake` | Reviews one contractor quote or invoice, benchmarks its unit price and writes the ledger row |
| `vendor-management` | Vendor prequalification, scoring and RFPs; QC mode scans a single proposal or service agreement |
| `insurance-renewal-review` | Premium history, rate-versus-exposure split and renewal decision from carrier declarations |
| `tax-appeal` | Property-tax assessment analysis and appeal decision |
| `solar-lease-underwriting` | Evaluates rooftop and community solar lease proposals and benchmarks roof rent |
| `vacancy-status-gate` | Reconciles rent roll, lease expiry, AR and the tenant record before any unit is called available |
| `tenant-prospect-qa` | Drafts replies to prospective-tenant unit questions from sourced property facts (draft only) |
| `tenant-applicant-screening` | Credit memo on a lease applicant: completeness, business checks, financial strength, landlord cost at risk (never decides) |
| `tenant-move-out` | Runs a departure from notice through inspection, deposit accounting, turn scope and relisting (draft only) |
| `pm-portal-delinquency-export` | Bulk-pulls 15th-of-month delinquency snapshots for the trailing 24 months from property-manager portals |

</details>

<details>
<summary><strong>Finance, capital and reporting</strong> (10)</summary>

| Skill | Purpose |
|---|---|
| `debt-management` | Refinancing, lender selection, term sheets, covenants, hedging; sole path for payoff statements |
| `lender-package-review` | Borrower-side review of a lender term sheet, commitment or loan-document package, and the draft-to-final record after closing |
| `disposition-analysis` | Hold, refinance, 1031 or sell decision engine (defaults to hold plus cash-out refinance) |
| `disposition-om` | Seller-side Offering Memorandum, live Excel cash-flow model for an ORA sale; the sell decision is `disposition-analysis`, buyer CAs are `seller-ca-generation` |
| `monthly-close` | Monthly accounting and operations close checklist |
| `cam-reconciliation` | Annual operating-expense reconciliation: pool, tenant shares, base years, caps and draft statements |
| `cpa-reply-intake` | Files, dumps and reconciles the workbooks and tax guidance ORA's CPA sends back; never sends a reply |
| `annual-cycle` | Year-end close, annual budget, tax planning and audit prep |
| `portfolio-growth` | Long-range AUM growth, acquisition capacity and capital-deployment scenarios |
| `portfolio-reporting` | Portfolio-level and investor-ready performance reporting |
| `ratify-hurdle-rate` | Formal ratification workflow for the unlevered IRR hurdle rate |

</details>

<details>
<summary><strong>Communications and documents</strong> (10)</summary>

| Skill | Purpose |
|---|---|
| `communication-intelligence` | Context-enriched drafting for broker, lender, vendor and attorney correspondence |
| `tenant-email` | Tenant-facing email drafting: renewals, notices, maintenance, rent |
| `ora-writing-voice` | Voice rules for external email the owner sends personally: concise, human, plain (voice only; facts and legal text stay with the source skills) |
| `document-assembly` | Template-driven letters and memos populated from Notion (not LOIs, addenda or estoppels) |
| `artifact-to-docx-report` | Turns a published Claude artifact into an ORA-styled Word report with charts and KPI tiles |
| `evidence-dossier-drafting` | Multi-agent drafting with a cited facts dossier and an adversarial refuter pass |
| `daily-brief` | Daily CRE news, markets, portfolio watch and competitive intelligence brief |
| `outlook-calendar-sync` | Adds or refreshes dated items on the Outlook calendar via desktop Outlook COM |
| `ora-brand-fonts` | Installs the ORA brand fonts before any PDF render and verifies the embedded faces |
| `ora-business-search` | Searches the OneDrive Business folder's full-text index first, then Microsoft 365 search |

</details>

<details>
<summary><strong>Automation and scheduled-task fleet</strong> (6)</summary>

| Skill | Purpose |
|---|---|
| `register-scheduled-task` | The sole supervised path to register, update, pause or retire a scheduled task on either fleet |
| `automation-health-monitor` | Read-only check that scheduled automations ran: both task fleets, Windows Task Scheduler and GitHub Actions crons |
| `fleet-advisory-remediation` | Works through fleet-status and health-monitor advisories |
| `orphaned-task-forensics` | Traces a stale output back to its producer task; recovers a lost task `SKILL.md` |
| `notion-quota-fallback` | Fallback when Notion SQL-mode query quota is exhausted or the UI filter hangs |
| `graph-app-registration` | Runbook for Entra app registration, Microsoft Graph access and secret rotation |

</details>

<details>
<summary><strong>Engineering, git and repo tooling</strong> (13)</summary>

| Skill | Purpose |
|---|---|
| `isolated-commit` | Lands your own reviewed change in a shared checkout that other sessions may be editing |
| `git-history-purge` | Removes private data from a GitHub repo's whole history, not just its tip, then verifies a fresh clone and replaces local checkouts |
| `dirty-tree-triage` | Attributes and safely settles uncommitted work across the shared checkouts |
| `branch-catchup` | Brings a long-lived branch up to date with `origin/main` in a worktree, conflict by conflict |
| `adversarial-merge-gate` | Second-reviewer gate before merging blast-radius or multi-session changes |
| `merge-ready` | Merge-readiness gate for one or several PRs, merge on explicit yes, post-merge cleanup |
| `package-and-stage-skill` | Packages a repo skill edit into a validated, importable `.skill` |
| `repo-architecture` | Navigation guide to the most active ORA repos: layout, data flow, deploy path, gotchas |
| `repo-architecture-review` | Cross-repo architecture-diagram audit producing a ranked punch list |
| `xlsx-warehouse-importer` | Scaffold for loading a spreadsheet or JSON extract into the command-center SQLite warehouse |
| `security-and-hardening` | Dedicated security review or hardening pass when security is the explicit ask |
| `file-reconciliation` | Hash-diff dedupe of folder trees and resolution of conflicting document versions |
| `ora-ci-status` | Read-only CI triage for oxford-command-center: runner, queue, failed jobs and logs |

</details>

<details>
<summary><strong>Setup, governance and website</strong> (7)</summary>

| Skill | Purpose |
|---|---|
| `ora-setup-audit` | The canonical audit of the Claude Code/Cowork setup: skills, plugins, connectors, hooks, fleets |
| `directory-plugin-comparison` | Compares a Claude directory plugin with the ORA stack, component by component, with an install verdict |
| `external-artifact-intake` | Evaluates an outside prompt, repo, skill or plugin against the current setup |
| `ora-open-decisions` | Collects every open decision in a session and asks them as ranked multiple choice |
| `cowork-settings` | Versions, diffs and publishes the Cowork global settings document |
| `deploy-site` | Builds and deploys the firm website to Netlify (preview by default) |
| `website-perfection` | Website performance, SEO, structured data, headers/CSP and accessibility audits |

</details>

Platform skills (`docx`, `xlsx`, `pptx`, `pdf`, `skill-creator`, `schedule` and similar) resolve from
the Claude platform at runtime and are deliberately not vendored here.

## Repository layout

```text
ora-skills/
├── <skill>/                 one folder per skill (117)
│   ├── SKILL.md             required: frontmatter + procedure
│   ├── references/          optional lookup data and doctrine
│   ├── scripts/             optional helpers (and their test_*.py suites)
│   ├── templates/ assets/   optional document templates and static files
│   ├── tests/ versions/     optional; never shipped in a package
│   └── PACKAGING-NOTE.md    optional skill-specific packaging notes
├── target-markets.json      shared buy-box market list (version-gated)
├── contracts/               shared cross-repo contract, schema and hash stamp
├── tools/                   packaging, CI gates, sync, lint, tests
│   └── hooks/               canonical git hooks (installed per clone)
├── .github/workflows/       tools-tests, skill-gates, dollar-lint-pr, claude-ci-fix
├── docs/plans/              dated review and improvement plans
├── plugins/                 Cowork plugin bundles (empty by design)
├── _archive/                retired skills only (no work records; see its README)
├── CLAUDE.md                rules an agent must follow before editing
└── KNOWN_ISSUES.md          Cowork-surface tooling defects and workarounds
```

Not tracked: `_staging/` (drift ledgers `PENDING_REIMPORT.md` and `STORE_AHEAD_OF_REPO.md`, rescue
copies), built `*.skill` / `*.plugin` packages, `.worktrees/` and `.claude/worktrees/`, and the
eval harness's daily `runs/` output.

### Key tools

<details>
<summary><strong>Scripts in <code>tools/</code> by job</strong></summary>

| Area | Scripts |
|---|---|
| CI gates | `skill_ci_gates.py`, `run_suite.sh`, `run_skill_suites.sh`, `contract_sync.py` |
| Packaging | `package_skills.py`, `package_batch.py`, `build_plugin.py`, `release_plugin.py` (no plugin bundles exist today) |
| Drift and reimport | `repo_first_check.py`, `pending_reimport.py`, `skill_drift_report.py`, `reimport_cycle.py`, `reimport_correlate.py`, `reimport_claims.py`, `stage_transfer.py`, `entry_b_precheck.py`, `verify_installed_cache.py`, `verify_install.ps1` |
| Mirror sync and capture | `sync_local_skills_mirror.py` (Code mirror), `sync_appdata_mirror.py` (Cowork cache), `capture_runtime_cache.py` + `register_capture_task.ps1` (launched through `run_hidden.py`), `sweep_capture_prs.py` (closes capture PRs that have landed) |
| Frontmatter and lint | `description_budget.py`, `desc_lengths.py`, `frontmatter_sweep.py`, `skill_md_normalize.py`, `script_resource_lint.py`, `doctrine_consistency.py`, `lint_skill_dollar_args.py` |
| Hooks and safety | `install_hooks.py`, `hook_pin_check.py`, `prepush_confidential_scan.py`, `catch_up_main.py` |
| Review | `review_bundle.py` (diff plus base and head files), `review_copy.py` (a commit with history), `pr_claim_check.py` (live session claims that touch a PR) |
| Shared and misc | `ora_doc_qc.py`, `pause_resume.py`, `notion_fetch_digest.py`, `usage_ledger.py`, `backtest_agenda.py` |

</details>

## Authoring a skill

- [ ] Work in a worktree or a clean checkout; run `git fetch origin` and `git status -sb` first. This repo
      is edited by concurrent sessions.
- [ ] Run `python tools/repo_first_check.py` (local machines only) so an uncommitted Cowork-side edit is
      reconciled before your commit's mirror sync can overwrite it.
- [ ] Create `<skill-name>/SKILL.md`; the folder name is kebab-case and equals the frontmatter `name`.
- [ ] Write the `description` as routing, not summary: lead with "Use when ...", list trigger phrases,
      at most one "X goes to Y" tie-break, stay within 300 characters
      (`python tools/description_budget.py --listing`). No version, date or changelog text (the
      gate rejects these) and no step summary (a convention, not checked). Overflow vocabulary goes in a `## BODY TRIGGERS` section.
- [ ] Put the version in the body H1 as `# Title (vX.Y)` and history under `## Changelog`. If a change
      touches a scored or governor constant (DSCR, LTV, scorecard weights), say explicitly whether
      the constant changed; governor constants need explicit owner approval.
- [ ] Keep `SKILL.md` under 9,000 words (CI cap); move reference-only text to `references/`. Write money
      as `USD 10M` or `USD 4.00/SF`: a dollar sign before a digit in the body is replaced by an argument
      token when the skill is invoked with arguments, and CI rejects it.
- [ ] For a retrieval-heavy step, state a budget in the body (for example, at most five tool calls
      before synthesizing).
- [ ] Never copy `target-markets.json` or `tools/ora_doc_qc.py` into the skill folder; declare the dependency
      in `SHARED_ROOT_DEPS` in [`tools/package_skills.py`](tools/package_skills.py).
- [ ] Skill tests go in `test_*.py` under the skill folder, stdlib `unittest` with a `__main__` runner.
      CI discovers them automatically.
- [ ] Add the skill to the [catalog](#skill-catalog) in backticks. `skill_ci_gates.py frontmatter`
      fails any skill whose name does not appear in this README.
- [ ] Run `bash tools/run_suite.sh` and `bash tools/run_skill_suites.sh`; stage explicit paths only and
      check `git diff --cached --stat` before committing.

## Testing and CI gates

Install the test dependencies first. A missing dependency shows up as `SKIP`, which fails the gate.

```bash
python -m pip install pymupdf python-docx reportlab lxml openpyxl git-filter-repo   # plus poppler-utils for pdftotext
bash tools/run_suite.sh               # tools/test_*.py
bash tools/run_skill_suites.sh        # packaged-layout check + every skill-level test_*.py
python tools/skill_ci_gates.py frontmatter
python tools/lint_skill_dollar_args.py .
```

```mermaid
flowchart TB
    push([Push to any branch]) --> tt[tools-tests<br/>tools/test_*.py]
    push --> sg[skill-gates<br/>repo-wide rules]
    push --> st[skill-tests<br/>suites in skills]
    pr([Pull request]) --> dl[dollar-lint<br/>on merge ref]
    tt --> res{All green?}
    sg --> res
    st --> res
    dl --> res
    res -->|yes| rev([Ready for<br/>human merge])
    res -->|no| fix[Fix and push again]
    classDef actor fill:#6e40c9,stroke:#8957e5,color:#ffffff
    classDef code fill:#1f5fa8,stroke:#388bfd,color:#ffffff
    classDef gate fill:#9a5b00,stroke:#d29922,color:#ffffff
    class push,pr,rev actor
    class fix code
    class tt,sg,st,dl,res gate
```

<!-- diagram-verified: 2026-12-22 -->

`run_suite.sh` fails on any failing file, any skip not on its exact-count allowlist, any file that runs zero
tests, and any bare module-level `def test_*`. The allowlist covers four files whose skipped tests need
Windows, the private cost table or the local claim library. The one plain-assert script exempt from the
`unittest` rule is `tools/test_description_budget.py`, which must print `all checks passed`.

| Workflow | Trigger | What it enforces |
|---|---|---|
| [`tools-tests`](.github/workflows/tools-tests.yml) | every push, manual | `bash tools/run_suite.sh` on Python 3.13 with PyMuPDF |
| [`skill-gates`](.github/workflows/skill-gates.yml) / `skill-gates` | every push, manual | The repo-wide gates listed below |
| [`skill-gates`](.github/workflows/skill-gates.yml) / `skill-tests` | every push, manual | `bash tools/run_skill_suites.sh` with poppler and the document libraries |
| [`dollar-lint-pr`](.github/workflows/dollar-lint-pr.yml) | every pull request | The dollar-digit lint on the PR's merge ref, so an older branch cannot skip it. Always GitHub-hosted |
| [`claude-ci-fix`](.github/workflows/claude-ci-fix.yml) | failed check suite on a PR, changes-requested review, or CodeRabbit comment | Runs `anthropics/claude-code-action` (SHA-pinned) with a fixed prompt to push a fix. Fork-head PRs are refused; review and comment triggers also need a PR author, and for reviews a reviewer, who is owner, member or collaborator. Merging is left to a person, and there is deliberately no `@claude` trigger |

Steps in the `skill-gates` job, in order:

| Gate | Fails when |
|---|---|
| `skill_ci_gates.py frontmatter` | Frontmatter is invalid, a package sits in a skill folder, a shared file is used but not declared, or a skill is missing from this README |
| `skill_ci_gates.py body-size` | A `SKILL.md` is over 9,000 words |
| `skill_ci_gates.py memory-files` | A tracked file is a Claude memory file or event-log draft |
| `lint_skill_dollar_args.py .` | A `SKILL.md` body has a dollar sign before a digit in prose |
| `skill_ci_gates.py target-markets --base auto` | `target-markets.json` changed without a `version` bump |
| `skill_ci_gates.py shared-contract --base auto` | The contract breaks its schema, hash stamp, market list or version-bump rule |
| `skill_ci_gates.py suite-continuity --base auto` | A skill test suite present at the base is no longer discovered |
| `description_budget.py --listing` | A description is over 300 characters, or all of them together exceed 33,000 |

The gates that matter most when you change things:

- **Buy-box version bump.** Any change to `target-markets.json` must bump its `version` (and
  `updated`). `pre-commit` blocks locally; `target-markets --base auto` re-checks against the PR base so
  `--no-verify` cannot skip it.
- **Suite continuity.** A skill test suite present at the PR base must still be discovered on HEAD,
  unless a file added under `_archive/` has a path ending `<skill>/<rest>` or
  `<skill>_retired-YYYY-MM-DD/<rest>`, or some commit in the range has a line starting
  `Suite-Removed: <path>`. The check is path-only and runs in CI, not in the local runner. Practice is
  stricter: `git mv` to `_archive/<skill>_retired-YYYY-MM-DD` and put the trailer on the removing commit.
- **Opting a suite out.** Add a top-level `CI_EXCLUDE = "<reason>"` to the test file; an empty reason
  fails.

> [!NOTE]
> CI runs on GitHub-hosted `ubuntu-latest` by default. The repo variable `CI_RUNNER=self` moves both
> gating workflows to a self-hosted Windows runner. A red check with no steps and a 404 log is usually
> an Actions billing block, not a test failure; read the annotation and verify locally. Failures in
> Actions-created check suites do not trigger `claude-ci-fix`.

## Packaging and deployment

```bash
python tools/package_skills.py <outdir> <skill> [<skill> ...]   # output directory FIRST
```

```mermaid
flowchart TB
    skill[(Skill folder)] --> pack[package_skills.py]
    shared[(Shared files<br/>markets, QC harness)] --> pack
    priv[(Private tables<br/>~/.ora-private)] --> pack
    pack --> ok{Inputs<br/>all valid?}
    ok -->|no| refuse[Refused]
    ok -->|yes| zip[(name.skill)]
    zip --> save([Save skill])
    save --> store[(Cowork<br/>installed copy)]
    classDef actor fill:#6e40c9,stroke:#8957e5,color:#ffffff
    classDef code fill:#1f5fa8,stroke:#388bfd,color:#ffffff
    classDef store fill:#1a7f64,stroke:#2ea98a,color:#ffffff
    classDef gate fill:#9a5b00,stroke:#d29922,color:#ffffff
    classDef stop fill:#b62324,stroke:#f85149,color:#ffffff
    class save actor
    class pack code
    class skill,shared,priv,zip,store store
    class ok gate
    class refuse stop
```

<!-- diagram-verified: 2026-12-22 -->

- The output directory comes first. The script refuses one that is the repo root or a skill folder, and
  `--check-tree-hygiene` also catches stray packages at commit time and in CI. With no skill named, every skill is packaged.
- **Never use PowerShell `Compress-Archive`.** It writes backslash zip paths that the Claude importer
  rejects.
- **Shared files** are injected at package time. `target-markets.json` goes to
  `acquisition-underwriting`, `annual-cycle`, `daily-brief`, `deal-comparison`,
  `market-monitor`, `portfolio-growth` and
  `submarket-spatial-analysis`; `tools/ora_doc_qc.py` goes to `lease-form-qc`, `lease-addendum`,
  `listing-agreement-qc`, `pma-qc` and `vendor-management`. Packaging refuses a shared file that is
  dirty or uncommitted unless `--allow-dirty-shared` is passed.
- **Private files** never enter this repo. The replacement-cost table goes to `acquisition-underwriting`,
  `parcel-data-recovery`, `deal-comparison`, `loi-generation`, `listing-enrichment-gate`,
  `county-parcel-screen` and `market-monitor`; the county registry overlay goes to
  `acquisition-underwriting` only. Packaging refuses if one is missing or invalid.
- Not shipped: top-level `tests/`, `versions/` and `runs/`, `PACKAGING-NOTE.md`, Python and test caches,
  and stray copies of private files.
- Packaging also refuses a skill whose reimport another live session has claimed, unless
  `--despite-claim` is passed.
- Import the `.skill` into Cowork with **Save skill**. Nothing in this repo can reimport for you;
  `_staging/PENDING_REIMPORT.md` lists skills whose committed content is ahead of the installed copy.
- Plugin bundles would build with `python tools/build_plugin.py <plugin> <outdir>`, but none exist;
  see [`plugins/README.md`](plugins/README.md).

## Shared cross-repo contract

Three repos rely on the same few facts. This repo owns one public-safe copy in
[`contracts/`](contracts), stamped with a hash, so a drifting copy fails a check instead of going unnoticed.

```mermaid
flowchart LR
    tm[(target-markets.json)] --> build[contract_sync.py<br/>build]
    build --> c[(contracts/<br/>contract + hash)]
    c --> ci[shared-contract<br/>CI gate]
    c --> sync[contract_sync.py<br/>sync-to]
    sync --> occ[oxford-command-center]
    sync --> pm[ora-pm]
    classDef code fill:#1f5fa8,stroke:#388bfd,color:#ffffff
    classDef store fill:#1a7f64,stroke:#2ea98a,color:#ffffff
    classDef ext fill:#57606a,stroke:#8b949e,color:#ffffff
    classDef gate fill:#9a5b00,stroke:#d29922,color:#ffffff
    class build,sync code
    class tm,c store
    class occ,pm ext
    class ci gate
```

<!-- diagram-verified: 2026-12-22 -->

The contract holds the market clusters (derived from `target-markets.json`), frozen county labels, a
read-only mirror of the governor constants, and the shape of the property crosswalk. It never holds real
crosswalk ids, and nothing here writes a governor constant.

After changing `target-markets.json`, rebuild the contract with a new version, then copy it to the other checkouts:

```bash
python tools/contract_sync.py build --version X.Y.Z
python tools/contract_sync.py sync-to <other-repo-checkout>
python tools/contract_sync.py check --against <other-repo-checkout>
```

CI here checks this repo's copy only; `check --against` compares the others from a local machine.

## Git hooks

Install once per clone, and again after pulling hook or scanner changes:

```bash
python tools/install_hooks.py          # --check verifies without writing
```

The installer writes shims into the clone's untracked `<git-common-dir>/ora-hooks/` and points
`core.hooksPath` there, so every branch and worktree runs the hooks from the tree being committed.

| Hook | Behaviour |
|---|---|
| `pre-commit` | **Blocks:** a `target-markets.json` change without a `version` bump; invalid frontmatter on staged skills; a stray `.skill`/`.plugin` inside a skill folder; any staged package or private data file. **Advisory:** `repo_first_check.py --check-staged` rescues a cache copy that is ahead of the repo, then `sync_appdata_mirror.py --check-staged` updates the older Cowork cache location (`main` in the primary checkout only) |
| `post-commit` | Records skills that are now ahead of Cowork in `PENDING_REIMPORT.md`, and re-syncs existing Code mirrors when on `main` in the primary checkout. Never fails a commit |
| `post-merge`, `post-rewrite` | Sweeps all Code mirrors, syncs the older Cowork cache location and records the merged or rebased range in `PENDING_REIMPORT.md`, all on `main` in the primary checkout only. Also warns if the pinned hooks are stale |
| `pre-push` | Runs `prepush_confidential_scan.py` over everything the push makes new: messages, diffs, file contents including archives, paths and refs. Checks the active-deal roster and a private denylist. Fails closed on an unreadable roster, a broken denylist or a git error; terms are never printed. A pinned copy of the scanner runs first, whatever the branch holds |

Local-only hooks depend on the Windows AppData runtime cache and do nothing useful in a cloud
checkout. `git commit --no-verify` and `git push --no-verify` exist for emergencies only. CI repeats
just some of the local checks, so never use them as a routine step.

## Conventions

- **Repo first.** This repo is canonical. Cowork-side edits (create-skill, `save_skill`, direct cache
  edits) reach only the runtime cache and leave no git trace; reconcile them with
  `repo_first_check.py` before committing.
- **Single writer.** Stage explicit paths, never `git add -A` or `git commit -a`; split any commit whose
  `--stat` shows files you did not touch. Do git writes from a Code session, not a Cowork sandbox
  (see [`KNOWN_ISSUES.md`](KNOWN_ISSUES.md)).
- **Inline versioning.** Version in the H1, dated changelog in the body; older entries may move to a
  `versions/CHANGELOG-*.md` file inside the skill.
- **Supporting folders.** Prefer `references/`, `scripts/`, `templates/` and `assets/`, with `tests/` and
  `versions/` for files that must not ship, plus optional
  `PACKAGING-NOTE.md`, `INSTALLATION.md` or `SCHEDULED_TASK.md`.
- **Optional frontmatter.** `user-invocable: true` and `allowed-tools` are used sparingly (for example
  `deploy-site`, `tenant-email`, `lease-renewal-pipeline`); some skills carry `license` or `metadata`.
- **Backups.** `.backup-*` sidecars are gitignored mid-session rollback files; git history is the
  durable record.
- **Line endings.** Git stores LF; hooks and shell scripts are forced to LF and PDFs are binary.

## Retiring a skill

Never delete a skill.

1. Find what still depends on the skill, and repoint or tombstone every hit in the same commit:
   ```bash
   git grep -n -w "<skill>" -- . ':(exclude)<skill>' ':(exclude)_archive'
   ```
   Also check the live scheduled-task definitions on the local machine.
2. Archive under the dated name: `git mv <skill> _archive/<skill>_retired-YYYY-MM-DD`, with the
   reason in the commit message. The retired-skill guard recognizes only that exact pattern. Add a
   `Suite-Removed: <path>` trailer for any test suite it drops.
3. If it was a member of the retired `ora-operations-extensions` bundle, add it to the `RETIRED` map in
   `tools/test_build_plugin.py`.
4. Run both suites with zero `FAIL` and zero `SKIP` before committing.
5. Remove it from the [catalog](#skill-catalog).

Retired so far include `deal-screen`, `cap-rate-snapshot`, `market-comp-analyzer` and `underwrite`
(absorbed into `acquisition-underwriting` modes), `rent-comp` (absorbed into COMPS mode), `land` (absorbed into `merge-ready`),
`cash-position-monitor` and `insurance-climate-risk-comparison` (no recorded use), and
`census-acs-extract`, `re-operations`, `maintenance-analytics`, `conversation-archival`,
`code-debugging-optimizations`, `oxford-cc-strategic-audit`, `build-with-gate-reviews` and
`investor-relations`.

## Further reading

- [`CLAUDE.md`](CLAUDE.md): the short rule set an agent must follow before editing.
- [`KNOWN_ISSUES.md`](KNOWN_ISSUES.md): Cowork bridge, git lock and concurrent-writer workarounds.
- [`plugins/README.md`](plugins/README.md): why `plugins/` is empty and how bundles would work.
- [`docs/plans/`](docs/plans): dated skill-improvement and data-flow reviews.

**Recovery.** If a checkout is lost, clone `github.com/ZeOoba/ora-skills`. Local
`skill-audit-YYYYMMDD-HHMMSS/` snapshots under `~/.claude/backups/` are a fallback; re-exporting from
the Cowork skills UI is the last resort.
