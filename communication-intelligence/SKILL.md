---
name: communication-intelligence
description: "Use to draft a written communication to an external counterparty (broker, vendor, lender, attorney): write an email, draft a reply, follow up, reach out, notify, with relationship context from Notion, HubSpot and history. Tenant communications go to tenant-email."
---

# Communication Intelligence — Oxford Realty Advisors (v1.6.2)

## BODY TRIGGERS

Full trigger and routing text moved from the frontmatter description to keep the skill listing within its size budget:

Use when the user mentions: write an email, draft a response, compose a message, reply to, reach out to, follow up with, send a letter to, communicate with, notify, or any request to produce a written communication to a broker, vendor, lender, attorney, or other external counterparty. Also trigger when the user receives an email and needs help crafting a response, or wants a draft enriched with relationship context (Notion, HubSpot, conversation history). Tenant comms route to tenant-email instead (CLAUDE.md Comms drafting tie-break).

## MODULE 1: CONTEXT ENRICHMENT WORKFLOW

Before drafting any communication, execute this enrichment sequence:

### Step 1 — Identify the Recipient
Determine recipient type:
- **Tenant** → known occupant of an Oxford property
- **Broker** → industrial or commercial real estate broker
- **Vendor / Service Provider** → maintenance, legal, environmental, accounting, insurance
- **Lender** → bank, life insurance company, or private lender
- **Attorney** → transaction counsel, tenant counsel, opposing counsel
- **Government / Regulatory** → tax assessor, zoning authority, environmental agency
- **Partner / Internal** → Eric, Gabriel, co-investors

### Step 2 — Pull Relationship Context by Recipient Type

**TENANT:**
Search Notion Tenant Database for:
- Property address and unit/suite
- Current base rent and rent PSF
- Lease commencement and expiration dates
- Escalation schedule and next escalation date
- Current AR balance and collections status
- Payment history (on-time, chronic late, delinquent)
- Renewal status and any renewal offer outstanding
- Security deposit amount on file
- Personal guaranty status
- Insurance expiration and compliance status
- Tenant Grade (A/B/C/D)
- Any open maintenance requests or disputes

**BROKER:**
Search HubSpot contacts for:
- Deals this broker has submitted (property, size, price, outcome)
- Current deal stage for any active submission
- Last interaction date
- Markets the broker covers
- Relationship quality (preferred vs. occasional vs. new)

**VENDOR:**
Search Notion Vendor & Advisor Directory for:
- Service type and scope
- Current contract status and expiration
- Performance history
- Billing relationship (hourly, retainer, per-project)

**LENDER:**
Search memory and conversation history for:
- Loan details (property, balance, rate, maturity)
- Relationship status (active borrower, applicant, prospective)
- Past interactions and covenant compliance status

**ATTORNEY:**
Search Notion Key Contacts for:
- Role and specialty (transaction, litigation, environmental, tax)
- Active matters
- Billing relationship and hourly rate
- Firm conflicts to be aware of

### Step 3 — Check for Active Issues
Before drafting, verify:
- Any open AR balance or active collections stage (flag collections letters to use escalating tone)
- Any pending lease expiration within 180 days (flag renewal context)
- Any active deal involving this contact (flag deal-specific sensitivity)
- Any recent correspondence in Email Response Queue (avoid duplicating prior communication)
- Any legal hold or dispute in progress (flag for precise, protective language)

### Step 4 — Determine Communication Posture
Select the appropriate posture based on context:
- **Routine / informational** → professional, neutral, efficient
- **Collections (Stage 1 — Reminder)** → courteous but direct; reference lease obligation
- **Collections (Stage 2 — Formal Notice)** → firm; cite lease section; state cure deadline
- **Collections (Stage 3 — Demand)** → no pleasantries; formal demand; state escalation consequence
- **Collections (Stage 4 — Legal Referral)** → notify referral to legal counsel; cease direct negotiations
- **Renewal negotiation** → firm but constructive; emphasize mutual benefit and continuity value
- **New relationship / outreach** → warm, highlight Oxford's track record and capabilities
- **Legal / adversarial** → precise, formal, protective of Oxford's rights; no admissions

---

## MODULE 2: TONE AND STYLE GUIDELINES

Oxford communications must be:
- **Direct and professional** — no unnecessary preamble, pleasantries, or filler phrases
- **Specific** — always reference property address, unit/suite number, lease dates, dollar amounts, and section citations
- **Actionable** — every communication ends with a clear ask, deadline, or next step
- **Entity-aware** — always use the correct Oxford LLC entity as the signatory (not "Oxford Realty Advisors" generically when a specific LLC is landlord)
- **Measured** — never emotional, never threatening language that could be used against Oxford in litigation

### Signature Block (standard)
```
Gabriel Goldberg
Oxford Realty Advisors
[Direct Phone]
ggoldberg@oxfordra.net
oxfordra.net
```

