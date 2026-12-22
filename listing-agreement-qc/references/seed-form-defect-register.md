# Seed listing form — defect register

Form: a national brokerage's own listing agreement ("the seed form").

Two ORA engagements observed on this form:

| Engagement | Scope | Executed |
|---|---|---|
| Listing A | Sale + lease | Yes — Owner through Adobe Sign; broker by signature image outside the Adobe transaction |
| Listing B | Sale only | No, at the time of review |

Sentence-level diff of the two: **every sale-side clause is verbatim identical.**
The delta is confined to parties, property, dates, and the presence or absence of
the lease schedule.

---

## ORA markups already embedded in this form

These five are non-standard terms previously negotiated by ORA. They appear
in both agreements word-for-word. **Confirm each survives on every future
engagement** — their absence is a regression, not a new negotiation.

| Location | Protection |
|---|---|
| §5 Commission | 180-day tail, extendable only on monthly written evidence of live negotiations, hard-capped at 270 days aggregate |
| §6 Outside brokers | Co-broker split dispute may not delay Owner's negotiations; Owner's exposure capped at the Schedule amount |
| §7 Representation | Broker has no authority to execute any lease, amendment, renewal or extension; Owner signs everything |
| Schedule, Computation of Total Sales Price | Gross price = cash at closing + assumed / subject-to debt principal; seller paper at present value, discount rate determined **by Owner in good faith** |
| Schedule, Purchase Option | Option-consideration commission credited dollar-for-dollar at closing; no double compensation |

## Defects surviving in the form

Scanner IDs map to `scripts/listing_qc.py`; positions map to
`references/standing-positions.md`.

| ID | Defect | Sev | Listing A | Listing B |
|---|---|---|---|---|
| L1 | Two conflicting definitions of gross sale price | BLOCK | ✗ | ✗ |
| L2 | No excluded-prospect carve-out | BLOCK | ✗ | ✗ |
| L3 | No affiliate / involuntary-transfer carve-out | BLOCK | ✗ | ✗ |
| L4 | Automatic 12-month post-expiration holdover | BLOCK | ✗ | ✗ |
| L5 | No Owner termination right during the primary term | BLOCK | ✗ | ✗ |
| L6 | Tail list captures prospects "submitted by any party" | BLOCK | ✗ | ✗ |
| L7 | Prospect-list delivery not a condition precedent | BLOCK | ✗ | ✗ |
| L10 | Lease machinery surviving in a sale-only instrument | HIGH | n/a | ✗ |
| L11 | No negative covenant barring a lease commission | HIGH | n/a | ✗ |
| L12 | Blanket dual-agency consent, "timely" undefined | HIGH | ✗ | ✗ |
| L13 | No Ohio agency disclosure form referenced | HIGH | ✗ | ✗ |
| L18 | Gross price sweeps in "release of existing liabilities" | HIGH | ✗ | ✗ |
| L19 | No lender-consent / encumbrance acknowledgment | HIGH | ✗ | ✗ |
| L20 | Owner entity name inconsistent preamble vs signature block | HIGH | — | ✗ |
| L21 | Hyphenated address range against a single parcel ID | HIGH | ✗ | ✗ |
| L22 | Mixed automatic and manual section numbering | MED | — | ✗ |
| L23 | Retroactive commencement | MED | ✗ | — |
| L24 | Running header reads "A PROPOSAL FOR" | LOW | — | ✗ |
| L25 | Typographical (ZIP spacing, space before comma, "Each party represent") | LOW | ✗ | ✗ |

Totals: **Listing A 14/25, Listing B 18/25.**

## Exposure arithmetic

**Maximum engagement exposure.** Add the primary term, the automatic 12-month
holdover and the 270-day tail. On Listing B as drafted, a listing of well under a
year could bind Owner for more than two years.

**What an omitted exclusion costs.** The highest-probability buyer of a small
building is often a neighboring ORA tenant that has outgrown its suite. If ORA
sources that buyer itself and the prospect was never excluded, the full scheduled
commission is still owed: sale price x scheduled rate. Run that figure for the
listing under review and put it in the report.

## Structural notes

- **No redline record.** Both files arrive with the ORA markups baked in and zero
  `<w:ins>`/`<w:del>` elements. There is no way to see what moved off the broker's
  standard form without the standard form. Request and archive it (deal-folder
  checklist item 8).
- **Execution evidence.** An Adobe Sign Final Audit Report records only
  what passed through the Adobe transaction. On Listing A it shows Owner's
  e-signature and nothing after; the broker's signature is a graphic applied
  outside the transaction. The audit report alone does not evidence the broker's
  execution.
- **Diff is not a gate.** Two separate engagements produced an identical
  sale-side text. Comparing a new listing to the last executed one returns "no
  changes," which reads as clearance and is not. Run the absolute scan.
