# 0009 — Invoice-number normalisation (normaliser version 1)

**Status:** design decision, conservative by intent. Code: `app/recon/normalise.py`. Changing a rule means bumping `NORMALISER_VERSION`.

**Parts.** The number is uppercased and split into letter and digit groups (symbols and spaces are separators; `INV0045` → `INV`, `0045`).

1. **FY:** a digit group (or two adjacent groups) that names a financial year: `24-25`, `2024-25`, `2425`, `202425` → `2425`. Only when:
   - the start year is 2017 or later (GST began July 2017), so `12-13` stays a number;
   - another digit group follows, so a number like `2425` or `INV/24-25` is the number itself.
   - A calendar year (`INV/2025/0045`) is **not** an FY.
2. **Prefix:** letters before the first digit group. **Suffix:** letters after the last one.
3. **Core:** everything in between, each digit group without leading zeros, joined with `-` (`12/0045` → `12-45`). Groups are not glued together, so `1/23` and `12/3` never become the same core.

**Comparing two numbers**

| Result | When | Used as |
|---|---|---|
| compatible | cores equal; prefix and FY each equal or missing on one side; suffix equal | may match |
| conflict | cores equal, but prefix, FY or suffix differ | at most `probable_match` |
| different | cores differ, or a core is empty | never the same invoice |

**Choices to confirm with a CA**
- **A suffix on one side only is a conflict** (`45` vs `45A`). It may be a separate invoice, so it goes to review rather than matching.
- **Different grouping is "different"** (`12/0045` vs `120045`). This is conservative: the pair ends up `missing_in_2b` / `missing_in_books` for review, never matched. If real data shows this pattern often, add a rule and bump the version.
- **Document type is not part of the number.** A plain-style credit note `CN1` and invoice `1` have compatible numbers, so the matcher must also require the same document type.
