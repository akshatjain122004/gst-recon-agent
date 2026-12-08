# 0013 — ITC summary (PROVISIONAL)

**Status:** provisional. Code: `app/recon/summary.py`. Confirm the open points with a CA (Phase −1.4, question 5).

**Counting rules**
- **Each document is counted once, in one period.** A pair (matched, mismatch or probable) is valued on its **2B row** and counted in the **2B row's period**. An unpaired row is valued on itself and counted in its own period. A test re-adds every bucket from its rows, exactly in `Decimal`, and checks that every row is in exactly one bucket of one period.
- **Carried-forward invoices count in the 2B month.** An invoice booked in September and filed late into October's 2B is safe in **October**. September's summary no longer lists it as at risk once October's 2B is in.

**Buckets**

| Bucket | Rule |
|---|---|
| safe | `matched` **and** ITC eligible (`itcavl = Y`, not reverse charge, not a credit note) |
| not eligible | `matched`, `itcavl = N`. Shows the `rsn` reason in plain words with the action (English/Hindi, from `gstr2b_fields.ITC_REASONS`). An unknown code gets a fallback asking staff to check before claiming. |
| reverse charge | `matched`, `rev = Y`. A separate total: the buyer pays this tax. |
| credit notes | `matched` credit notes. Amounts stored positive; they reduce ITC. |
| at risk | `missing_in_2b` invoices and debit notes |
| review | everything else, by match status |

- **Unsure means not safe.** Anything not explicitly `matched` and eligible stays out of "safe". This includes `probable_match`, which never counts until a user accepts it.
- **A book credit note missing from 2B goes to review, not "at risk".** A missing credit note reduces nothing yet, so there's no ITC at risk.

Interim answers (decision 0014): C3 agrees, so no net figure. C1, C2 and C4 call for more than this summary shows: booking omitted credit notes, showing books, 2B and variance per head, and an RCM list beyond 2B. These are recorded for Phase 4 and later.

**Open questions for a CA**
1. **2B credit notes with no partner in the books** (`missing_in_books`) are in review today. Do they still have to be reversed in 3B, so they should count in "credit notes"?
2. **Mismatch pairs are valued on the 2B side.** For an `amount_mismatch`, should the dashboard show the smaller of the two, or both?
3. **Is a net figure useful** ("safe minus credit notes")? It isn't computed yet, to avoid a figure that looks claimable but isn't confirmed.
4. **Reverse-charge ITC:** today it's counted when matched in 2B. Should RCM supplies that aren't in 2B (unregistered suppliers, imports of services) be included too? Those aren't in the books data we import yet.
