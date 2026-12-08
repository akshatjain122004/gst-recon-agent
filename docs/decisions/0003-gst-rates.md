# 0003 — GST rate table (PROVISIONAL)

**Status:** provisional, from public research. Not yet confirmed by a CA (Phase −1.4, question 1).

Rates live in `app/core/gst_rates.py`, keyed by effective date. An invoice is validated against the rates valid on its own date.

| Effective from | Rates (%) | Notes |
|---|---|---|
| 1 Jul 2017 | 0, 0.1, 0.25, 1.5, 3, 5, 6, 12, 18, 28 | Plus compensation cess on some 28% goods |
| 22 Sep 2025 | 0, 0.1, 0.25, 1.5, 3, 5, 18, 40 | GST 2.0: 12% and 28% slabs removed, 40% for sin/luxury goods, compensation cess discontinued |

**Known gaps to confirm with a CA**
- Tobacco and pan masala keep legacy rates and cess until a date to be notified. Should 28% (and cess) stay valid after 22 Sep 2025 for those?
- Are any services still at 12% (or 6%/7.5%) after GST 2.0?
- Invoices dated before 22 Sep 2025 that are reported late: confirm they keep legacy rates.

**Other synthetic-data assumptions to verify**
- Reverse charge: the bill value is the taxable value (the supplier collects no tax), while 2B still reports the tax amounts the buyer must pay.

**How the synthetic data uses it:** the standard datasets cover periods 202509 and 202510, so invoices before 22 Sep 2025 get legacy rates and later ones get GST 2.0 rates.

Sources: [PIB explainer (Sep 2025)](https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/sep/doc202594628401.pdf), [Tally: new GST rates](https://tallysolutions.com/gst/new-gst-rates-september-2025-business-impact/), [ClearTax: GST reforms](https://cleartax.in/s/next-generation-gst-reforms).

**Interim answers (decision 0014, not yet confirmed by a CA):** 28% plus cess stayed legal for tobacco and pan masala from 22 Sep 2025 to 31 Jan 2026. From 1 Feb 2026 those goods moved to 40%, biris to 18%, and the cess became nil. 12% still applies to flats in ongoing projects under the legacy option (SAC 9954). A late-reported old invoice keeps its old rate. Without HSN/SAC these stay warnings: `gst_rates.SPECIAL_RATES` names the legal uses in the warning text.
