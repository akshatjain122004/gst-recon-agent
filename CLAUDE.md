# CLAUDE.md — GST Reconciliation Agent

Instructions for Claude Code when working in this repository. Read this file fully before making changes.

- **Build plan:** `docs/build-plan.md` (phases, subphases, "Done when" checks). Read the current phase's section before starting work.
- **Decisions log:** `docs/decisions/` — one short Markdown file per GST policy or design decision (e.g. `0003-date-tolerance.md`). Answers from CAs go here. Check it before asking a question that may already be answered. Decision 0014 holds *interim* answers from an AI desk review: use them, but they are not a CA's answers. Decision 0015 holds the first real CA's answers and wins where it differs from 0014.

## What this project is

A tool for small CA (Chartered Accountant) firms in India. It:

1. Collects clients' purchase bills (uploads, PDFs, WhatsApp photos)
2. Reconciles the client's purchase register against **GSTR-2B** from the GST portal
3. Flags every mismatch so staff review only exceptions
4. Drafts follow-up messages to suppliers who haven't filed
5. Exports invoices that are not yet in the books to **Tally Prime** as XML

Target users: CA firms with 2–20 staff in Tier-2/3 cities. Accuracy matters more than anything else. A wrong "matched" status can cost a client real money.

## Domain glossary

| Term | Meaning |
|---|---|
| GSTIN | 15-char GST registration number: 2-digit state code + 10-char PAN + entity no. + `Z` + check char (mod-36 checksum) |
| PAN | Chars 3–12 of a GSTIN. Same PAN + different state code = same business, different branch registration |
| GSTR-2B | Monthly auto-drafted statement of purchase invoices reported by suppliers. Downloaded by the CA as JSON or Excel |
| GSTR-1 | Supplier's sales return; what feeds the buyer's 2B |
| GSTR-3B | Monthly summary return where ITC is claimed |
| IMS | Invoice Management System (from Oct 2024). The buyer accepts / rejects / keeps pending each supplier invoice; this affects 2B. Verify current rules before building on it |
| ITC | Input Tax Credit. Claimable only for invoices that appear in GSTR-2B **and** are eligible (`itcavl = Y`) |
| RCM | Reverse charge (`rev = Y`): the buyer pays the tax; treated separately in ITC totals |
| CDN | Credit / debit notes (`cdnr` section). Credit notes reduce ITC |
| Purchase register | Client's own record of purchases: a Tally export, or often the client's own hand-made Excel sheet. Importers must handle both |
| Books | The client's records (purchase register). "Missing in 2B" = in books but not in 2B |
| CGST / SGST / IGST | Intra-state supply → CGST + SGST (equal halves). Inter-state → IGST |
| QRMP | Quarterly filing scheme; due dates differ from monthly filers |
| Period | Tax month, stored as `YYYYMM` |

**2B JSON fields** (to be verified against the official spec and a real masked file in Phase −1):

