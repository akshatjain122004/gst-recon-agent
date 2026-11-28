# 0008 — Uploads, import batches and file storage

**Status:** design decision (not a GST rule). Code: `app/api/uploads.py`, `app/db/imports.py`, `app/core/storage.py`.

1. **One active batch per client, period and file type**, enforced by a partial unique index (`uq_import_batches_one_active`). A re-upload creates a new batch, then the old one steps down (`is_active = false`, `superseded_by` = new). Old rows are never deleted, so match results, reviews and `audit_log` entries keep pointing at real rows. Uploads for one client are serialised by locking the client row.
2. **Identical file = no-op.** If the file's SHA-256 equals the active batch's document, the response is `unchanged` and nothing is written. The same file re-uploaded after a *different* version was imported is a real change and creates a new batch.
3. **Rejected files create no batch.** Unreadable files, and a 2B for another GSTIN or period, return 422 with the report; the active batch stays. The uploaded document is still recorded.
4. **Held-back rows are stored.** A row with an import error (today: invalid GSTIN) is stored with `held_back = true` and its issue codes; matching must skip it. A mistyped books GSTIN keeps its raw value in `supplier_gstin_raw`; `supplier_gstin` is set only when the format is right. Rows the columns can't hold (invoice number over 64 characters, a 2B supplier GSTIN in the wrong format) are listed in the report but not stored.
5. **Books need a confirmed mapping** (decision 0006). With no saved mapping for the file's header layout, the upload returns `needs_mapping` with the proposal; the file is stored and imported when the mapping is confirmed.
6. **Books source** is `tally` when a voucher number or voucher type column is mapped, else `client_sheet`. Neither is ever exported to Tally.
7. **Imports run in the request**, not as an RQ job: a period's file parses in well under a second. CLAUDE.md's background-job rule names extraction, reconciliation and sending. Revisit if real files are slow.
8. **Storage** is local disk under `STORAGE_DIR` (default `storage/uploads`, gitignored), content-addressed per firm: `<firm>/<sha[:2]>/<sha><ext>`. The `FileStore` interface is what an S3-compatible store will implement.

**Not done here (later phases):** carrying manual review decisions over to an unchanged row in the new batch belongs with the review screen (Phase 4), which owns review state.
