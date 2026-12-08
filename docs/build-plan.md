# GST Reconciliation Agent — Phased Build Plan

Nov 27, 2026 · @Akshat Jain

## Overview

The plan has 13 phases (−1 to 11), each delivering one feature. At 15–20 hours a week, plan for about **22–24 weeks** (the original 19-week estimate had no buffer for WhatsApp, Tally and the pilot). A usable MVP (upload files → reconcile → review exceptions) is ready after Phase 4, around week 9. That's when to show it to your first CA, but talk to CAs in Phase −1 before writing code.

> **Open decision:** is this primarily a portfolio project or a product to sell? Decide in Phase −1 and record it in `docs/decisions/0001-project-goal.md`. It decides whether Phase 8 (NL2SQL) is built and how much time goes into CA conversations and the pilot.

**What we're building:** a tool for small CA firms that collects client purchase bills, reconciles them against GSTR-2B, flags every mismatch, chases suppliers who haven't filed, and exports clean data to Tally.

**How to read each phase:**

- Every phase = **one feature**. Its subphases run in order (2.1 → 2.2 → 2.3…).
- Every subphase has **Tasks** (what to do), **Output** (what exists at the end) and **Done when** (the check that proves it works).
- Don't start the next phase until the current phase's **Phase done when** checks pass.

**Three rules for the whole build:**

1. **Money logic lives in code, never in the LLM.** Matching, totals and tax math are deterministic Python with tests. The LLM only handles messy inputs: photos, unclear cases, messages.
2. **Every phase adds tests.** The synthetic dataset from Phase 1 is your safety net. Run it in CI on every push.
3. **One squash-merged commit per subphase** on `main`, with a clear message (commit freely on the phase branch). Your GitHub history then shows the whole build, which recruiters can see.

### Tech stack

| Layer | Choice | Why |
| --- | --- | --- |
| Backend | Python 3.12 + FastAPI | Fast to build, async, auto API docs |
| Database | PostgreSQL + SQLAlchemy + Alembic | Relational data, migrations, row-level security |
| Data handling | pandas, openpyxl, pydantic | Excel/JSON parsing and validation |
| Matching | rapidfuzz + Python `Decimal` | Fuzzy invoice-number matching, exact money math |
| LLM | One provider behind a small wrapper (vision-capable) | Invoice photos, explanations, drafts; easy to swap |
| Background jobs | Redis + RQ (or Celery later) | Extraction and reconciliation run off the request |
| Frontend | React + Vite + Tailwind | Simple dashboard, quick to iterate |
| WhatsApp | Meta WhatsApp Cloud API | Free test number for development |
| Testing | pytest + GitHub Actions | Synthetic suite runs on every push |
| Deploy | Docker on an India-region VPS | Client data stays in India |

### Folder structure

```
gst-recon-agent/
├── app/
│   ├── api/            # FastAPI routers
│   ├── core/           # settings, auth, logging
│   ├── db/             # models, migrations
│   ├── importers/      # 2B + purchase register parsers (Phase 2)
│   ├── recon/          # matching engine (Phase 3)
│   ├── extraction/     # invoice reading (Phase 5)
│   ├── whatsapp/       # inbox (Phase 6)
│   ├── followup/       # supplier agent (Phase 7)
│   ├── nl2sql/         # ask-your-data (Phase 8)
│   └── tally/          # XML export (Phase 9)
├── testdata/           # synthetic generator (Phase 1)
├── frontend/           # React dashboard (Phase 4+)
├── docs/             # build-plan.md, decisions/, project-explainer.html
├── private_data/     # gitignored: real masked files, never committed
├── tests/
└── docker-compose.yml
```

### Timeline

| Phase | Feature | Weeks |
| --- | --- | --- |
| −1 | Discovery | 0 |
| 0 | Foundation | 1 |
| 1 | Synthetic test data | 2–3 |
| 2 | 2B + register import | 4–5 |
| 3 | Reconciliation engine | 6–7 |
| 4 | Exception dashboard (**MVP**) | 8–9 |
| 5 | Invoice extraction | 10–11 |
| 6 | WhatsApp inbox | 12–14 |
| 7 | Supplier follow-up | 15 |
| 8 | NL2SQL (**optional**) | 16 |
| 9 | Tally export | 17–18 |
| 10 | Firm dashboard | 19–20 |
| 11 | Pilot + hardening | 21–24 |

Phases −1 to 4 make up the MVP. Phases 5–10 add one feature each, and Phase 11 is the real-world pilot. If a phase runs long, push the later ones back (or drop Phase 8) rather than skipping its "Done when" checks.

## Phase −1 — Discovery (Week 0)

**Feature:** evidence that the problem is real, real file formats in hand, and the GST questions answered before any code depends on them.

### −1.1 CA conversations

- **Tasks:**
  1. Talk to 2–3 CAs (or their article assistants) for 30 minutes each. Ask: how do you do 2B reconciliation today, how long does it take per client, which tool do you use, what goes wrong, what would you pay for. **At least one must be a partner** (the person who decides whether to pay).
  2. Ask one of them to be the pilot firm for Phase 11, so the relationship starts now.
  3. Record each firm's manual baseline (minutes per invoice) so the MVP gate and the pilot can be compared against it.
- **Progress:** interview 1 done (staff member at an accountant firm). They match the client's Excel against the 2B Excel with VLOOKUP, at about **30 minutes per 30 entries (~1 min/invoice)**, with no reconciliation software. Follow-up questions are listed in `docs/decisions/0002-discovery-findings.md`.
- **Output:** interview notes in `private_data/interviews/` and a one-page summary in `docs/decisions/0002-discovery-findings.md`.
- **Done when:** you can name the top 3 pain points in the CAs' own words.

### −1.2 Real masked samples

