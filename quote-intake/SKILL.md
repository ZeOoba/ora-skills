---
name: "quote-intake"
description: "Use when an ORA contractor quote, proposal, estimate, invoice or work order arrives for review or logging: review it, benchmark $/unit against the ledger, and write the Notion ledger row."
---

# Quote Intake (ORA Capex & Contractor Pricing Ledger) (v1.0)

One pass from document to ledger row. A review that ends without a ledger write is incomplete.

## Routing
- One proposal before signature: this skill, then vendor-management QC mode for contract terms.
- Two or more bids for the same scope: capital-bid-comparison for leveling, then this skill once per bid to log each.
- PCA / condition report: not this skill. Extract into the PCA register; consultant estimates never enter the ledger as prices.
- Snow, landscaping and other opex service quotes: this skill, Funding Class = Repair & Maintenance; never benchmarked against capex.

## Step 1. Load context (before analysis)
1. Read project doc `claude/STATUS.md` and `claude/RULES_AND_ENVIRONMENT.md` if the session has the project attached.
2. Query the Work Orders & Quotes Ledger (collection://9337142e-1fcc-4f4f-9cd6-46246a53d803) for the same property, vendor and System Code. Note any existing record for this document (dedupe on vendor + property + doc date + amount).
3. Query Scope Lines (collection://8d6759d9-9606-4dec-9faf-15672855e68c) for the same System Code with Include in Benchmark = Yes; compute n, median, min, max of Unit Price.
4. conversation_search for the property and vendor: earlier vetting and decisions must not be contradicted or redone.
5. Property Register (collection://24d6a531-f4b7-4c38-87fb-3b1be4a4f1f3): read Property Entity / LLC for the contracting-party check.

## Step 2. Read the document
- pdftotext -layout; if text is near-empty, rasterize (pdftoppm -r 130-150 -gray -png) and OCR (tesseract --psm 6) or view page images. Flag OCR-derived figures.
- Re-add every line: check line math against stated unit rates and the total.

## Step 3. Review output (in this order)
1. **Verdict:** sign / sign as amended / do not sign, one line why.
2. **Price:** total; $/unit using a stated or verified qty (PCA or cost seg qty only as a flagged cross-check); compare to ledger benchmark with n and tier (n=1 THIN, 2–4 LIMITED, ≥5 USABLE; THIN/LIMITED = directional only). Never compare to PCA consultant estimates or cost seg modeled costs as if they were prices.
3. **Scope:** gaps, exclusions, quantity conflicts.
4. **Contract terms:** Owner = correct property LLC (not PM, not an individual); COI + additional insured; permits; warranty (term, manufacturer, to whom); price validity; payment schedule and deposit; lien waivers; escalators; governing law.
5. **Ledger row** (Step 4) — report the URL.
6. **RFI / reply** as a draft. Outlook draft creation fails until Mail.ReadWrite is granted; then give copyable text. Never send.

## Step 4. Write the ledger
- **Record (Work Orders & Quotes Ledger):** Record title `Vendor — Property scope (doc ref)`; Property relation; Suite / Unit; Trade; System Code (Scope Lines select list only; blank if none fits); Record Type; Status (Draft / Quoted / Awarded only on signature, written owner approval or deposit / Superseded / Declined / Unknown on conflicting evidence); Quoted Total; Doc Date; Source Date; Source Type; Source Ref (file path or email subject + date); Bid Group ID (reuse or next BG-###); Funding Class (Unknown unless stated); Lease Recovery = Unreviewed; Confidence; Verified (Yes only if the full document was read); Scope Summary with key terms and $/unit.
- **Scope Lines:** one per priced line with stated qty + UOM. Price Basis matches status. Include in Benchmark = Yes only if scope-comparable, qty unambiguous, not superseded, and not LS/OTHER. Explain exclusions in Notes.
- **Updates:** if a record exists, update it; a re-price makes the old one Superseded. Do not delete rows.
- Blank beats inferred. Mark [inferred], [SPECULATIVE], [FORECAST].

## Step 5. Close
- Update `claude/STATUS.md` if a deadline, award or open item changed.
- Up to 5 workflow bullets if the session was substantive.

## Guardrails
- Never send to a counterparty; drafts only.
- Never blend contractor prices, PCA estimates and cost seg modeled values.
- Never mark Awarded/Completed from a forecast or a PM's say-so without a document or written approval.

## Changelog

- v1.0 (2026-12-12): First repo version, landed from the platform copy. No content changed.
