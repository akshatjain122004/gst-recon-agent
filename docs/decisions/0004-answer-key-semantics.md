# 0004 — Expected statuses in the synthetic answer keys (PROVISIONAL)

**Status:** provisional. These rules define what the Phase 3 engine is graded against. Revisit once a CA answers the open GST questions (Phase −1.4).

Defaults live in `app/recon/defaults.py` (amount tolerance ±₹1 per head, date tolerance **3 days**). The generator and the engine both read them.

| Error / trap | Book row | 2B row |
|---|---|---|
| none | `matched` ↔ 2B | `matched` ↔ book |
| supplier didn't file (dropped from 2B) | `missing_in_2b` | — |
| not booked (dropped from books) | — | `missing_in_books` |
| number written differently, still compatible | `matched` | `matched` |
| rounding (≤ ₹1 on taxable / each head) | `matched` | `matched` |
| real amount difference | `amount_mismatch` ↔ 2B | `amount_mismatch` ↔ book |
| booked twice | first voucher `matched`, later one `duplicate_in_books` (no partner) | `matched` ↔ first voucher |
| reported twice in 2B | `matched` ↔ first 2B row | first `matched`, second `duplicate_in_2b` (no partner) |
| other GSTIN of the same PAN (branch) | `gstin_mismatch` ↔ 2B | `gstin_mismatch` ↔ book |
| one-character GSTIN typo (client sheets only) | no match status; import flag `invalid_gstin`, excluded from matching | `missing_in_books` |
| date shift ≤ tolerance | `matched` | `matched` |
| date shift > tolerance | `date_mismatch` ↔ 2B | `date_mismatch` ↔ book |
| IGST in one file, CGST+SGST in the other (same total) | `tax_head_mismatch` ↔ 2B | `tax_head_mismatch` ↔ book |
| late filing (in next period's 2B) | `matched` ↔ next period's 2B row, method `carried_forward` | `matched` ↔ book |
| out-of-state supplier charging CGST+SGST | `matched` | `matched`, ITC `not_eligible` (rsn `P`) |
| **trap** near-twin (consecutive numbers, same amount) | `missing_in_2b` | `missing_in_books` |
| **trap** FY collision (`INV/24-25/0045` vs `INV/25-26/0045`) | `probable_match` ↔ 2B | `probable_match` ↔ book |
| **trap** series collision (`A45` vs `B45`) | `probable_match` ↔ 2B | `probable_match` ↔ book |

**Notes**
- "First" means lower voucher number (books) or earlier in the 2B file. This matches the engine's tie-break (lower id first).
- Traps are different real invoices. `probable_match` never counts as matched, so it's not a false match. Pairing a trap as `matched` is.
- Each invoice gets at most one error, so expected statuses stay unambiguous.

**Open questions for a CA**
- What date tolerance do firms actually use (question 4)?
- Should a booked-twice invoice show both rows as duplicates instead of matching the first?

**How the harness grades (`app/recon/evaluate.py`, phase 3.2)**
- A row is **correct** when status *and* partner equal the key. Rows held back at import (`import_flag`) are correct only if the engine never saw them and gave no status.
- A **false match** is any row the engine marks `matched` whose expected status isn't `matched`, or whose partner differs. CI fails on any false match on any dataset.
- **Contract problems** also fail CI: a row with no result, two results, or an id not in the key.
- ITC eligibility is counted separately (`ITC wrong`), not part of accuracy. `expected_method` is not graded: partners already show carry-forward pairs across periods.
- The 95% accuracy floor on `nasty` is switched on (`ENFORCE_ACCURACY`) once the engine is complete in 3.5.