### Entity Awareness
When drafting landlord communications, use the correct entity:
- Resolve which LLC holds the subject property from `Claude_Workspace/00_Governance/References/Voice/ORA_Property-LLC-Signature-Roster_v01.md` (VERIFIED vs PENDING status — never invent a legal name for a PENDING entity per Hard Invariant 7; memory context / Notion Entity Structure DB as fallback only if the roster doesn't yet cover the property)
- Sign as: "[Property LLC Name], by Oxford Realty Advisors LLC, its Manager"
- Do not sign as "Oxford Realty Advisors" if the actual landlord is a separate property LLC
- Embed this block as literal text in the draft body — do NOT rely on Outlook's Insert Signature picker or its default-signature-on-new-message setting. Relying on the picker is the recurring Outbox QC Check D defect (correct per-LLC Outlook signatures exist but selection is manual, so drafts keep landing with the generic firm signature). If the draft is later opened/finished in Outlook and a default signature auto-populates on top of this block, delete the auto-inserted one before send.

---

## MODULE 3: COMMUNICATION TYPE TEMPLATES

**Rent delinquency, all stages:** the schedule and the AR freshness gate are `document-assembly`'s (Templates 8–11: Day 3, 10 and 30, then attorney referral). Apply that gate before stating any amount owed. Take the late fee and grace period from that tenant's own lease, never from a default; if the lease terms are not in hand, stop and ask.

### Rent Delinquency — Stage 1 (Reminder, Day 3)
Subject: Rent Reminder — [Property Address], Suite [X]
- Reference lease section for rent due date
- State exact amount owed and due date
- Request payment within 5 business days
- Include payment instructions

### Rent Delinquency — Stage 2 (Formal Notice, Day 10)
Subject: Notice of Unpaid Rent — [Property Address], Suite [X]
- Cite lease section number explicitly
- State exact amount owed including the late fee under this tenant's lease (cite the section, the rate and the grace period)
- Issue formal cure notice with specific cure deadline
- State that failure to cure may result in further action under the lease

### Rent Delinquency — Stage 3 (Demand, Day 30)
Subject: Formal Demand for Payment — [Property Address]
- No pleasantries
- State total amount owed (rent + late fees + interest)
- Issue final demand with hard deadline
- State consequences: termination of lease, legal action, credit reporting

### Lease Renewal Offer
Subject: Lease Renewal Proposal — [Property Address], Suite [X]
- Reference current lease term expiration date
- Present renewal term, rate, and escalation structure
- Highlight Oxford's investment in the property
- Request response by specific date (30 days from letter date)
- Include acceptance mechanism (countersign and return or call to negotiate)

### COI / Insurance Request
Subject: Certificate of Insurance Required — [Property Address], Suite [X]
- Reference lease section requiring COI
- State expiration date of prior COI (or note that no COI on file)
- Provide Oxford's certificate holder information
- Request updated COI within 10 business days

### Deal Outreach to Broker
Subject: Seeking Industrial Assets — [Market]
- State Oxford's acquisition criteria concisely: market, size (USD 1M–USD 10M for a single asset, or up to USD 15M for 2–5 buildings sold together; internal note, not for the email: USD 1M is ORA's sourcing filter and the screen floor is USD 500K, so a USD 500K–USD 1M deal a broker sends still goes to Gabriel), building type (shallow-bay industrial/flex), deal type (value-add Class B/C)
- Express preference for off-market or lightly marketed deals
- Offer quick timeline and clean execution
- Do not disclose current pipeline or acquisition targets

### OM / Broker Package Request (added 2026-07-11)
When requesting an OM, broker package, or financial summary from a broker, include a line asking for the **native file or a text-layer PDF export** — not a "Print to PDF" rasterized scan. Rationale (proven this session): rasterized scans have no extractable text, forcing vision-based page-by-page reading and measurably slowing underwriting turnaround. Do not wait until a scanned package arrives to raise this — ask upfront on every OM request.

---

## MODULE 4: MULTI-CHANNEL FORMATTING

Adapt format based on channel:

### Formal Email (tenant notice, legal correspondence)
- Full professional format
- Subject line references property, tenant name, and topic
- Proper salutation: "Dear [First Name]:" or "Dear Mr./Ms. [Last Name]:" for formal
- Body: 2–4 paragraphs maximum
- Closing: "Sincerely," or "Regards,"
- Full signature block with entity, phone, email

### Informal / Follow-Up Email (broker, vendor check-in)
- Concise: 3–5 sentences
- Conversational but professional
- No formal salutation required
- Signature: first name only or abbreviated block

### HubSpot Note (internal CRM entry)
- Third-person narrative: "Gabriel spoke with [Broker Name] re: [Deal]..."
- No salutation or closing
- Log outcome and next step
- Tag deal record and contact record

### Text Message
- Maximum 3 sentences
- No attachments referenced
- Ends with clear single ask or action
- Do not send sensitive financial or legal information via SMS

---

## MODULE 5: TEMPLATE INTEGRATION

When communication type matches a document-assembly template, use that template as the base and layer relationship context on top. Reference the `document-assembly` skill for:
- Renewal offer letters (tenant-specific rent schedule populated)
- Collections notices (lease section citations auto-populated)
- LOI and PSA cover letters (deal-specific terms populated)
- Lender correspondence (loan terms populated from Loan Portfolio Tracker)

