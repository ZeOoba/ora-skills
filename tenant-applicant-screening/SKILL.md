---
name: tenant-applicant-screening
description: "Use to screen an ORA lease applicant before drafting: application completeness, business verification, financial strength, landlord cost at risk, deposit and co-tenant terms. Triggers: tenant application, screen this applicant, is this tenant creditworthy. Existing tenants: tenant-intelligence."
---

# Tenant Applicant Screening (v1.0.1)

Turns an application into a one-page credit memo with a recommendation. Gabriel decides; this skill never approves, declines or contacts an applicant.

## Handling personal data
Applications contain licences and credit reports.
- Read files where they are. Never copy an SSN, licence number, birth date, home address or account number into a memo, Notion, HubSpot, a prompt to another agent or this repo.
- Judge the business, its finances and its use of the space. Never use race, religion, national origin, sex, age, disability, family status or a stand-in for one.
- A credit report on an individual is a consumer report under the Fair Credit Reporting Act (15 U.S.C. 1681 et seq.). Confirm a signed authorization is on file before relying on one. If a report contributes to a decline or worse terms, the applicant may be owed an adverse-action notice: stop and send the question to counsel.

## Sources
1. The application. The website form saves uploads to `Tenant Applications/<date>_<name>_<id>` in OneDrive and emails both principals. If the folder is missing, search the mailbox; if neither is found, ask for the file.
2. The state's business registry: legal name, status, formation date, officers.
3. Financial statements, tax returns or bank statements the applicant supplied. State which are audited, reviewed or self-prepared.
4. A prior-landlord reference. The form lists up to three; draft the request for Gabriel to send.
5. Public court and lien searches where free and official. Record what was searched, including empty results. A name match alone is not a finding.
6. The proposed deal: rent, recoveries, term, free rent, improvements and commission, from the LOI or Gabriel.

## Procedure
1. **Identity.** Match the legal entity across the application, registry and financials. A new or thinly funded entity is a finding: name who stands behind it.
2. **Use.** Check the intended use against zoning (`ora-flood-zoning-dd`), exclusives, parking, power and the lease form's hazardous-materials ban.
3. **Numbers.** Put each fact and its source in a JSON file next to the application and run `python scripts/screen_applicant.py input.json`; the fields are shown in `tests/test_screen_applicant.py`. INCOMPLETE means ask for the missing items, not estimate them.
4. **Judge.** ORA has no ratified credit cutoffs, so show the measures and explain them; never cite a pass mark. Cover occupancy cost against revenue, months of cash, profitability, time in business, and landlord cost not covered by the deposit. Compare with what it would cost to re-let the suite.
5. **Terms.** Follow `lease-form-qc` ratified positions 2 and 3: individuals join as joint-and-several co-tenants, never by guaranty, and the deposit is 1.0 to 3.0 months by credit. Record the reason for anything above 1.0. Less free rent or improvement money is often the better protection.
6. **Memo.** One page: recommendation (PROCEED, PROCEED WITH TERMS, DECLINE or NEEDS MORE), the three strongest facts for and against, terms, open items, and each figure's source and date.

After Gabriel's yes: `lease-generation`. Replies to the applicant: `tenant-prospect-qa`. Never state a credit reason in a message without counsel's review.

## Changelog
- v1.0.1 (2026-12-24): The identifier check also catches "driver’s license" with a curly apostrophe. No governor constant changed.
- v1.0 (2026-12-24): First version. Introduces no credit cutoff. No governor constant changed.
