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
