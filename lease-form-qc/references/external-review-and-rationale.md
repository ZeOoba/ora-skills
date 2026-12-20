# lease-form-qc — External review intake and rationale (moved VERBATIM from SKILL.md, v2.12.3)
Moved VERBATIM from SKILL.md in the v2.12.3 core-first split; the governing core and the REFERENCE INDEX stay in SKILL.md. "Preventing recurrence" was rewritten in v2.12.4. Paths such as references/x.md are relative to the skill folder.

## External AI review intake (formalized v2.2)

When Gabriel supplies one or more external LLM reviews of ORA paper, run this protocol
(proven on the v2.2 reviews 2026-08-03 and the v2.4.1 ChatGPT/Grok/Gemini reviews
2026-08-04):

0. **Review-packet rule (added v2.3):** external AI reviews of ORA paper must be run on
   the master **and Exhibit B (Rules & Regulations) together** — never the bare master.
   Reviewers who see only the master report the operational package (roof, floor loading,
   exterior storage, plumbing, docks, utility capacity) as "missing"; this false finding
   recurred in both the 2026-08-04 v2.4.1 and v2.5 cycles. If a supplied review shows no
   awareness of Exhibit B, note it in the report and rule those points ALREADY DONE.
1. **Verify every factual claim against the document XML before ruling** — extracted
   text hides Word's numbering layer, footers and exhibit attachments; expect
   hallucinated defects (fake typos, "no numbering", "missing" provisions that exist).
2. **Screen every suggestion against the six ratified positions** — tenant-side edits
   (late-fee/default-rate reductions, entry notice, tiered holdover, audit rights,
   expense caps, SNDA-by-default, tenant self-help/offset, guaranty restructure) are
   rejected wholesale on landlord paper.
3. **Check whether the reviewer saw Exhibit B** — operational-package recommendations
   are usually already implemented there; rule them ALREADY DONE, not accepted.
4. **Rule each point** with the taxonomy AGREE / PARTIAL / REJECT / ALREADY DONE /
   FACTUALLY FALSE / DECISION GATE / COUNSEL PASS / DEFER-v3.0, one-to-two-sentence
   reasoning each, and verify quantitative claims (occurrence counts) directly.
5. **Route accepted edits** as asserted-count substitutions on the controlled master
   (never hand-edits to property templates), then rerun this QC and the
   masterlease-jurisdiction-rebase engine.

Reference adjudications (Claude Lease Project Outputs): 2026-08-04_MasterLease-v2.4.1_External-Review-Adjudication_Memo_v01.docx
(18 edits + 4 gate adoptions -> master v2.5) and 2026-08-04_MasterLease-v2.5_External-Review-Adjudication_Memo_v01.docx
(11 edits + Exhibit B v1.2 -> master v2.6; zero gates re-opened).

## Adjudicating external AI reviews of ORA paper (added v2.1)

Three external models reviewed template v2.2 on 2026-08-03. Lessons that generalize:

- **Verify every factual claim against the XML before acting.** Two models
  independently reported a "Demised Premisess" typo that does not exist anywhere in
  the document, and one claimed "no sections are numbered" when 35 Heading-1 sections
  carry style-based auto-numbering. External reviewers cannot see Word's numbering
  layer from extracted text and will hallucinate agreement with each other.
- **One real catch survived verification:** a numeric self-reference ("this Section 24
  shall be self-operative") broke when a section insertion shifted Subordination from
  24 to 25. Fix pattern: replace numeric self-references with "this Section" — now
  check F7.
- **Screen every suggestion against the ratified positions first.** Tenant-side edits
  (indemnity carve-outs for landlord negligence, entry-notice requirements, late-fee
  reductions, tenant self-help/offset, holdover reduction to 125–150%, landlord
  condition representations against as-is delivery) are drafted for the wrong client
  and are rejected wholesale on landlord paper.
- **Genuinely valuable additive material goes to the Rules & Regulations exhibit, not
  the lease body:** roof-penetration controls, exterior storage/trailer/container
  bans, truck parking, loading-dock rules, plumbing/floor-drain abuse, utility-capacity
  disclaimer, security and business-interruption disclaimers, CO/permits warranty,
  pest and mold responsibility. The lease already binds Tenant to promulgated rules;
  an exhibit keeps the form stable and lets rules evolve without re-papering.

## Why this exists

An audit on 2026-08-03 scanned six ORA-form leases spanning 2021–2026 (386 Morrison
08-2021, 410 Morrison 11-2022, 2822 Banwick 04-2025, 420 Morrison 10-2025, 2018
Zettler 02-2026, 388 Morrison 08-2026). Result: **each failed 34–36 of the
original 39 checks** (39 of 42 current checks for the 388 Morrison 08-2026 lease). Defects are
inherited from the base form, not introduced deal by deal. The SharePoint lease
library holds ~106 documents on this form.

Root cause: **cross-property contamination.** The Zettler building block (ZIP 43232)
was pasted into Morrison Road paper (correct ZIP 43213 — verified against Franklin
County Auditor parcel 010-208204, ZIPCD 43213, BLDGAREA 31,200) sometime between 2022
and 2025, and propagated forward. New leases were being spun from the last executed
lease rather than a controlled master, so every correction died with the deal it was
made on. The template now cites the county parcel number in the building description
— keep that pattern for every property.

## Preventing recurrence

Draft new leases from the current controlled template for the property and state. This section
names no current version, because versions go stale:

- **Which template, and how to fill it:** `lease-generation` (Hard rules; Procedure step 1).
- **Which master is current:** `masterlease-jurisdiction-rebase`, "Canonical master — the drift
  rule". Take the highest version in the property's own form line: the NNN line and the
  multi-tenant modified-gross line have separate masters (see its "`--all` by line").
- **Exhibit B (Rules and Regulations):** if the template already contains it, as the multi-tenant
  modified-gross short form does, use that one and attach nothing more. If the template only
  refers to it, attach the highest-version `ORA_MasterLease_ExhibitB_RulesAndRegulations` template
  from the root of `Business/Leases All properties/`, next to the masters, never from its
  `archive/`. Use the exhibit letter the template assigns.

Never copy the last executed lease. After filling tokens, run this QC
anyway — token fills introduce their own errors. **After inserting or removing any
section, re-verify every numeric cross-reference** — that is exactly how the v2.2
Section 24 defect was born.