- **Tasks:** get at least one masked real GSTR-2B (JSON and Excel), one Tally purchase register export, and one **client-made purchase sheet** (the kind firms VLOOKUP against today). Store them in the gitignored `private_data/`. Compare them with the official 2B API spec and note every field you'll need.
- **Output:** a verified field list for `gstr2b_fields.py` and a list of real header variants for the purchase register.
- **Done when:** the Phase 1 generator can be designed from real formats, not guesses.

### −1.3 Competitor check

- **Tasks:** try or read about TallyPrime's built-in GSTR-2B reconciliation, ClearTax, Suvit and one or two others. Note what they do well and what CAs still complain about.
- **Output:** a short table in `docs/decisions/0002-discovery-findings.md`.
- **Done when:** you can say in one sentence why a CA would use this instead of what they have. (Likely answer: WhatsApp bill collection, supplier follow-up and the multi-client view, not reconciliation alone.)

### −1.4 GST questions for a CA

- **Tasks:** get answers, and record each one in `docs/decisions/`:
  1. Current valid GST rates after the GST 2.0 changes (22 Sep 2025), and which legacy rates still appear on invoices.
  2. How IMS (Invoice Management System) accept / reject / pending actions affect 2B, and whether the tool should produce an IMS action list.
  3. Wrong tax split / place of supply. Research so far (recorded in `0002`): Tally and the portal both derive IGST vs CGST+SGST from place of supply, so a books-vs-2B split difference is rare; the common case is an out-of-state supplier charging CGST+SGST, which 2B itself flags as ITC not available (POS reason). Confirm with a CA how often each happens and what the firm does about it.
  4. Same invoice and amount, dates a few days apart: match or flag? What tolerance?
  5. How to treat `itcavl = N`, reverse-charge invoices and credit notes in the ITC summary.
  6. Invoices from earlier months or the previous FY appearing in this month's 2B, and the ITC time limit.
- **Output:** one decision file per answer.
- **Done when:** every question has an answer or is explicitly marked "unknown, flag for review".

**Phase done when:** you have real sample formats, answered GST questions, a named pilot CA, and a written project goal (portfolio vs product).

## Phase 0 — Foundation (Week 1)

**Feature:** a running, tested, multi-tenant backend skeleton that every later phase plugs into.

### 0.1 Repo and environment

- **Tasks:**
  1. Create the GitHub repo `gst-recon-agent` with the folder structure above.
  2. Set up Python 3.12 with `uv` or `venv`, plus `ruff` (lint) and `pre-commit`.
  3. Add `.env.example` (DB URL, LLM key, WhatsApp token placeholders) and a short README.
- **Output:** a clean repo that anyone can clone and run.
- **Done when:** `make dev` (or one command) starts the API on your machine.

### 0.2 Database schema

- **Tasks:** create only the tables Phases 0–4 need, with SQLAlchemy models and an Alembic migration. Later phases add their own tables (`messages`, supplier contacts, ledger maps…) through their own migrations.
  1. `firms`, `users` (role: partner / staff), `clients` (name, GSTIN, state code, phone).
  2. `import_batches`: client, period, file type (2B / books), document id, uploaded\_by, superseded\_by. Every imported row belongs to a batch, so re-uploads never delete rows that reviews point to.
  3. `purchase_invoices`: batch, client, period (YYYYMM), supplier GSTIN, supplier name, invoice number (raw + normalised parts + `normaliser_version`), date, taxable value, IGST, CGST, SGST, cess, total, document type, source (tally / extracted / manual).
  4. `gstr2b_invoices`: the same fields plus `itcavl`, `rsn`, reverse charge, place of supply, IRN, supplier filing date and supplier tax period.
  5. `match_results`: book invoice id, 2B invoice id, match status, review state, method (exact / fuzzy / manual / carried\_forward), confidence, reason, book period, 2B period, reviewed\_by.
  6. `documents` (uploaded files) and `audit_log`.
- **Output:** a migration that builds the core schema in an empty database.
- **Done when:** `alembic upgrade head` runs cleanly and every money column is `NUMERIC(14,2)`, never float.

### 0.3 API skeleton

- **Tasks:** FastAPI app with routers per module, a `/health` endpoint, settings via pydantic-settings, structured logging, and one global error handler.
- **Output:** auto-generated API docs at `/docs`.
- **Done when:** `/health` returns OK and reports whether the DB is reachable.

### 0.4 Auth and firm isolation

- **Tasks:**
  1. Email + password login returning a JWT.
  2. Every table that holds client data carries `firm_id`; every query filters by it.
  3. Turn on Postgres row-level security as a second safety layer. The app connects as a **non-owner** role (owners and superusers bypass RLS), every client-data table uses `ENABLE` + `FORCE ROW LEVEL SECURITY`, and each request sets `SET LOCAL app.firm_id` inside its transaction.
  4. Hash passwords with argon2 or bcrypt.
- **Output:** two test firms that cannot see each other's data.
- **Done when:** a test that logs in as Firm A and requests Firm B's client gets a 404, **and** a second test running raw SQL as the app role with Firm A's `app.firm_id` sees zero Firm B rows.

### 0.5 Docker and CI

- **Tasks:** `docker-compose.yml` with api, postgres and redis; a GitHub Actions workflow that runs ruff and pytest on every push.
- **Output:** a green CI badge in the README.
- **Done when:** a fresh clone + `docker compose up` works, and CI passes.

**Phase done when:** the API runs in Docker, the schema migrates, firm isolation is tested, and CI is green.

## Phase 1 — Synthetic Test Data Generator (Weeks 2–3)

**Feature:** a command that creates realistic fake GSTR-2B and purchase-register files with planted errors and an answer key. It lets you test everything without a GSTIN or portal login.

### 1.1 GSTIN generator and validator

