# 0005 — GSTR-2B import rules, JSON and Excel (PROVISIONAL)

**Status:** provisional. Re-check against a real masked 2B file (Phase −1.2) and the official spec.

1. **Amounts must be JSON numbers.** Loaded with `parse_float=Decimal`. A string such as `"12,000"` or a value with fractions of a paisa is a parse error for that document, reported with its position and JSON path.
2. **Unknown `itcavl` values** (anything other than `Y` / `N`) are a warning, and the document is treated as **ITC not available**. Unsure means not safe to claim.
3. **Credit notes are stored with positive amounts.** `itc_sign = -1` subtracts them in ITC totals. Debit notes and invoices count +1.
4. **File totals check.** The parser compares the rows it loaded with the file's per-supplier summary (`data.cpsumm.<section>[]`: `ctin`, `ttldocs`, `txval`, `igst`, `cgst`, `sgst`, `cess`). Any difference is a file-level error. Files without a summary load but are marked `summary_checked = False`.
   - The synthetic writer now emits this summary. Its exact shape on the real portal is **unverified**: confirm the key names and whether credit-note totals are signed.
5. **Unreadable documents are flagged, never dropped.** Positions keep counting through them, so `position` always equals the answer key's `json_index`.
6. **"Applicable % of Tax Rate"**: blank in Excel, or `diffprcnt` missing in JSON, means the full rate (`diff_percent = 1`). An Excel value of 65 becomes 0.65, the same as JSON.

## Excel (2.2)

7. **Header row found by text**, not by row number: the first row (within 30) with a "GSTIN of supplier" cell. Columns are matched by header, ignoring case, spaces and the ₹ sign. A missing required column is a file-level error for that sheet.
8. **One row per rate line.** Consecutive rows with the same document fields form one document. A rate that repeats inside a group starts a new document, because GSTR-1 reports one line per rate per invoice, so a repeat can only be a second copy (`duplicate_in_2b`). The synthetic generator now follows this rule too: a second item at the same rate is dropped.
9. **Cell values**: amounts via `Decimal(str(value))`; text amounts with thousands commas are accepted. Dates as date cells, Excel serials, or DD/MM/YYYY text (the portal's Excel is always day-first). Place of supply as a state name, `27-Maharashtra` or a code. Reason text maps back to the `rsn` code; unknown text is kept as is.
10. **Recipient GSTIN and tax period** come from the "Read me" sheet's `GSTIN` / `Tax period` labels. The real portal's layout is unverified.
11. The Excel copy has no totals summary yet, so `summary_checked = False`. The real portal's Excel has summary sheets; check them once a real file is available.
12. **Document numbers are kept exactly as written** (`inum`, `ntnum`, `oinum`, and the Excel number columns), stray spaces included, as on the books side (0006 item 10). The Phase 3 normaliser cleans them; the raw value is what gets stored.