- Supplier level: `ctin` (supplier GSTIN), `trdnm` (trade name), `supfildt` (supplier filing date), `supprd` (supplier's tax period)
- Invoice level: `inum` (invoice no.), `dt` (DD-MM-YYYY), `val` (invoice value), `pos` (place of supply), `rev` (reverse charge), `itcavl` (ITC available Y/N), `rsn` (reason if not available), `diffprcnt` (differential rate %), `irn` (e-invoice ref)
- Item level: `rt` (rate), `txval`, `igst`, `cgst`, `sgst`, `cess`

Field names live in one config file (`app/importers/gstr2b_fields.py`). Never hard-code them elsewhere.

**GST rates are not a fixed list.** Rates changed with the GST 2.0 rationalisation (effective 22 Sep 2025: mostly 0 / 5 / 18 / 40%, with legacy 12 / 28% on older invoices, plus special rates such as 0.25% and 3%). Keep valid rates in a config table keyed by effective date, and validate an invoice against the rates valid on its date. Confirm the current list with a CA.

## Non-negotiable rules

1. **Money is never a float.** Use Python `Decimal` in code and `NUMERIC(14,2)` in the database. Compare amounts in paise. Any `float` touching an amount is a bug. Watch the entry points:
   - JSON: `json.loads(text, parse_float=Decimal)`
   - Excel (openpyxl/pandas return `float`): read the column as text, or convert with `Decimal(str(value))`. Never `Decimal(some_float)`.
   - Rounding: `quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)`, in one helper.
2. **The LLM never decides money or match status.** Matching, totals, tax math and status are deterministic, tested Python. The LLM only:
   - reads invoice images/PDFs (Phase 5)
   - explains `probable_match` pairs, stored as a *suggestion* for review
   - suggests column mappings (always confirmed by a user)
   - writes the polite wording of messages (facts are inserted by code, then verified)
   - generates SQL for ask-your-data (read-only, parsed and restricted)
3. **The engine must work with the LLM switched off.** Every LLM feature degrades to "needs review", never to a wrong answer.
4. **Firm isolation everywhere.** Every table holding client data has `firm_id`. Every query filters by it. Postgres row-level security is the second layer (see "Database gotchas"). Any new endpoint needs a test proving Firm A cannot read Firm B's data.
5. **Flag, never drop.** Invalid rows on import are reported with row numbers, never silently skipped.
6. **Nothing is sent without approval.** Supplier messages require CA approval. No auto-send.
7. **Every review action goes to `audit_log`** (user, time, old status, new status, old review state, new review state, note).
8. **Never commit real client data or real bills.** Only synthetic data from `testdata/` goes in the repo. Real files live in the gitignored `private_data/` folder.
9. **Secrets only in `.env`.** Never in code, tests, logs or commit messages.
10. **Client data and the LLM.** Bills sent to an LLM provider may leave India. Only send what the feature needs, log what was sent, and keep the provider and region a setting. The privacy notice (Phase 11) must state this.

## Tech stack

- Python 3.12, FastAPI, pydantic v2, pydantic-settings
- PostgreSQL 15+, SQLAlchemy 2.x, Alembic
- pandas, openpyxl (Excel), pdfplumber (digital PDFs)
- rapidfuzz (fuzzy invoice-number matching)
- Redis + RQ for background jobs
- One LLM provider behind `app/core/llm.py` (a thin wrapper, so the provider can be swapped)
- React + Vite + Tailwind (frontend)
- Meta WhatsApp Cloud API
- pytest, ruff, GitHub Actions, Docker Compose

## Repository layout

```
app/
  api/          FastAPI routers (one per module)
  core/         settings, auth, logging, llm wrapper
  db/           SQLAlchemy models, Alembic migrations
  importers/    GSTR-2B JSON/Excel + purchase register parsers
  recon/        status.py, normalise.py, model.py, engine.py, exact.py, fuzzy.py, gstin_check.py, classify.py, explain.py, summary.py, evaluate.py, defaults.py
  extraction/   PDF text, e-invoice QR decode, vision LLM, validation
  whatsapp/     webhook, media download, client lookup, replies
  followup/     supplier contacts, drafts, approval, sending, tracking
  nl2sql/       views, prompt, sqlglot guardrails, runner (optional phase)
  tally/        ledger mapping, XML export, import response parsing
testdata/       synthetic data generator + standard datasets (easy, realistic, nasty)
frontend/       React dashboard
docs/           build-plan.md, decisions/, project-explainer.html
tests/          mirrors app/ structure (tests/recon, tests/importers, ...)
private_data/   gitignored: real masked files and bills, never committed
```

## Commands

```bash
docker compose up -d                 # start postgres + redis (+ api)
make dev                             # run API locally with reload
alembic upgrade head                 # apply migrations
alembic revision --autogenerate -m "msg"   # new migration (always review the generated file)
pytest                               # all tests
pytest tests/recon -q                # one module
python -m testdata generate --clients 5 --invoices 200 --error-rate 0.15 --seed 42
python -m app.recon.evaluate         # accuracy against answer keys (runs in CI)
ruff check . && ruff format .
make seed                            # demo firms A/B for local use (needs DEV_SEED_PASSWORD; dev/test DB only)
cd frontend && npm run dev           # React app on :5173, proxies /api to the API on :8000 (API_TARGET=http://127.0.0.1:8001 if 8000 is busy)
cd frontend && npm test -- --run     # frontend unit tests (Vitest)
make e2e                             # Playwright end-to-end (API running on a seeded DB, E2E_PASSWORD set)
```

If a command above doesn't exist yet, the current phase hasn't built it. Check `docs/build-plan.md` before inventing an alternative.

## Reconciliation engine: how it must work

### Statuses (`app/recon/status.py`)

Two separate enums. Never mix them.

**Match status** (set only by the engine):

| Status | Meaning |
|---|---|
| `matched` | Same supplier GSTIN, same invoice, amounts and tax heads within tolerance |
| `probable_match` | Plausible pair: any fuzzy pair (score ≥ 75 or a normalisation conflict), or an invoice booked after its 2B month. **Never counts as matched** until a user accepts it |
| `gstin_mismatch` | Same invoice and amount, but booked under a different GSTIN of the **same PAN** (e.g. head office vs branch, old registration). A wrong *buyer* GSTIN never reaches the client's 2B, so it shows up as `missing_in_2b`, not here |
| `amount_mismatch` | Same supplier + invoice, total or taxable value outside tolerance |
| `tax_head_mismatch` | **Rare.** Same total, but books and 2B disagree on IGST vs CGST+SGST (different place of supply on each side). Tally and the GST portal both derive the tax type from place of supply, so this is mostly a supplier filing error |
| `date_mismatch` | Same invoice and amount, but the invoice dates fall in different calendar months (`matched` needs the same month; the day may differ, CA rule B1, decision 0015) |
| `duplicate_in_books` | Same supplier + invoice entered twice in books. The whole group is held, including its 2B row |
| `duplicate_in_2b` | Same supplier + invoice reported twice in 2B |
| `missing_in_2b` | In books, not in this or any earlier unmatched 2B (ITC at risk) |
| `missing_in_books` | In 2B, not in books |

**Review state** (set only by users): `unreviewed`, `accepted`, `rejected`, `manually_matched`, `resolved`.

**ITC eligibility** is a third, separate field derived from `itcavl`, `rsn`, `rev` and document type. A `matched` invoice with `itcavl = N` is matched but **not** safe to claim. Show the `rsn` reason in plain words (Hindi/English). The common real case: an out-of-state supplier charged CGST+SGST (2B reason: *POS and supplier state are same but recipient state is different*), so the fix is a supplier amendment. Keep `rsn` codes and their wording in `gstr2b_fields.py`, verified against the official spec.

Don't add a status without updating the classifier, evaluation script, dashboard filters and Excel export.

### Order of passes

1. **Normalise** each invoice number into parts, keeping the raw value:
   - `prefix` (letters before the number, e.g. `INV`), `fy` (`24-25`, `2024-25` → `2425`), `core` (digits/letters left, uppercased, symbols removed, leading zeros stripped), `suffix`.
   - Two numbers are **compatible** when cores are equal and, for prefix and FY, each is either equal or missing on one side. Different FY or different prefix = **conflict**, not a match.
   - Store `normaliser_version` with every normalised value.
2. **Exact pass**: supplier GSTIN + compatible invoice number, invoice dates in the **same calendar month** (CA rule B1, decision 0015), taxable value **and** each tax head within tolerance (default ±₹1; per firm in `firm_settings`, set by a partner via `PUT /firm/settings`, loaded with `app.db.firm_settings.load_tolerances`; CA rule B2, decision 0015).
3. **Fuzzy pass** (same GSTIN only): rapidfuzz on the non-digit parts. **If the digit sequences differ, they are different invoices** (consecutive invoices like `…0123` / `…0124` must never fuzzy-match). Amount within tolerance, dates within the candidate window (3 days). The result is always `probable_match`, never `matched`.
4. **GSTIN check**: same compatible invoice and amount, different GSTIN with the **same PAN** → `gstin_mismatch`, never `matched`. Character-level GSTIN typos are caught at import by the checksum validation, not by matching.
5. **One-to-one assignment**: best score first, ties broken by (score desc, book id, 2B id) so runs are deterministic. A 2B row can never match two book rows.
6. **Cross-period carry-forward**: unmatched book invoices from earlier periods are matched against the new 2B before being marked `missing_in_2b`. The match records both periods. A late-filed pair with another date is a `date_mismatch`; with other amounts the two rows are kept apart (`missing_in_2b` + `missing_in_books`, CA rule B9, decision 0015). A book row booked after its 2B month is `probable_match`.
7. **Classify leftovers** into exactly one match status.
8. **LLM explainer** only for `probable_match` pairs, stored as a suggestion.

### Evaluation

The answer key records **expected status and expected partner id** for every row. A false match is any row marked `matched` that should not be, **or matched to the wrong partner**.

**Most important metric: false matches must be 0** on all three synthetic datasets. `python -m app.recon.evaluate` fails CI if false matches > 0 or overall accuracy (correct status and correct partner, over all rows on both sides) drops below 95% on `nasty`.

## Database gotchas

- **Row-level security is bypassed by the table owner and superusers.** The app connects as a separate non-owner role. Every client-data table has `ENABLE` and `FORCE ROW LEVEL SECURITY`. Each request runs `SET LOCAL app.firm_id = ...` inside its transaction (safe with connection pooling). Isolation tests run as the app role, not the migration role.
- **Views skip RLS by default.** Any view over client data is created `WITH (security_invoker = true)`.
- **Uploads are versioned import batches.** Re-uploading a period creates a new batch and supersedes the old one; it never deletes rows that reviews or `audit_log` point to. Manual review decisions carry over when the row is unchanged.
- **Schema grows with the phases.** Create tables in the phase that uses them, via a reviewed Alembic migration.

## Testing rules

- Every bug fix starts with a failing test that reproduces it.
- Any change under `app/recon/` must pass the evaluation harness before you call it done.
- Integration and engine tests use the standard datasets in `testdata/datasets/`. If a case is missing, add a new error type to the generator rather than a hand-made fixture file.
- Small unit tests (e.g. normaliser rules, GSTIN checksum) may use inline literal values.
- Tests never call a real LLM or the WhatsApp API. Mock `app/core/llm.py` and the WhatsApp client.
- Money assertions compare `Decimal`s exactly, never with float tolerance.

## Code conventions

- Type hints on every function. Pydantic models at every boundary (API, file parsing, LLM output).
- LLM calls: temperature 0 (where the model supports it), a strict JSON schema, one retry on invalid output, then fail to `needs_review`. Log input, output, model, tokens and latency.
- Keep functions small and pure in `recon/` and `importers/`; no DB access inside matching logic (pass data in, get results out).
- Background work (extraction, reconciliation, sending) runs as RQ jobs, never inside a request handler.
- Webhooks return 200 immediately and enqueue work.
- User-facing text supports Hindi and English. Keep strings in one place per module.
- Dates: store as `date`. Parse 2B's DD-MM-YYYY explicitly. Never rely on locale parsing. Excel date cells may arrive as `datetime` or serial numbers; handle both.
- Generated files must be reproducible: fix xlsx metadata (created/modified timestamps) so the same seed gives identical files.
- Tally XML: dates `YYYYMMDD`, escape `&`, `<`, `>` in names, build with an XML library rather than string concatenation.

## External integrations: gotchas

- **GST portal**: there's no direct access in this project. The CA uploads 2B files. Automatic download needs a licensed GSP; don't build it unless asked.
- **WhatsApp**: free-form replies only within 24 hours of the client's last message. Business-initiated messages (supplier follow-ups) need a pre-approved template. Dedupe media by file hash.
- **E-invoices**: decode the signed QR code first (it carries seller/buyer GSTIN, doc no., date, value) before using any vision model.
- **Tally export double-booking**: the purchase register comes *from* Tally. Export only invoices not already in the books (`source` = extracted / manual) and dedupe against the latest register before export.
- **TallyPrime Education mode** (used for testing) only allows vouchers on certain dates (1st, 2nd, 31st). Date test vouchers accordingly.
- **GSTR-3B due dates** differ for monthly and QRMP filers. Keep them in settings, not code.

## Build phases

The project is built in phases, one feature each. Work only on the current phase unless asked. Each subphase has a "Done when" check in `docs/build-plan.md`. Don't mark work done until that check passes.

| Phase | Feature |
|---|---|
| −1 | Discovery: CA interviews, real masked samples, competitor check, open GST questions |
| 0 | Foundation: repo, core schema, API skeleton, auth + firm isolation, Docker, CI |
| 1 | Synthetic test data generator with answer keys |
| 2 | GSTR-2B + purchase register import with validation |
| 3 | Reconciliation engine + evaluation harness |
| 4 | Exception review dashboard (**MVP gate**) |
| 5 | Invoice extraction from photos/PDFs |
| 6 | WhatsApp document inbox |
| 7 | Supplier follow-up agent |
| 8 | Ask-your-data (NL2SQL) — **optional**, build only if time allows |
| 9 | Tally XML export |
| 10 | Multi-client firm dashboard |
| 11 | Pilot with a real CA firm + security hardening |

Current phase: **Phase 4** (update this line as the project moves forward). Phases 0–3 are done; in Phase 4, 4.1 (app shell) is done and 4.2 is next. Phase −1 is still open: interviews 2–3, masked samples, competitor check and GST questions continue in parallel.

## Git workflow

- Branch per phase: `phase-3-recon-engine`. Commit as often as you like on the branch.
- Each subphase lands on `main` as **one squash-merged commit**, message format: `phase 3.2: exact match pass`. Merge only with CI green.
- Never commit `.env`, real bills, real 2B files or anything under `private_data/`.

## When unsure

- About GST rules or a tax calculation → check `docs/decisions/`, then stop and ask. Don't guess.
- About a 2B field name or format → check `gstr2b_fields.py` and the official spec; don't assume.
- Whether a change could produce a wrong "matched" status → run `python -m app.recon.evaluate` before and after, and report both numbers.
