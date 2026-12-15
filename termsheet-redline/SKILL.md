---
name: termsheet-redline
description: "Use when ORA counters on the other side's business-terms paper (renewal RFP, tenant or landlord proposal, term sheet, counterparty LOI .docx): tracked-change markup, cover email draft, round log. Triggers: redline their RFP, counter on their term sheet. Full lease/PSA redlines: legal-intelligence."
---

# Term-Sheet Redline (v1.0)

## BODY TRIGGERS

Full trigger and routing text moved from the frontmatter description to keep the skill listing within its size budget:

Use when ORA counters a broker's or counterparty's business-terms document on THEIR paper -- a lease renewal RFP, tenant or landlord proposal, term sheet, or counterparty LOI (.docx) -- by marking up their own document as tracked changes from a short change list, then drafting the cover email and logging the round. Trigger on redline their RFP, mark up the broker's proposal, counter on their term sheet, redline this proposal with our numbers, revise the redline with new rent, track changes on their LOI. NOT ORA's own lease paper (new leases use lease-generation; amendments use lease-addendum); NOT full lease, PSA or loan-document redlines (legal-intelligence, deal-execution); NOT ORA-issued LOIs (loi-generation); NOT deciding the renewal terms or modelling them (lease-renewal-pipeline and its renewal_economics.py reference script). Draft only: the cover email is never sent without Gabriel's in-turn confirmation.

Turns a list of business-term changes into a tracked-changes redline of the counterparty's own Word document, author "Oxford Realty Advisors". Built from a renewal negotiation in which the same broker RFP was redlined three times in one day; `scripts/termsheet_redline.py` reproduces the hand-built final redline exactly.

## Procedure

1. **Read the deal's decision log first** (`deal-decision-log`). The opening and the walk-away floor for each term are set together, at least USD 0.50/SF apart, before any drafting. Floors never appear in the document.
2. **Check the mailbox** (M365 search on the broker and tenant names) for anything sent or received since the last round. Principals often email the broker directly between rounds.
3. **Read the counterparty document**: `pandoc -t plain IN.docx`. Note how it defines terms -- for example, whether months "abated outside of the lease term" are already counted inside the stated term.
4. **Model the options** with `lease-renewal-pipeline/references/renewal_economics.py` when rent, free rent or term changes, so every number in the cover email is computed.
5. **Write the change list** `changes.json`. Push back only on essentials (Gabriel's standing rule): mark only provisions that protect against real loss and accept everything else as written. Relationship lines (sale interest, which option ORA prefers) go in the cover email, not the term sheet.

   ```json
   [{"old": "11.00", "new": "13.00", "context": "11.00 PSF NNN"},
    {"old": "Five (5) months", "new": "Two (2) months", "context": "Seven (7) Years Five (5) months"},
    {"old": "", "new": " Added sentence.", "context": "written notice to landlord."}]
   ```

   - `old` is the text to strike (empty for a pure insertion); `new` is the replacement (empty for a pure deletion).
   - `context` is unique text in the same run as `old` (defaults to `old`). For an insertion the new text goes right after `context`.
   - Matching is case-sensitive and must hit exactly one run. The script stops on zero or several matches; widen `context` until it is unique.
6. **Run it** from the skill folder, keeping the counterparty file in its own directory:

   ```bash
   DOCX=<path to the docx skill>            # supplies merge_runs.py, validate.py, accept_changes.py
   python3 -I scripts/termsheet_redline.py IN.docx changes.json OUT.docx --merge-runs "$DOCX/scripts/merge_runs.py"
   python3 "$DOCX/scripts/office/validate.py" OUT.docx --original IN.docx --author "Oxford Realty Advisors"
   python3 "$DOCX/scripts/accept_changes.py" OUT.docx clean.docx && pandoc -t plain clean.docx
   ```

   Validation must pass and the accepted text must read correctly. Render page 1 to an image and look at it.
7. **Name and file**: `RFP-Redline_[Property][MMDDYYYY]v##.docx` in the property folder `\outputs\`. Every change is a new version number; earlier versions stay (move to `/archive/`, never delete).
8. **Draft the cover email** as a reply on the counterparty's thread: one line per option, the stated preference, and anything kept out of the term sheet. Draft only.
9. **Update the decision log**: document index (new version CURRENT, prior SUPERSEDED), current position, and one line in the round log.

## Limits

- One change edits text inside a single run. If `old` crosses a formatting boundary (part bold, part not), split it into two changes or edit the XML by hand.
- Strikes and inserts text only. Comments, new paragraphs and table rows go through the docx skill.
- In Word's markup view a long insertion in a tab-aligned line can wrap to the left margin; the accepted view lays out normally.
- `--no-merge-runs` skips run merging. Use it only for documents generated with one run per paragraph (tests); broker documents need merging.

## Changelog

- v1.0 (2026-12-01): initial version. Script and unittest suite (`tests/test_termsheet_redline.py`) moved into the repo from an inline copy in the first draft of this skill. NO change to scored or governor constants.
