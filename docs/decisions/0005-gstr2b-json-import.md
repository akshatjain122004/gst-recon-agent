# 0005 — GSTR-2B JSON import rules (PROVISIONAL)

**Status:** provisional. Re-check against a real masked 2B file (Phase −1.2) and the official spec.

1. **Amounts must be JSON numbers.** Loaded with `parse_float=Decimal`. A string such as `"12,000"` or a value with fractions of a paisa is a parse error for that document, reported with its position and JSON path.
2. **Unknown `itcavl` values** (anything other than `Y` / `N`) are a warning, and the document is treated as **ITC not available**. Unsure means not safe to claim.
3. **Credit notes are stored with positive amounts.** `itc_sign = -1` subtracts them in ITC totals. Debit notes and invoices count +1.
4. **File totals check.** The parser compares the rows it loaded with the file's per-supplier summary (`data.cpsumm.<section>[]`: `ctin`, `ttldocs`, `txval`, `igst`, `cgst`, `sgst`, `cess`). Any difference is a file-level error. Files without a summary load but are marked `summary_checked = False`.
   - The synthetic writer now emits this summary. Its exact shape on the real portal is **unverified**: confirm the key names and whether credit-note totals are signed.
5. **Unreadable documents are flagged, never dropped.** Positions keep counting through them, so `position` always equals the answer key's `json_index`.
