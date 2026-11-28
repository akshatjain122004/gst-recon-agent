# 0007 — Import validation rules (PROVISIONAL)

**Status:** provisional. Rules live in `app/importers/validation.py`; wording (English + Hindi) in its `MESSAGES` table. Confirm the severities with a CA. The Hindi wording needs a check by a native speaker.

**Severity = what happens next**
- **error**: the row is kept and shown but **held back from matching** until fixed. Today only an invalid supplier GSTIN, plus file-level errors (a 2B for another GSTIN or period).
- **warning**: the row is matched as usual; staff see the warning.

| Check | Code | Severity | Notes |
|---|---|---|---|
| GSTIN invalid (structure, state, PAN, checksum) | `invalid_gstin` | error | Matches answer key `import_flag = invalid_gstin` |
| No GSTIN | `no_gstin` | warning | Unregistered supplier, no ITC |
| CGST ≠ SGST | `cgst_sgst_unequal` | warning | |
| 2B rate line not valid on the invoice date | `invalid_rate` | warning | Dated table, decision 0003 |
| 2B line tax ≠ rate × taxable × applicable % (±₹1) | `tax_not_matching_rate` | warning | |
| Books implied rate is a *removed* rate (e.g. 12% after 22 Sep 2025) | `invalid_rate` | warning | Exact fit only (±₹0.02) |
| Books implied rate above every valid rate | `unusual_rate` | warning | |
| IGST with CGST/SGST on one bill | `igst_and_local_tax` | warning | |
| IGST but supplier state = place of supply | `igst_on_intra_state` | warning | 2B: its POS. Books: the client's state |
| CGST+SGST but states differ | `local_tax_on_inter_state` | warning | On books this also catches the out-of-state hotel bill (2B blocks the ITC, rsn P) |
| Date outside the period | `date_outside_period` | warning | **Both sides** (see below) |
| Taxable + taxes ≠ total (±₹1) | `total_mismatch` | warning | |
| Total = taxable value (tax not added) | `total_excludes_tax` | warning | Books only; normal for reverse charge. Silent on 2B rows with `rev = Y` |
| Same supplier, number, date, type and amounts as an earlier row | `exact_duplicate` | warning | Voucher / serial numbers ignored, so "booked twice" is caught |

**Departures from the build plan's wording, with reasons**
1. **Out-of-period dates on books are a warning, not an error.** A late-booked bill, or one dated a few days outside the month, must still reach matching: the engine reports it as `date_mismatch` or matches it. Holding it back would hide it.
2. **Books rate check is narrower than "implied rate not valid".** A purchase register has one line per bill, so a bill with 5% and 18% items implies a blend (11.2%) that is no single rate. Flagging every blend warned on ~15% of rows. Only what a blend can't explain is flagged: a removed rate on an exact fit, or a rate above the highest valid one. 2B has rate lines, so every line is checked fully.

**Questions for a CA**
- Should an out-of-period date in the books block matching?
- Is `total_excludes_tax` useful, or noise for firms with many RCM bills?
