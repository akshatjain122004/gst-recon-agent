# 0015 — First real CA answers (questionnaire, interview 2)

**Status:** recorded 11 Dec 2026. Answers from a practising CA at a firm of 20–25 staff with 200+ GST clients in a Tier-2 city. These are the first answers from a real CA. They take precedence over the interim desk review in 0014 wherever the two differ. The filled questionnaire is in `private_data/interviews/`, never in the repo. One CA is still a single opinion: items marked *open* wait for interview 3.

## Confirms what the code does (no change)

| # | CA's answer | Code today |
|---|---|---|
| B3 | Flag **both** duplicate rows; confirm with the client which is right | Whole duplicate group held (0014) |
| B4 | Invoice numbers must be exactly the same; not one letter may be ignored | `45` vs `45A` never `matched`; at most `probable_match` (review) |
| B5 | `12/0045` and `120045` are different | Never paired |
| B6 | One letter off in a prefix: highlight for review; each letter can mean something in the supplier's numbering | Fuzzy pairs are always `probable_match` (0014) |
| B7 | Late-filed invoice: match it in the later 2B | `matched`, `carried_forward` |
| C1 | 2B credit note not in books: review | Review |
| C3 | A net "safe minus credit notes" figure is irrelevant | Not computed |
| C4 | RCM: matched 2B rows only (other RCM isn't in 2B) | Matched 2B rows only |
| C5 | `itcavl = N`: not claimable | Matched but not eligible |
| C7 | Missing in 2B: wait until it appears, or it attracts a notice | `at_risk`, carried forward |
| D1, D2 | 28% and 12% after 22 Sep 2025: irrelevant for now | Warnings stay |
| D3 | Old-dated invoice reported late: warn, suppliers sometimes put the wrong year | Out-of-month warning (D5) already fires for it |
| D4 | Use the supplier's invoice date | Mapper prefers a bill-date column (0006) |
| D5 | Out-of-month date: warning only | Warning |
| D6 | Irrelevant | Unchanged |

## Conflicts with the code — decided 11 Dec 2026

| # | CA's answer | Code today | Effect of following the CA | Decision |
|---|---|---|---|---|
| B1 | Dates may differ, but must be in the **same month** | Any date difference → `date_mismatch` (0014) | Creates new `matched` pairs (different day, same month). Loosens the rule | **Follow the CA.** Same GSTIN + compatible invoice number + amounts in tolerance + same calendar month → `matched`; a different month → `date_mismatch`. The date difference stays visible in review. **Applied** (`exact.same_month`, `classify.py`; generator) |
| B2 | Tolerance **₹10 per tax head** | ±₹1 per head, configurable per firm | Creates new `matched` pairs. Can be a firm setting instead of the default | **Per-firm setting, default stays ±₹1.** This CA's firm sets ₹10 for the pilot. **Applied** (`firm_settings` table, `/firm/settings`) |
| B9 | Filed late **and** amount differs: **keep apart** | Linked across months as `amount_mismatch` (0014) | Back to `missing_in_2b` + `missing_in_books`. No new `matched` | **Follow the CA: keep apart.** Reverses 0014's B9. **Applied** (`classify.py`; generator answer key for `late_filing_amount_diff`) |

## Feeds Phase 4

- **C2**: the dashboard's headline amount for a mismatch is the **2B figure** ("2B is final, to avoid notices"). Books stay visible in the side-by-side view (4.3).
- **C6**: an IMS summary view would save time → build the IMS action list in 4.5 (it was conditional on this).
- **A2**: about **15–20 minutes per client** per month today, in Excel. This replaces interview 1's "1 minute per invoice" as the baseline for the 4.2 benchmark and the MVP demo.
- **Comment**: keep it easy, and focus on the common errors staff find tedious.

## Still open

- **B8** (booked after its 2B month): the CA didn't follow the question. Re-ask with an example in interview 3.
- **B10** (same PAN, another GSTIN): the CA asked whose branch (supplier's or client's) and called it very rare. Re-ask with an example; no change meanwhile.

## Applied in code

| # | Change | Evaluation before → after |
|---|---|---|
| B9 | `classify.candidates` no longer pairs a filed-late book row with a later 2B row when amounts differ; both stay unpaired. Answer key for `late_filing_amount_diff`: `missing_in_2b` + `missing_in_books`, no partner | 100% / 0 false matches on all three → same. With the old engine and the new key: easy 963/965, nasty 2428/2442 |
| B1 | `matched` (and a carried-forward match) needs invoice dates in the same calendar month; another month → `date_mismatch`. The closer date still wins when two rows compete. Generator: `date_shift_within` / `date_shift_beyond` (same month) now expect `matched`; new `date_shift_across_month` (1–3 days into another month) expects `date_mismatch` | Before (old key): 100% / 0 false matches on all three. New key, old engine: easy 962/966, realistic 2381/2395, nasty 2381/2439, 0 false matches. After: easy 966/966, realistic 2395/2395, nasty 2439/2439, **0 false matches**. Mutation (no date check at all): 18 false matches on realistic, 48 on nasty, so CI fails |
| B2 | New table `firm_settings` (migration 0004, RLS forced, one row per firm, ₹0–100, two decimals). `GET /firm/settings` for any user; `PUT` for partners only, written to `audit_log` with old and new values. `load_tolerances(db, firm_id)` gives the engine the firm's value (default ±₹1 when no row). The pilot firm's partner sets `"10.00"` | Default unchanged: 100% / 0 false matches on all three, same as before. At ±₹10 the three datasets give identical results (the generator's amount differences are all above ₹10); the ₹1–10 band is covered by a unit test |
