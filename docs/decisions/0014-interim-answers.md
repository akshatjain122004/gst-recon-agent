# 0014 — Interim answers to the CA interview sheet (NOT a CA's answers)

> **Superseded in part by 0015** (first real CA answers, 11 Dec 2026). Where they differ, 0015 wins.

**Status:** interim. On 9 Dec 2026 the questions on the CA interview sheet were answered by an AI-generated desk review (ChatGPT, writing "as a CA" and citing the CGST Act, the CGST Rules, GST portal FAQs and rate notifications). **No CA has confirmed any of it.** Until one does, every decision below stays provisional and these answers just replace our own guesses. The PDF is kept outside the repo.

- **Parts A and E (firm profile, pilot, price) are hypothetical.** They aren't interview data: they don't count towards Phase −1 interviews, the baseline or willingness to pay.
- **Parts B–D (rules)** are used now, because each is the same as or more conservative than the guess it replaces. None of them can create a new `matched`.

## Applied in code

| # | Answer (short) | Change | Where |
|---|---|---|---|
| B1 | *(Replaced by 0015: same calendar month.)* `matched` needs the exact supplier invoice date. ±3 days only proposes a candidate. | Any date difference → `date_mismatch`. 3 days remains the candidate window for fuzzy pairs and duplicates. | `defaults.MATCH_DATE_DAYS = 0`, `exact.py`, `classify.py` |
| B3 | Mark the entire duplicate group and hold its 2B record. Input order must never decide which copy is claimed. | Every copy, plus the row its first copy would pair with, gets `duplicate_in_*` with no partner. | `engine.py`, `classify.py` |
| B6 | One letter off in a prefix (`INVKOL/45` vs `INVKQL/45`) → review. A prefix can mean a branch or series. | The fuzzy pass never returns `matched`: those pairs are always `probable_match`. | `fuzzy.py` |
| B8 | Booked after its 2B month → pair it, but check it wasn't claimed from that 2B already. | Book period later than 2B period → `probable_match`, method `carried_forward`. | `classify.py` |
| B9 | *(Reversed by 0015: kept apart.)* Filed late **and** the amount differs → link across months and flag the amount. | Book period earlier than 2B period → `amount_mismatch` (or `date_mismatch`), method `carried_forward`. | `classify.py` |
| C5 | `itcavl = N`: keep the match and exclude the ITC. Ask for an amendment only if the supplier reported it wrongly. A correctly charged out-of-state hotel stay stays blocked. An amendment can't revive a 16(4) expiry. | Rewrote the `rsn` P and C wording (EN/HI). | `gstr2b_fields.ITC_REASONS` |
| D1 | Tobacco and pan masala: 28% + cess from 22 Sep 2025 to 31 Jan 2026. From 1 Feb 2026: 40% (biris 18%), cess nil. | 28% stays a warning, which now says where it's still legal and until when. | `gst_rates.SPECIAL_RATES` |
| D2 | 12% still applies to flats in ongoing projects under the legacy option (SAC 9954, entry 3(ie)). | 12% stays a warning, which now names that use. | same |

New synthetic error types cover B8 and B9: `late_booking` and `late_filing_amount_diff`. The answer keys follow decision 0004. After the change, `easy`, `realistic` and `nasty` all score 100%, with 0 false matches. Mutation checks: letting a late-booking pair be `matched` gives 22 false matches on `nasty`.

## Agreed with what the code already does

| # | Answer | Today |
|---|---|---|
| B2 | ±₹1 per head (taxable, IGST, CGST, SGST, cess), never offset between heads | Same |
| B4 | `45` vs `45A` are different identifiers; never auto-matched | `probable_match` (review) |
| B5 | `12/0045` ≠ `120045` | Never paired |
| B7 | Late-filed invoice → link to the later 2B and record both periods | `matched`, `carried_forward`, `partner_period` |
| B10 | Same PAN, other GSTIN → `gstin_mismatch`; hold the claim | Same; never `matched` |
| C3 | No standalone "safe minus credit notes" figure | Not computed |
| C7 | Missing in 2B → hold the credit; claim once it appears, before the 30 Nov cut-off | `at_risk`, carry-forward next month |
| D3 | A late-reported old invoice keeps its old rate (section 14) | Rates by invoice date |
| D4 | Tally "Date" is the voucher date; the supplier invoice date is a separate field | The mapper already prefers a bill-date column and says so when only the voucher date exists (0006) |
| D5 | An out-of-month date warns, never blocks | Warning |
| D6 | Hold a malformed GSTIN from matching; everything else warns | Same |

## Not built yet (recorded for later phases)

- **C1**: a 2B credit note that isn't in the books should be booked, and its reduction reflected in 3B. Today it's in review. A "book this note" action is part of the Phase 4 review screens.
- **C2**: for a mismatch, show books, 2B, the signed variance and the reviewer-approved ITC per head, not just one figure. → Phase 4 dashboard and export.
- **C3**: show a bridge from gross eligible ITC through credit notes and reversals to the proposed 3B figure. → Phase 4/10.
- **C4**: an RCM liability list built from books, expense ledgers and imports of services, not only 2B. Report it in 3B table 3.1(d), with ITC in 4(A)(2)/(3). Needs data we don't import yet.
- **C6**: an IMS action list (accept / reject / pending), with a reason, evidence, approver and deadline for each document. Since Oct 2025, credit notes can be kept pending only until the next 3B due date, then they're deemed accepted.
- **C7 / "anything else"**: track the 16(4) deadline (30 Nov after the FY), the 180-day payment rule, and an invoice-level history of claims, reversals and reclaims. A re-upload must never create a second claim.
- **D4**: when only the voucher date exists, mark the supplier-date check as unresolved instead of comparing voucher dates. With B1 this can only produce extra `date_mismatch` (review), never a false `matched`, so it waits for a real Tally export.
- **B3**: legitimate item/ledger splits of one voucher should be added together, not called duplicates. Needs a real Tally export to see how splits appear.

## Still to confirm with a real CA

All of B1–D6. The ones that change the most:
1. **B1**: does a zero-day date rule hold up on real books? Voucher dates differ from bill dates, so most rows could end up in review.
2. **B3**: is holding the whole duplicate group (including the 2B row) too much review?
3. **B8**: should a late booking be `probable_match`, or does it need its own status?
