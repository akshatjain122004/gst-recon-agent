# 0011 — Carry-forward, mismatch pairs and duplicates

**Status:** design decision. Code: `app/recon/exact.py` (carry-forward), `app/recon/classify.py`, `app/recon/engine.py`. Confirm the open points with a CA.

**Carry-forward**
- A book invoice can match a 2B row from a **later** period: the supplier filed late. It needs the same rules as an exact match. The status is `matched` with method `carried_forward`, and both periods are recorded (`partner_period`).
- A 2B row from an **earlier** period never *matches* a later book row. Interim answer B8 (decision 0014): they're paired as `probable_match`, method `carried_forward`, because the ITC may already have been claimed from that 2B.
- A same-period match beats a carry-forward.

**Mismatch pairs** (same supplier GSTIN, document type, **same period**, compatible number):
- Amounts within tolerance, dates further apart → `date_mismatch`.
- Taxable value or any tax head outside tolerance → `amount_mismatch`. The date isn't checked.
- These rank below every match and the GSTIN check:

  ```
  exact > carried forward > tax head > fuzzy > GSTIN > date > amount > probable
  ```

- **Across periods** (interim answer B9, decision 0014): a late-filed invoice with other amounts is `amount_mismatch` (other date: `date_mismatch`), method `carried_forward`. Cross-period review pairs rank below every same-period pair.

**Duplicates are set aside before pairing.** A row repeats an **earlier** row on the same side (in any period) when it has:
- the same GSTIN and document type;
- a compatible number;
- every amount within tolerance;
- a **date within tolerance**.

Interim answer B3 (decision 0014): **the whole group is held.** Every copy gets `duplicate_in_books` / `duplicate_in_2b` with no partner, and so does the row on the other side that the first copy would have paired with. Input order never decides which copy is claimed.
- **Why before pairing:** an invoice booked in September, booked again in October, and filed late in October's 2B. If pairing came first, the October copy would take the match and September would show as `missing_in_2b`, hiding a possible double ITC claim. Now all three rows are held for review.
- **Why the date check:** a supplier whose numbering restarts each FY can issue the same number for the same amount a year later (rent, AMC). That's a real invoice, not a duplicate.

**Results on the synthetic datasets:** 100% correct status and partner on `easy`, `realistic` and `nasty`, with 0 false matches. This only shows agreement with our own answer-key rules (decision 0004). It isn't evidence about real data: re-measure against real masked files (Phase −1.2) and in the pilot (Phase 11).