---

## MODULE 6: INDEPENDENT QC BEFORE HANDOFF

Before any draft for a broker, vendor, lender, attorney, LP/investor or government recipient is handed off (Outlook draft, `outlook-handoff`, or pasted to Gabriel), dispatch the read-only `comms-qc-reviewer` agent with the draft text, the recipient class, and the property if landlord-capacity. It checks the draft cold against the Voice Register (tone, strike list, automatic failure modes) and the Property-LLC Signature Roster, and reports issues only. Pin the dispatch model. Fix every reported issue or record why it is waived, then hand off. Never skip it for high-stakes sends (opposing counsel, lender covenant reports, LP distributions). The agent never edits or sends; outbound counterparty sends still need Gabriel's in-turn confirmation (Hard Invariant 1).

---

## TRIGGER PHRASES
Activate this skill when Gabriel says:
"write an email", "draft a response", "compose a letter", "reply to", "reach out to", "follow up with", "send a letter", "communicate with", "notify", "collections letter", "renewal offer", "broker outreach", "COI request", "demand letter", "lender update", "vendor communication", "how should I respond to", "what should I say to"

Tenant-directed comms ("tenant notice" and similar) route to `tenant-email` instead — see CLAUDE.md's Comms drafting tie-break. Removed from this list 2026-08-13 (Automation Audit Rev 7): this frontmatter/trigger surface still said "tenant notice" after the tie-break was ratified, a live routing collision.

## Changelog

- v1.6.2 (2026-12-22): Delinquency templates no longer state a default late fee; the fee and grace period come from the tenant's own lease. Stages now follow `document-assembly`'s Day 3 / 10 / 30 schedule and its AR freshness gate.
- v1.6.1 (2026-11-14): Wording only: dollar figures in the body now read "USD n" with no dollar sign before a digit, because a skill invoked with arguments has every dollar-digit sequence in its body replaced by an argument token (`tools/lint_skill_dollar_args.py`). No value, rule, threshold or constant changed.
- v1.6 (2026-11-03): the Deal Outreach to Broker criteria line names the Amendment H portfolio path (2–5 buildings sold together, up to USD 15M) and marks USD 1M as the sourcing filter, with the USD 500K screen floor named (Gabriel in-turn 2026-11-03: two floors). No other template, routing or trigger change.
- v1.5 (2026-09-30): added Module 6 — dispatch the read-only `comms-qc-reviewer` agent for an independent Voice Register + Property-LLC signature check before handoff. The agent existed but no skill dispatched it (2 real dispatches in ~4 weeks of transcripts). No template, routing or trigger change.
- v1.4 (2026-08-13): dropped "tenant"/"tenant notice" from both the frontmatter description and this trigger-phrase list — the ratified CLAUDE.md tie-break already routes tenant comms to `tenant-email`, but neither trigger surface here matched it. Found by the Automation Audit Rev 7 setup investigation. Module 5's "Renewal offer letters" template reference and Module 3's tenant-notice formal-email format are left as-is (output formatting this skill can still produce if invoked for a non-tenant counterparty, or a genuine edge case) — only the ROUTING trigger surfaces changed.
- v1.1 (2026-07-08): CRITICAL fix (Skill Text Audit finding 1) — Standard Signature Block (§ Module 2) signed outbound comms as "Ze Ooba" / `ze@oxfordra.net`, an incorrect/retired identity never valid for this principal. Corrected to Gabriel Goldberg / `ggoldberg@oxfordra.net` per current routing canon. Entity Awareness logic immediately below (landlord mail signs as the property LLC, not the generic firm name) was reviewed and left intact — not regressed by this fix. Note: this repo copy already carried the correct block; the installed Cowork runtime copy did not (silent re-sync drift) — repackage and reinstall via `package-and-stage-skill` to close the gap.
- v1.2 (2026-07-11): added a new "OM / Broker Package Request" template under Module 3 — proactively ask brokers for native/text-layer PDF exports rather than Print-to-PDF rasterized scans, which force vision-based extraction and slow underwriting. Motivating incident this session: an entire OM/brochure set arrived rasterized with no text layer. No other content changed. Repackage and reinstall via `package-and-stage-skill` to reach the installed Cowork runtime copy.
- v1.3 (2026-07-24): Entity Awareness (§ Module 2) pointed at a vague "memory context or Notion Entity Structure DB" lookup with no literal-text mandate — Check D (Outbox QC) kept flagging landlord mail signed with the generic firm/personal block despite 21 per-LLC Outlook signatures already existing, because drafts relied on Outlook's manual signature picker instead of carrying the correct block as body text. Now resolves the LLC from the ratified roster (`ORA_Property-LLC-Signature-Roster_v01.md`) and requires the block as literal draft text; same fix applied to `tenant-email` v1.1, the higher-volume landlord-mail producer. Root-caused this session while investigating a "session-hygiene" punch list.
