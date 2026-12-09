# 0002 — Discovery findings (Phase −1)

Running log of what we learn from CA firms. Raw notes go in `private_data/interviews/`; only summaries go here. No names of people, firms or clients.

## Interview 1 — staff member at an accountant firm (informal, Nov 2026)

**What they do today**
- Two Excel files per client: the client's purchase data and the GSTR-2B Excel downloaded from the portal.
- Matching is done with **VLOOKUP** between the two sheets.
- **About 30 minutes to check 30 entries**, i.e. roughly 1 minute per invoice.
- No reconciliation software mentioned (not Tally's built-in 2B reconciliation, nor a third-party tool).

**What we infer (not yet confirmed)**
- VLOOKUP needs an exact key, so every format difference (`INV/24-25/0045` vs `45`), ₹1 rounding or GSTIN typo becomes a manual check. That is probably where most of the minute per invoice goes.
- Example scale: a client with 200 invoices ≈ 3+ hours; 50 clients × 100 invoices ≈ 80+ staff-hours a month. These numbers are assumptions until we know the firm's actual client and invoice counts.
- The Excel + VLOOKUP segment exists even though Tally and paid tools offer 2B reconciliation. Need to find out why (cost, trust, habit, client books not in Tally).

**Open questions for the next conversation**
1. How many clients does the firm handle, and how many purchase entries per client per month?
2. Does the 30 minutes include fixing mismatches, or only finding them?
3. What key does the VLOOKUP use (invoice no.? GSTIN + invoice no.?), and which cases break it most often?
4. Where does the client's Excel come from (Tally export, client's own sheet, another software)?
5. Have they tried Tally's GSTR-2B reconciliation or any paid tool? Why don't they use it?
6. What happens after a mismatch is found: who contacts the supplier, how, and how is it tracked?
7. Who does this work (article assistants, juniors, partner) and when (how close to the 3B deadline)?
8. Would the firm pay for a tool that does this? Who decides, and what feels like a fair price?
9. Could they share one masked 2B Excel and one masked purchase sheet for `private_data/`?

**Implications for the build**
- Phase 2 importers must accept the *same two Excels* staff already use, including a client's hand-made sheet, not only Tally exports.
- Demo benchmark for the MVP gate: the same 30 entries reconciled in under a minute, with only the exceptions shown for review.
- Treat this as one data point from a non-decision-maker. Talk to at least one partner before drawing pricing conclusions.

## Interview 1, follow-up — GSTIN and tax-split feedback (Nov 2026)

**What the friend said (his understanding, not exact)**
- A GSTIN mismatch "can't happen": if the GSTIN is wrong, the entry doesn't reach them at all.
- A tax split mismatch is "generally not possible": entering the GSTIN fetches the state, and the software doesn't let you change IGST vs CGST+SGST.

**What research found** (practitioner sources + GST portal FAQ + Tally help; confirm with a CA)
- **Wrong buyer GSTIN** (supplier typed the client's GSTIN wrong in GSTR-1): correct that it never reaches the client's 2B. It appears to us as `missing_in_2b`. Fix: supplier amends GSTR-1; ITC only after the corrected entry appears.
- **Supplier GSTIN differs between books and 2B**: still happens, mainly with multi-branch suppliers (head office vs branch, old registration). Typos are rare because Tally can fetch/validate GSTIN details (Alt+L) and the checksum catches most single-character errors.
- **Tax split**: Tally and the portal both derive the tax type from place of supply, and the portal rejects GSTR-1 uploads with a wrong tax head (error RET191150). A books-vs-2B split difference is therefore rare. The common real case is an out-of-state supplier (hotel, freight) charging CGST+SGST; 2B marks it ITC not available with the reason "POS and supplier state are same but recipient state is different". Fix: supplier amendment.

**Decisions**
1. `gstin_mismatch` only for same PAN, different GSTIN. The "1–2 characters off" rule is dropped; typos are caught by import checksum validation.
2. ITC-blocked cases are detected primarily from 2B's own `itcavl = N` + `rsn`, shown in plain words with the suggested action.
3. `tax_head_mismatch` stays as a rare fallback status.

**Questions to ask next**
- Do they see invoices under "ITC not available" in 2B, and for what reasons?
- Do their clients' suppliers file from multiple branches / GSTINs?

**9 Dec 2026: interim desk answers (not an interview).** An AI-generated desk review answered the interview sheet. Its rule answers (Parts B–D) are applied as interim rules in decision 0014. Its firm profile, price and pilot answers (Parts A and E) are hypothetical: they don't count as an interview, a baseline or willingness to pay. Interviews 2–3 are still open.

## Interview 2 — CA at a firm of 20–25 staff (questionnaire, Dec 2026)

**Firm and work today**
- 20–25 staff, more than 200 GST clients. Reconciliation is done in **Excel**; time-consuming at that client count.
- **15–20 minutes per client** for the monthly 2B reconciliation.
- Clients send a mix: some a Tally export, some their own Excel sheet.
- Mistakes that slip through cost notices, interest and lost ITC.

**Pilot and price**
- Would pay as a **firm subscription, ₹1,000–10,000 per month or yearly**, not priced per client.
- Concerns: data leaving the office, staff training, Tally compatibility — "depending on situation".
- **Yes to a free pilot** on 2–3 clients for a month, and **agreed to share masked samples** (2B JSON + Excel, Tally export, client Excel).

**Rules:** see decision 0015.
