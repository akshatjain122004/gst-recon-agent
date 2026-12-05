# 0011 — Carry-forward, mismatch pairs and duplicates

**Status:** design decision. Code: `app/recon/exact.py` (carry-forward), `app/recon/classify.py`, `app/recon/engine.py`. Confirm the open points with a CA.

**Carry-forward**
- A book invoice can match a 2B row from a **later** period: the supplier filed late. It needs the same rules as an exact match. The status is `matched` with method `carried_forward`, and both periods are recorded (`partner_period`).
- A 2B row from an **earlier** period never matches a later book row.
- A same-period match beats a carry-forward.
- **Open (CA):** should a book invoice booked *after* its 2B month match too? (For example, booked in October but reported in September's 2B.) Today it shows as `missing_in_2b` + `missing_in_books`.

**Mismatch pairs** (same supplier GSTIN, document type, **same period**, compatible number):
- Amounts within tolerance, dates further apart → `date_mismatch`.
- Taxable value or any tax head outside tolerance → `amount_mismatch`. The date isn't checked.
- These rank below every match and the GSTIN check:

  ```
  exact > carried forward > tax head > fuzzy > GSTIN > date > amount > probable
  ```

- Not done across periods: a late-filed invoice whose amount also differs shows as missing on both sides. **Open (CA):** pair those as `amount_mismatch` too?

**Duplicates are set aside before pairing.** A row repeats an **earlier** row on the same side (in any period) when it has:
- the same GSTIN and document type;
- a compatible number;
- every amount within tolerance;
- a **date within tolerance**.

The repeat becomes `duplicate_in_books` / `duplicate_in_2b` with no partner, and the first copy is matched as usual.
- **Why before pairing:** an invoice booked in September, booked again in October, and filed late in October's 2B. If pairing came first, the October copy would take the match and September would show as `missing_in_2b`, hiding a possible double ITC claim. Setting duplicates aside first carries September forward and flags October as the duplicate.
- **Why the date check:** a supplier whose numbering restarts each FY can issue the same number for the same amount a year later (rent, AMC). That's a real invoice, not a duplicate.

**Results on the synthetic datasets:** 100% correct status and partner on `easy`, `realistic` and `nasty`, with 0 false matches. This only shows agreement with our own answer-key rules (decision 0004). It isn't evidence about real data: re-measure against real masked files (Phase −1.2) and in the pilot (Phase 11).