- **Tasks:**
  1. Write `make_gstin(state, pan, entity)`: 2-digit state code + 10-character PAN (5 letters, 4 digits, 1 letter) + entity number + `Z` + check character.
  2. Write `is_valid_gstin()` using the mod-36 checksum (already tested in chat).
  3. Unit-test it on known-good samples such as `27AAPFU0939F1ZV`, plus deliberately broken ones.
- **Output:** `testdata/gstin.py` with 100% test coverage.
- **Done when:** every generated GSTIN passes the validator, and every one-character change fails it.

### 1.2 Supplier and invoice generator

- **Tasks:**
  1. Create fake suppliers with Faker (`en_IN` locale): name, state, GSTIN, and an invoice-number style per supplier (`INV/24-25/0045`, `45`, `GST-0045`).
  2. Create invoices: date inside the period, taxable value, GST rate taken from a **rate config keyed by effective date** (post-GST 2.0 rates for current periods, legacy 12 / 28% for older invoices; confirmed in Phase −1).
  3. Tax split: same state as the client → CGST + SGST (half each); different state → IGST.
  4. Round totals the way real bills do (to the rupee), so ±₹1 differences appear naturally.
  5. Include recurring invoices: some suppliers bill the same amount every month with consecutive invoice numbers (rent, AMC, fixed supplies).
  6. Include a few credit notes, reverse-charge invoices and invoices with `itcavl = N`.
- **Output:** an in-memory list of "true" invoices per client.
- **Done when:** a check confirms taxable + taxes = total (within ₹1) on every invoice.

### 1.3 GSTR-2B file writer

- **Tasks:**
  1. Write a JSON file shaped like the portal's 2B: supplier blocks (`ctin`, `trdnm`, `supfildt`, `supprd`), each with invoices (`inum`, `dt` as DD-MM-YYYY, `val`, `pos`, `rev`, `itcavl`, `rsn`, `irn`) and items (`rt`, `txval`, `igst`, `cgst`, `sgst`, `cess`). Note `itcavl` is invoice-level, not item-level.
  2. Also write the `cdnr` (credit/debit notes) and `b2ba` (amendments) sections, so Phase 2.1 has test data for them.
  3. Also write an Excel version, because many CAs download that instead.
  4. Keep field names in one config file, checked against the real masked file from Phase −1.
- **Output:** `GSTR2B_<gstin>_<MMYYYY>.json` and `.xlsx`.
- **Done when:** the files open cleanly and match the official API spec on the GST developer portal for the B2B section.

### 1.4 Purchase register writer

- **Tasks:**
  1. Write an Excel file shaped like a Tally purchase register: Date, Particulars (supplier), Voucher No, Supplier Invoice No, GSTIN/UIN, Taxable Value, IGST, CGST, SGST, Gross Total. Vary the header names between datasets ("Bill No" vs "Supplier Invoice No") so Phase 2's column mapper gets tested.
  2. Also write a **client-made purchase sheet**, because many firms receive the client's own Excel rather than a Tally export: title rows above the header, no voucher number, a blank row or two, a subtotal/total row, amounts typed as text (`"1,18,000"`, `"₹ 500"`), and mixed date formats (`12-10-2025`, `12/10/25`, real Excel dates). Shape it on the masked sample from Phase −1 once available.
- **Output:** `purchase_register_<client>_<MMYYYY>.xlsx` (Tally style) and `purchase_sheet_<client>_<MMYYYY>.xlsx` (client-made style).
- **Done when:** it opens in Excel and looks like a real export.

### 1.5 Error injector and answer key

