# 0006 — Purchase register import and column mapping (PROVISIONAL)

**Status:** provisional. Check with staff from a CA firm (do these rules match how they read client sheets?).

**Mapping**
1. Headers are matched against a synonym list (`app/importers/purchase_fields.py`), ignoring case, spaces and symbols. Unknown headers are listed, never guessed.
2. **Every new header layout needs one confirmation** by a user, even when every header is known. The confirmed mapping is saved per client by header signature (the set of header names), so next month's file with the same headers maps without asking.
3. **LLM suggestions** for unknown headers are shown, never applied. The model gets the header names and the *shape* of up to 3 values (`9,99,999.99`, `99AAAAA9999A9AA`), never the values themselves. With the LLM off, the user maps by hand.
4. "Type" is deliberately not a synonym (too vague), so it goes through the unknown-header path.
5. **Voucher date as invoice date.** Tally's purchase register "Date" is the voucher (booking) date. With no bill-date column it is used as the invoice date, and the proposal says so. Ask a CA whether firms export the supplier invoice date.

**Cleaning (flag, never guess)**
6. Amounts typed as text are read straight to `Decimal`: `1,18,000.00`, `₹ 500`, `Rs. 500`, `₹ -500`, `(500)`. Anything else is an error on that row. Blank tax cells are zero; a blank taxable value or total is an error.
7. **Date order is confirmed per layout** (DD/MM or MM/DD), with evidence counted from unambiguous dates such as 15/09/25. A text date that reads both ways (03/04/25) is listed as `ambiguous_date` with both readings. Two-digit years are 20YY.
8. Credit notes: a row with all amounts negative (client sheets) or a Tally "Debit Note" voucher (the buyer's purchase return = the supplier's credit note). Stored with positive amounts and `document_type = credit_note`. Mixed signs in one row are an error.
9. Blank rows inside the data and total / subtotal rows are `non_invoice_row` warnings with row numbers. A row with amounts but no invoice number or GSTIN is an error. The last total row is checked against the rows (Tally totals add debit notes as positive; client sheets subtract them).
10. Invoice numbers are kept exactly as typed, stray spaces included; the Phase 3 normaliser cleans them. GSTINs are only cleaned (spaces removed, upper case) here; 2.4 validates them.
