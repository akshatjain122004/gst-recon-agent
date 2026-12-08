# 0010 — Fuzzy pass, probable matches and the GSTIN check

**Status:** design decision, conservative by intent. Code: `app/recon/fuzzy.py`, `app/recon/gstin_check.py`. Confirm the thresholds with a CA once real data is available.

**Fuzzy pass** (same supplier GSTIN, document type and period; numbers not compatible):
1. **Digits are never fuzzy.** The core's digit groups must be identical, so `…0123` / `…0124` can't pair. (Mutation check: dropping this rule gave 36 false matches on `nasty`.)
2. Taxable value and each tax head within ±₹1, dates within tolerance, the same as the exact pass.
3. `rapidfuzz.ratio` scores only the letters: prefix, inner letters and suffix.

| Letters score | FY | Suffix | Result |
|---|---|---|---|
| > 90 | no conflict | equal | `probable_match` † |
| any | conflict | any | `probable_match` |
| any | — | differs | `probable_match` |
| any, prefix conflict | — | — | `probable_match` |
| 75–90 | — | — | `probable_match` |
| < 75, no conflict | — | — | not paired |

- An FY conflict is never matched, however similar the rest. Dropping this rule gave 44 false matches on `nasty`.
- A suffix difference is never matched (decision 0009: `45` vs `45A` may be a separate invoice).
- † **The fuzzy pass never returns `matched`** (interim answer B6, decision 0014). Even long, near-identical letters (`TAXINVOICEMH` vs `TAXINVOICEMN`) go to review, because a prefix can mean a branch or series. The closest letters still pair first.

**GSTIN check:** compatible number, the **same PAN** but a different GSTIN, and taxable value, total tax and cess within ±₹1 → `gstin_mismatch`. Each tax head isn't compared, because a branch in another state splits the tax differently. Dates aren't checked either: this result is a flag for review, never a match.

**Priority when candidates compete for a row** (`Rank` in `app/recon/model.py`):

```
exact match > carried forward > tax-head mismatch > GSTIN mismatch > date > amount > probable match > cross-period review pair
```

Within a rank, the closer pair wins. Ties are broken by book then 2B (period, position, id).