- **Tasks:**
  1. Copy the true invoices into both files, then apply errors at configurable rates:
     - drop from 2B (supplier didn't file), drop from books
     - change number format, ±₹1 rounding, real amount difference
     - duplicate in books, duplicate in 2B
     - supplier booked under a different GSTIN of the same PAN (head office vs branch, old registration)
     - a few one-character GSTIN typos, in client-made sheets only (these must be caught by import validation, not by matching)
     - date shift of a few days
     - wrong place of supply on the supplier side: out-of-state supplier charging CGST+SGST, reported in 2B with `itcavl = N` and the POS reason
     - a rare books-vs-2B tax split difference (IGST in one file, CGST+SGST in the other, same total)
     - late filing: invoice is missing from this period's 2B and appears in the next period's 2B
  2. Add **false-match traps** that look alike but are different invoices. The engine must never match them:
     - **near-twins:** same supplier, same amount, consecutive numbers (`…0123` / `…0124`)
     - **FY collisions:** `INV/23-24/0045` vs `INV/24-25/0045`
     - **series collisions:** `A45` vs `B45` from the same supplier
  3. Write `answer_key.csv`: one row per invoice on each side with its expected status **and the id of its expected partner** (or blank), so wrong pairings count as false matches.
  4. Use a fixed random seed so every run is reproducible.
- **Output:** paired files + answer key.
- **Done when:** the answer key accounts for every invoice in both files, and every trap type appears in `nasty`.

### 1.6 Command-line tool and standard datasets

- **Tasks:**
  1. CLI: `python -m testdata generate --clients 5 --invoices 200 --error-rate 0.15 --seed 42`.
  2. Commit three standard datasets: **easy** (5% errors), **realistic** (15%), **nasty** (35%, every error type and trap, messy headers, at least one client using the client-made sheet style). Each covers two consecutive periods, so late filing can be tested.
  3. Fix the xlsx metadata (openpyxl writes created/modified timestamps) so output is deterministic.
- **Output:** `testdata/datasets/{easy,realistic,nasty}/`.
- **Done when:** one command regenerates all three, byte-for-byte identical (a CI check compares checksums).

**Phase done when:** three reproducible datasets with answer keys exist and are used by CI.

## Phase 2 — GSTR-2B and Purchase Register Import (Weeks 4–5)

**Feature:** the CA uploads a 2B file and a purchase register, and the system turns them into clean, validated rows in the database.

### 2.1 GSTR-2B JSON parser

- **Tasks:**
  1. Define pydantic models for the 2B structure and parse the B2B section first. Load JSON with `json.loads(..., parse_float=Decimal)` so amounts never pass through float.
  2. Flatten supplier blocks into one row per invoice (sum item-level tax into invoice-level totals).
  3. Add credit/debit notes (`cdnr`) and amendments (`b2ba`) as a second step, stored with a document-type field. Credit notes carry a negative sign in ITC totals.
- **Output:** `importers/gstr2b_json.py`.
- **Done when:** all three synthetic 2B files load, and row totals equal the file's own totals.

### 2.2 GSTR-2B Excel parser

- **Tasks:** read the B2B sheet, skip the portal's multi-row headers, map columns to the same pydantic model as 2.1. Read amount cells as text or convert with `Decimal(str(value))`; never `Decimal(float)`.
- **Output:** `importers/gstr2b_excel.py`.
- **Done when:** the JSON and Excel versions of the same dataset produce identical rows.

### 2.3 Purchase data parser with column mapping (Tally export or client's own Excel)

- **Tasks:**
  1. Accept the **same two files staff use today**: a Tally purchase register export, or the client's own Excel sheet.
  2. Find the header row even when it isn't row 1 (title rows above it). Auto-detect columns from a synonym list ("Supplier Invoice No" = "Bill No" = "Ref No"; "GSTIN/UIN" = "Party GSTIN").
  3. Unknown headers: ask the LLM to suggest a mapping, then show it to the user to confirm. Never apply it silently.
  4. Save the confirmed mapping per client, so next month's upload maps automatically.
  5. Clean client-made sheets without guessing: parse amounts typed as text (`"1,18,000"`, `"₹ 500"`) straight to `Decimal`; parse dates in the known formats and **flag ambiguous ones** (e.g. `03/04/25`) rather than picking one; report blank rows and subtotal/total rows as "non-invoice rows" with row numbers (flag, never drop).
- **Output:** `importers/purchase_register.py` + a `column_mappings` table.
- **Done when:** the "nasty" dataset's messy headers map correctly after one confirmation, and the client-made sheets import with every non-invoice row and ambiguous date listed in the validation report.

### 2.4 Validation report

- **Tasks:** check every row and flag, never drop:
  1. GSTIN fails the checksum.
  2. CGST ≠ SGST, or the implied rate isn't valid **on the invoice date** (from the dated rate config).
  3. Tax type doesn't fit the states (IGST on an intra-state supply, or CGST+SGST on an inter-state one).
  4. Date outside the period (a warning only for 2B, which legitimately contains earlier invoices).
  5. Taxable + taxes doesn't equal total (beyond ₹1).
  6. Exact duplicate rows inside one file.
- **Output:** an import summary: rows read, rows valid, warnings with row numbers.
- **Done when:** every planted data-quality error in the "nasty" set appears in the warnings.

### 2.5 Upload API and file storage

- **Tasks:**
  1. `POST /clients/{id}/periods/{yyyymm}/uploads` accepts a file plus its type (2B or books).
  2. Store the original file (local disk now, S3-compatible storage later) and record it in `documents`.
  3. Each upload creates an `import_batch`. Re-uploading the same period supersedes the old batch: active rows are never doubled, and old rows stay so reviews and `audit_log` entries still point to something.
  4. Hash each file; uploading an identical file is a no-op.
- **Output:** working upload endpoints visible in `/docs`.
- **Done when:** uploading the same file twice leaves the active row count unchanged, and re-uploading after a review keeps the audit trail intact.

**Phase done when:** all three synthetic datasets import with zero parse errors, and every invalid row shows up in the validation report.

## Phase 3 — Reconciliation Engine (Weeks 6–7)

**Feature:** match every book invoice to its 2B invoice and give each one a status the CA can trust. This is the heart of the product, so it gets the most testing. The evaluation harness is built second, so every pass after it is measured.

### 3.1 Normalisation and status enums

- **Tasks:**
  1. Split each invoice number into parts and keep the raw value: `prefix` (letters before the number), `fy` (`24-25`, `2024-25` → `2425`), `core` (uppercased, symbols removed, leading zeros stripped), `suffix`. Store a `normaliser_version`.
  2. Define **compatible**: cores equal, and prefix and FY each equal or missing on one side. Different FY or different prefix is a **conflict**.
  3. Amounts: Python `Decimal`, compared in paise. Never float. GSTINs uppercase and trimmed; dates as real date objects.
  4. Create `recon/status.py` with the match-status enum, the review-state enum and the ITC-eligibility field (see CLAUDE.md).
- **Output:** `recon/normalise.py` and `recon/status.py`, with a test for every rule.
- **Done when:** `INV/24-25/0045`, `INV-0045`, `0045` and `45` are all compatible, while `INV/23-24/0045` vs `INV/24-25/0045` and `A45` vs `B45` are conflicts.

### 3.2 Evaluation harness (built before the matching passes)

- **Tasks:**
  1. A script (`python -m app.recon.evaluate`) that runs the engine on each dataset and compares the output with `answer_key.csv`, checking both **status** and **partner id**.
  2. Report precision and recall per status, and the most important number: **false matches** (marked matched when they shouldn't be, or matched to the wrong partner).
  3. Add it to CI. It fails the build if false matches > 0 or accuracy on `nasty` < 95%. Until the engine is complete, CI enforces only the false-match rule.
- **Output:** an accuracy table printed on every CI run.
- **Done when:** the harness runs against a stub engine (everything unmatched) and prints a correct table with 0 false matches.

### 3.3 Exact match pass

- **Tasks:** match on supplier GSTIN + compatible invoice number, with taxable value **and each tax head** (IGST, CGST, SGST, cess) within tolerance (default ±₹1, configurable per firm). Mark these `matched` with method `exact`. Same total but a different tax split → `tax_head_mismatch` (rare; see CLAUDE.md).
- **Output:** first-pass results in `match_results`.
- **Done when:** on the "easy" dataset, every exact pair the answer key lists is matched, and the evaluation shows 0 false matches.

### 3.4 Fuzzy match pass and GSTIN check

- **Tasks:**
  1. For leftovers with the same supplier GSTIN: compare the **non-digit parts** of invoice numbers with `rapidfuzz`. If the digit sequences differ, they are different invoices. Never fuzzy-match them. Amounts within tolerance, dates within the firm's tolerance.
  2. Pairs scoring 75–90, or pairs blocked only by a prefix/FY conflict, become `probable_match`. They never count as matched.
  3. For leftovers with a compatible invoice number and the same amount but a different GSTIN with the **same PAN** (branch / head office): mark `gstin_mismatch`, not matched. GSTIN typos are not handled here; the import checksum validation (2.4) catches them.
  4. Score every candidate pair and assign one-to-one (best score first, ties broken by book id then 2B id), so one 2B invoice can never match two book entries and runs are deterministic.
- **Output:** fuzzy matches with a confidence score.
- **Done when:** format and rounding errors in the "realistic" set are matched, no 2B row is used twice, and **every near-twin, FY-collision and series-collision trap in "nasty" stays unmatched**.

### 3.5 Cross-period carry-forward and classification of leftovers

- **Tasks:**
  1. Before marking a book invoice `missing_in_2b`, match it against unmatched 2B rows from later periods (and match earlier unmatched book rows against the new 2B). Record both periods on the match.
  2. Give every remaining invoice exactly one status:
     - `missing_in_2b`: in books, not in 2B (ITC at risk).
     - `missing_in_books`: in 2B, not in books.
     - `amount_mismatch`: same supplier + invoice, amount outside tolerance.
     - `tax_head_mismatch`: same total, different tax split (rare).
     - `duplicate_in_books` / `duplicate_in_2b`: same supplier + invoice entered twice on one side.
     - `date_mismatch`: same invoice and amount, date further apart than tolerance.
- **Output:** a complete status for every invoice on both sides.
- **Done when:** the count of invoices with no status is zero on all datasets, and late-filed invoices in the two-period datasets are matched in the second period.

### 3.6 LLM explainer (unclear cases only)

- **Tasks:**
  1. Send only `probable_match` pairs to the LLM, with both records.
  2. Ask for strict JSON: `{"likely_same": true/false, "reason": "..."}`.
  3. Store the answer as a **suggestion**. The LLM never changes a status or an amount on its own; only a user's review does.
- **Output:** plain-English reasons the CA sees, such as "same invoice; supplier added a prefix".
- **Done when:** every LLM call is logged with its input and output, and the evaluation numbers are identical with the LLM switched off.

### 3.7 ITC summary

- **Tasks:** compute per client and period: ITC matched and safe to claim (matched **and** `itcavl = Y`, not reverse charge), matched but not eligible (`itcavl = N`, with the `rsn` reason in plain words, e.g. "supplier charged local tax but you are in another state; ask them to amend"), reverse-charge ITC, credit-note reductions, ITC at risk (missing in 2B), invoices to review, and the rupee value of each.
- **Output:** a summary object the dashboard and reports use.
- **Done when:** summary totals equal the sum of the invoice rows, checked by a test, and an `itcavl = N` invoice never counts as safe.

**Phase done when:** the evaluation harness shows zero false matches on all datasets (traps included), every invoice gets a status, and the engine gives identical results without the LLM.

## Phase 4 — Exception Review Dashboard (Weeks 8–9)

**Feature:** a web screen where the CA uploads files, runs reconciliation, and reviews only the invoices that need attention. After this phase you have a usable MVP.

### 4.1 App shell

- **Tasks:** React + Vite + Tailwind app with a login page, a client list, a client-add form (name, GSTIN, state) and a period picker (month/year).
- **Output:** a logged-in user can reach any client's month.
- **Done when:** a staff user sees only their own firm's clients.
- **Status:** done (2026-12-09). Frontend in `frontend/`; checked by `frontend/e2e/isolation.spec.ts` in CI.

### 4.2 Reconciliation run screen

- **Tasks:**
  1. Two upload boxes (GSTR-2B, purchase register) showing the Phase 2 validation summary after upload.
  2. A **Reconcile** button that starts a background job, with a progress indicator.
  3. Summary cards: invoices matched, ITC safe (₹), ITC at risk (₹), items to review.
- **Output:** one screen from upload to result.
- **Done when:** a 200-invoice dataset reconciles in under 30 seconds end to end. (Manual baseline from Phase −1: about 1 minute per invoice with VLOOKUP, i.e. over 3 hours for 200.)

### 4.3 Exception table

- **Tasks:**
  1. A filterable table by status (missing in 2B, amount mismatch, etc.), sorted by rupee value so the biggest risks come first.
  2. Click a row to see the book record and the 2B record side by side, with differing fields highlighted.
  3. Show the LLM's reason where there is one, labelled as a suggestion.
  4. Show ITC eligibility next to the status, so "matched but `itcavl = N`" is visible, with the 2B reason in plain words and the suggested action.
- **Output:** the main working screen for staff.
- **Done when:** a CA can find the largest ITC-at-risk invoice in one click.

### 4.4 Review actions and audit trail

- **Tasks:**
  1. Actions: accept a suggested match, reject it, manually match two rows, mark resolved with a note. These change the **review state**; the engine's match status is kept as it was.
  2. Every action is written to `audit_log` with user, time, old and new status / review state, and note.
  3. Re-running reconciliation keeps review decisions for rows that haven't changed.
- **Output:** a fully reviewable, traceable month.
- **Done when:** after review, the audit log can replay exactly who changed what.

### 4.5 Reports

- **Tasks:**
  1. Excel export with one sheet per status plus a summary sheet.
  2. A one-page PDF summary the CA can send to the client (ITC claimed, ITC at risk, suppliers to follow up).
  3. If confirmed useful in Phase −1: an IMS action list (which 2B invoices to accept, reject or keep pending).
- **Output:** downloadable reports per client per month.
- **Done when:** the Excel totals match the dashboard's summary cards.

**Phase done when:** a person who has never seen the app can upload two files, reconcile, review exceptions and download a report without help.

> **MVP gate:** show the product to 1–2 CAs here, using synthetic data. Ask them three things: what's missing, what's confusing, and would they pay for it. Adjust Phases 5–11 based on their answers before building further.
>
> **Benchmark demo:** reproduce the Phase −1 baseline. Take 30 entries (the masked sample if you have it, otherwise a synthetic client-made sheet plus its 2B Excel) and show them reconciled in under a minute, with only the exceptions left to review. Time how long a staff member then takes to clear those exceptions, and compare it with their ~30 minutes by VLOOKUP.

## Phase 5 — Invoice Extraction from Photos and PDFs (Weeks 10–11)

**Feature:** turn a bill photo or PDF into a structured purchase-invoice row that flows straight into reconciliation.

### 5.1 Ground-truth test set

- **Tasks:**
  1. Collect 50 real **B2B tax invoices** (with a buyer GSTIN), ideally masked bills from the pilot CA or a family business, with the owner's consent. Shop and restaurant bills are mostly B2C and don't represent the real input.
  2. Photograph some badly on purpose: blurry, angled, crumpled, low light.
  3. Type the correct values for each into `extraction_truth.csv`.
- **Output:** a labelled test set (keep it private; never commit real bills to a public repo).
- **Done when:** 50 bills with ground truth for every key field.

### 5.2 Pre-processing and cheap wins

- **Tasks:**
  1. Digital PDFs: extract text directly with `pdfplumber` before trying any vision model.
  2. E-invoices: decode the signed QR code. It already carries seller GSTIN, buyer GSTIN, document number, date and invoice value, which is far more reliable than reading text.
  3. Images: fix rotation, resize, and convert to a standard format.
- **Output:** a router that picks the cheapest reliable method per file.
- **Done when:** QR-coded invoices are read with no LLM call at all.

### 5.3 Vision LLM extraction

- **Tasks:**
  1. Send the image with a strict JSON schema: supplier GSTIN, supplier name, buyer GSTIN, invoice number, date, taxable value, CGST, SGST, IGST, cess, total.
  2. Temperature 0, and reject any response that doesn't fit the schema (retry once).
  3. Log cost and time per call.
- **Output:** `extraction/vision.py`.
- **Done when:** every test bill returns valid JSON.

### 5.4 Validation and confidence

- **Tasks:**
  1. Check the GSTIN checksum, taxable + taxes ≈ total, a plausible rate, and that the buyer GSTIN equals the client's GSTIN.
  2. Any failed check → status `needs_review` with the reason, shown next to the image in the dashboard.
- **Output:** a confidence flag on every extracted invoice.
- **Done when:** no invoice that fails a check reaches reconciliation unreviewed.

### 5.5 Accuracy measurement

- **Tasks:** compare outputs with `extraction_truth.csv` field by field; report accuracy per field and per photo quality.
- **Output:** an accuracy table you can quote in interviews.
- **Done when:** ≥ 95% accuracy on GSTIN, invoice number and total for clear photos, and every wrong value on bad photos is caught by 5.4.

### 5.6 Hand-off to reconciliation

- **Tasks:** save extracted invoices into `purchase_invoices` with `source = extracted`, linked to the original image in `documents`.
- **Output:** extracted bills appear in the Phase 4 dashboard like any other row.
- **Done when:** a bill photo goes in and the reconciled result comes out, with no manual typing.

**Phase done when:** the accuracy targets in 5.5 are met and extracted bills reconcile end to end.

## Phase 6 — WhatsApp Document Inbox (Weeks 12–14)

**Feature:** clients send bills to a WhatsApp number; the system files, reads and acknowledges them automatically.

### 6.1 WhatsApp Cloud API setup

- **Tasks:**
  1. Create a Meta developer app and add WhatsApp; use the free test phone number for development.
  2. Build the webhook verification endpoint and expose your local server with `ngrok` while developing.
  3. Store the access token in `.env`, never in code.
- **Output:** a message sent to the test number reaches your server.
- **Done when:** the webhook logs incoming text and image messages.

### 6.2 Receive and store media

- **Tasks:**
  1. For image and PDF messages, download the file using its media ID and save it to storage.
  2. Hash each file and skip duplicates (clients often resend the same photo).
  3. Return 200 to the webhook immediately, and do all processing in a background job.
- **Output:** every received bill saved once in `documents`.
- **Done when:** sending the same photo twice stores it once.

### 6.3 Identify the client

- **Tasks:**
  1. Map the sender's phone number to a client (a client can have several numbers).
  2. Unknown number → ask for the business name or GSTIN, then put it in a queue for the firm to approve.
- **Output:** every document is linked to the right client.
- **Done when:** a document from an unknown number never lands in a real client's account without approval.

### 6.4 Processing pipeline

- **Tasks:** document saved → Phase 5 extraction → the invoice date decides the period → row added to `purchase_invoices`.
- **Output:** bills sent on WhatsApp appear in the dashboard within a minute.
- **Done when:** 20 photos sent in a burst are all processed with none lost.

### 6.5 Replies in Hindi and English

- **Tasks:**
  1. Send one combined acknowledgement after a burst, not one per photo: "12 bills received for October. 2 are unclear, please resend."
  2. Language per client (Hindi or English) is a setting.
  3. Free-form replies are only allowed within 24 hours of the client's last message; anything outside that window must use a pre-approved message template.
- **Output:** clients always know what was received.
- **Done when:** a blurry photo triggers a resend request naming that bill.

### 6.6 Inbox view in the dashboard

- **Tasks:** a firm-wide inbox listing documents by client, with image, extraction status and any review flag.
- **Output:** staff see everything that came in today on one screen.
- **Done when:** staff can fix or reassign a document without leaving the inbox.

**Phase done when:** a client can send bills on WhatsApp and the CA sees them extracted and ready to reconcile, with no manual step.

## Phase 7 — Supplier Follow-up Agent (Week 15)

**Feature:** for every invoice missing from 2B, draft a message to the supplier, get the CA's approval, send it, and track whether the supplier fixed it.

### 7.1 Supplier contact book

- **Tasks:** store phone and email per supplier GSTIN (shared across clients of the same firm); import contacts from an Excel sheet; list suppliers with missing contacts.
- **Output:** a `suppliers` screen in the dashboard.
- **Done when:** the system can tell, for every missing-in-2B invoice, whether a contact exists.

### 7.2 Draft generation

- **Tasks:**
  1. Group missing invoices by supplier, so each supplier gets one message listing all of them.
  2. Facts (invoice numbers, dates, amounts, client name) are inserted from the database by code. The LLM only writes the polite surrounding text, in Hindi or English.
  3. A final check confirms every number in the draft matches the database.
- **Output:** one draft per supplier per period.
- **Done when:** a test that alters an amount in a draft is caught by the check.

### 7.3 Approval flow

- **Tasks:** a review screen where the CA edits, approves or skips each draft, with bulk approve. Nothing is ever sent without approval in this version.
- **Output:** an approved-messages queue.
- **Done when:** the audit log shows who approved each message.

### 7.4 Sending

- **Tasks:**
  1. Email via SMTP or a transactional email service, sent from the firm's name.
  2. WhatsApp via an approved message template (required because this is a business-initiated message).
- **Output:** delivered messages with delivery status saved in `messages`.
- **Done when:** a test supplier receives both email and WhatsApp versions.

### 7.5 Tracking and auto-resolution

- **Tasks:**
  1. Status per message: sent, delivered, replied.
  2. When next month's 2B is uploaded, automatically mark invoices that now appear as resolved.
  3. Suggest a reminder after a set number of days with no fix.
- **Output:** a follow-up tracker per client.
- **Done when:** an invoice that appears in the next 2B is closed with no manual action.

**Phase done when:** missing invoices turn into approved, sent, tracked messages, and fixed ones close automatically.

## Phase 8 — Ask-Your-Data with NL2SQL (Week 16, optional)

**Feature:** the CA types a question in plain English or Hinglish and gets an answer from the firm's own data. Reuse what you learned building your Hybrid NL2SQL Query Engine.

> **Optional phase.** It adds the least value for a CA. Build it only if the Phase −1 goal is portfolio-first or the pilot firm asks for it; otherwise skip to Phase 9.

### 8.1 Safe read-only views

- **Tasks:**
  1. Create simple views: `v_invoices`, `v_match_results`, `v_itc_summary`, `v_suppliers`, with clear column names.
  2. Create every view `WITH (security_invoker = true)`. Without it, a view runs with its owner's rights and **bypasses row-level security**.
  3. Create a read-only database role that can only `SELECT` from these views, with row-level security on `firm_id`.
- **Output:** a safe surface the LLM can query.
- **Done when:** the role cannot read base tables or write anything, and cannot see another firm's rows through any view, proven by tests.

### 8.2 Prompt and examples

- **Tasks:** a schema description of the views plus 20 example question → SQL pairs drawn from real CA questions ("Which clients have more than ₹50,000 ITC at risk this month?", "Suppliers late three months in a row").
- **Output:** `nl2sql/prompt.py`.
- **Done when:** the examples cover every view at least twice.

### 8.3 SQL generation with guardrails

- **Tasks:**
  1. Parse the generated SQL with `sqlglot`; allow only a single `SELECT` on the approved views.
  2. Add `LIMIT` automatically and set a statement timeout.
  3. Run under the read-only role, so firm filtering is enforced by the database, not the prompt.
- **Output:** a query runner that refuses anything unsafe.
- **Done when:** prompt-injection tests ("ignore rules, drop table") are all refused.

### 8.4 Answer display

- **Tasks:** show the result as a table plus a one-line summary, with a "show SQL" toggle for transparency.
- **Output:** a chat box on the dashboard.
- **Done when:** a non-technical user gets a readable answer for each example question.

### 8.5 Accuracy test set

- **Tasks:** 40 questions with expected results on the synthetic data, run in CI.
- **Output:** an NL2SQL accuracy score.
- **Done when:** ≥ 90% of questions return the expected result.

**Phase done when:** the 40-question test passes at ≥ 90% and every unsafe query is blocked.

## Phase 9 — Tally XML Export (Weeks 17–18)

**Feature:** export reviewed purchase invoices that are **not yet in the books** (extracted from photos/PDFs or entered manually) as an XML file that imports straight into Tally Prime, so nobody re-types data.

> The purchase register comes *from* Tally, so exporting invoices that are already in it would double-book them. Only `source = extracted / manual` invoices are exported, and each is checked against the latest register first.

### 9.1 Learn the Tally import format

- **Tasks:**
  1. Install TallyPrime in its free Education mode for testing. In that mode vouchers can only be entered on certain dates (the 1st, 2nd and 31st of a month), so date your test vouchers accordingly.
  2. Export one purchase voucher you entered by hand as XML and study its structure: the envelope, the `VOUCHER` with `VCHTYPE="Purchase"`, and its ledger entries.
- **Output:** a reference XML file and notes in the repo.
- **Done when:** you can re-import Tally's own exported voucher successfully.

### 9.2 Ledger mapping

- **Tasks:**
  1. Per client, map each supplier to a Tally ledger name, and each GST rate to purchase and tax ledgers (for example "Purchase @18%", "Input CGST 9%", "Input SGST 9%").
  2. A mapping screen that suggests matches by name and lets the CA confirm.
  3. Optionally generate XML that creates missing supplier ledgers first.
- **Output:** a saved ledger map per client.
- **Done when:** every invoice to export has a mapped ledger, or is listed as unmapped.

### 9.3 XML generator

- **Tasks:** build vouchers from reviewed, not-yet-booked invoices: dates as YYYYMMDD, correct debit/credit signs, XML escaping of names (`&`, `<`), voucher number and supplier invoice number filled in.
- **Output:** `tally/export.py` producing one file per client per month.
- **Done when:** the generated file passes an XML schema check you write from 9.1, and an invoice already present in the register is never exported.

### 9.4 Import test

- **Tasks:**
  1. Import the generated file into TallyPrime Education and check every voucher.
  2. Optional: push directly over Tally's local HTTP interface (usually port 9000) when Tally is running on the same office PC.
- **Output:** vouchers visible in Tally's day book.
- **Done when:** 50 synthetic invoices import with zero errors and totals equal the dashboard.

### 9.5 Error handling

- **Tasks:** read Tally's import response (created, altered, errors), show any failures in plain words, and allow re-export of only the failed vouchers.
- **Output:** an export history per client.
- **Done when:** a deliberately broken voucher is reported clearly and the rest still import.

**Phase done when:** a reviewed month exports to Tally in one click and imports cleanly.

## Phase 10 — Multi-Client Firm Dashboard (Weeks 19–20)

**Feature:** one screen where the firm's partner sees every client's status for the month and what needs attention before the deadline.

### 10.1 Status per client per month

- **Tasks:** a status that moves automatically through: documents pending → imported → reconciled → reviewed → exported, plus a manual "Filed" mark.
- **Output:** a `client_period_status` table updated by events from earlier phases.
- **Done when:** uploading, reconciling and reviewing a client moves its status with no manual step.

### 10.2 Firm overview grid

- **Tasks:**
  1. A grid of all clients with status, ITC at risk (₹), open exceptions and pending supplier follow-ups.
  2. A deadline countdown per client. GSTR-3B due dates differ between monthly filers and quarterly (QRMP) filers, so keep them as configurable settings rather than hard-coding them.
  3. Sort by risk: closest deadline and highest ITC at risk first.
- **Output:** the partner's home screen.
- **Done when:** a partner can see in five seconds which clients are behind.

### 10.3 Staff assignment and roles

- **Tasks:** assign clients to staff; staff see their own clients, partners see all; permissions checked on the server, not just hidden in the UI.
- **Output:** role-based access across the app.
- **Done when:** a staff user requesting another staff member's client through the API is refused.

### 10.4 Daily summary

- **Tasks:** a morning email or WhatsApp message to the partner: clients behind schedule, ITC at risk, documents received yesterday.
- **Output:** a scheduled job that sends the summary.
- **Done when:** the summary's numbers match the grid.

### 10.5 Bulk actions

- **Tasks:** reconcile all clients that have both files uploaded, export all reviewed months to Tally, and send all approved follow-ups, each in one click with a progress view.
- **Output:** month-end work for 90 clients started from one screen.
- **Done when:** a bulk run over 50 synthetic clients finishes, with a per-client result list.

**Phase done when:** the partner manages the whole month from the overview grid, with role-based access tested.

## Phase 11 — Pilot with a Real CA Firm and Hardening (Weeks 21–24)

**Feature:** a secure, deployed product running one real month for a real CA firm, with measured results.

### 11.1 Security and data protection

- **Tasks:**
  1. HTTPS everywhere, encrypted database and file storage, secrets in a secrets manager or protected env file.
  2. Access logs, automatic daily backups with a tested restore.
  3. A privacy notice, a data-retention setting, and a "delete this client's data" function, in line with the DPDP Act.
  4. State clearly which data is sent to the LLM provider and where it is processed (it may be outside India). Offer a setting to turn LLM features off per firm.
- **Output:** a short security note you can hand to a CA.
- **Done when:** a restore from backup works and a client deletion removes every trace of that client's files and rows.

### 11.2 Deployment

- **Tasks:** deploy with Docker to a server in an India region, add error tracking (Sentry) and uptime monitoring, and set up a staging copy for testing changes.
- **Output:** a live URL for the pilot firm.
- **Done when:** a deploy to staging, then production, takes one command.

### 11.3 Pilot onboarding

- **Tasks:**
  1. Sign a simple confidentiality agreement with the pilot CA.
  2. Start with 5–10 of their clients. Offer a masking option or on-premise run if they prefer.
  3. Re-check the 2B field mappings (first verified in Phase −1) against their real (masked) files.
- **Output:** a real firm using the product on live data.
- **Done when:** the first real month is imported and reconciled.

### 11.4 Side-by-side comparison

- **Tasks:** for one month the firm's staff work as usual, and you run the tool on the same files. Compare: time per client (against the firm's own manual baseline, e.g. ~1 min/invoice with VLOOKUP), mismatches found by each, anything the tool marked matched wrongly.
- **Output:** a comparison sheet with real numbers.
- **Done when:** wrong matches = 0, and you know how many minutes per client the tool saves.

### 11.5 Fix, price and tell the story

- **Tasks:**
  1. Fix the top 5 problems the pilot found.
  2. Test a price with the pilot firm (for example, per client GSTIN per month).
  3. Write a short case study (with the firm's permission) for LinkedIn, your resume and the next sales conversation.
- **Output:** a paid or committed first customer and a case study.
- **Done when:** the pilot firm agrees to keep using it for the next month.

**Phase done when:** one real CA firm has used the product for a full month, the numbers show time saved with zero wrong matches, and they want to continue.
