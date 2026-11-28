"""Store a validated import as a new batch, superseding the period's previous one.

Rules (CLAUDE.md, "Uploads are versioned import batches"):
- One active batch per client, period and file type (a partial unique index enforces it).
- Re-uploading creates a new batch and supersedes the old one. Old rows are never
  deleted, so reviews, match results and audit_log entries keep pointing at real rows.
- Uploads for the same client are serialised by locking the client row.
- Rows with an import error are stored with `held_back = true`; matching skips them.

Queries filter by firm_id explicitly; row-level security is the second layer.
"""

import re
import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.db import models as m
from app.db.enums import FileType, InvoiceSource
from app.importers.gstr2b_model import Gstr2bRow
from app.importers.purchase_register import BookRow
from app.importers.validation import ImportReport

_GSTIN_FORMAT = re.compile(m.GSTIN_PATTERN)
_UNSTORABLE = {"number_too_long"}  # rows the report lists but the columns can't hold


def lock_client(db: Session, firm_id: uuid.UUID, client_id: uuid.UUID) -> m.Client | None:
    return db.scalar(
        select(m.Client)
        .where(m.Client.id == client_id, m.Client.firm_id == firm_id)
        .with_for_update()
    )


def active_batch(
    db: Session, firm_id: uuid.UUID, client_id: uuid.UUID, period: str, file_type: FileType
) -> m.ImportBatch | None:
    return db.scalar(
        select(m.ImportBatch).where(
            m.ImportBatch.firm_id == firm_id,
            m.ImportBatch.client_id == client_id,
            m.ImportBatch.period == period,
            m.ImportBatch.file_type == file_type.value,
            m.ImportBatch.is_active,
        )
    )


def _issues_by_position(report: ImportReport) -> dict[int, list[str]]:
    codes: dict[int, list[str]] = defaultdict(list)
    for issue in report.issues:
        if issue.position is not None and issue.code not in codes[issue.position]:
            codes[issue.position].append(issue.code)
    return codes


def _clip(value: str | None, limit: int) -> str | None:
    return value[:limit] if value else value


def gstr2b_row_values(rows: list[Gstr2bRow], report: ImportReport) -> list[dict[str, Any]]:
    codes = _issues_by_position(report)
    held = set(report.excluded_positions)
    out = []
    for r in rows:
        if _UNSTORABLE & set(codes[r.position]) or not _GSTIN_FORMAT.match(r.supplier_gstin):
            continue  # listed in the report; the columns can't hold it
        out.append({
            "source_row": r.source_row or r.position,
            "supplier_gstin": r.supplier_gstin,
            "supplier_name": _clip(r.trade_name, 255),
            "invoice_number_raw": r.invoice_number,
            "invoice_date": r.invoice_date,
            "taxable_value": r.taxable_value,
            "igst": r.igst, "cgst": r.cgst, "sgst": r.sgst, "cess": r.cess,
            "total": r.invoice_value,
            "document_type": r.document_type.value,
            "section": r.section,
            "original_invoice_number": r.original_invoice_number,
            "original_invoice_date": r.original_invoice_date,
            "itc_available": r.itc_available,
            "itc_unavailable_reason": r.itc_reason,
            "reverse_charge": r.reverse_charge,
            "place_of_supply": r.place_of_supply,
            "irn": _clip(r.irn, 64),
            "supplier_filing_date": r.supplier_filing_date,
            "supplier_period": r.supplier_period,
            "diff_percent": r.diff_percent,
            "held_back": r.position in held,
            "import_issues": codes[r.position],
        })  # fmt: skip
    return out


def book_row_values(
    rows: list[BookRow], report: ImportReport, source: InvoiceSource
) -> list[dict[str, Any]]:
    codes = _issues_by_position(report)
    held = set(report.excluded_positions)
    out = []
    for r in rows:
        if _UNSTORABLE & set(codes[r.source_row]):
            continue
        gstin = r.supplier_gstin
        out.append({
            "source_row": r.source_row,
            "supplier_gstin": gstin if gstin and _GSTIN_FORMAT.match(gstin) else None,
            "supplier_gstin_raw": _clip(gstin, 64),
            "supplier_name": _clip(r.supplier_name, 255),
            "invoice_number_raw": r.invoice_number,
            "invoice_date": r.invoice_date,
            "taxable_value": r.taxable_value,
            "igst": r.igst, "cgst": r.cgst, "sgst": r.sgst, "cess": r.cess,
            "total": r.total,
            "document_type": r.document_type.value,
            "source": source.value,
            "voucher_no": _clip(r.voucher_no, 32),
            "voucher_type": _clip(r.voucher_type, 50),
            "held_back": r.source_row in held,
            "import_issues": codes[r.source_row],
        })  # fmt: skip
    return out


def store_import(
    db: Session,
    *,
    firm_id: uuid.UUID,
    client_id: uuid.UUID,
    period: str,
    file_type: FileType,
    document_id: uuid.UUID,
    user_id: uuid.UUID | None,
    report: ImportReport,
    rows: list[dict[str, Any]],
) -> tuple[m.ImportBatch, uuid.UUID | None]:
    """Create the new active batch with its rows; returns it and the superseded batch id.
    The caller holds the client lock (lock_client) for the whole transaction."""
    previous = active_batch(db, firm_id, client_id, period, file_type)
    batch = m.ImportBatch(
        firm_id=firm_id,
        client_id=client_id,
        period=period,
        file_type=file_type.value,
        document_id=document_id,
        uploaded_by=user_id,
        is_active=False,  # activated below, after the old batch steps down
        report=report.model_dump(mode="json"),
    )
    db.add(batch)
    db.flush()

    model = m.Gstr2bInvoice if file_type is FileType.GSTR2B else m.PurchaseInvoice
    common = {"firm_id": firm_id, "client_id": client_id, "batch_id": batch.id, "period": period}
    if rows:
        db.execute(insert(model), [{**common, **r} for r in rows])

    if previous is not None:
        previous.is_active = False
        previous.superseded_by = batch.id
        db.flush()
    batch.is_active = True
    db.flush()

    details = {"period": period, "file_type": file_type.value, "rows": len(rows),
               "held_back": sum(r["held_back"] for r in rows)}  # fmt: skip
    db.add(m.AuditLog(firm_id=firm_id, user_id=user_id, entity_type="import_batch",
                      entity_id=str(batch.id), action="import", details=details))  # fmt: skip
    if previous is not None:
        db.add(m.AuditLog(firm_id=firm_id, user_id=user_id, entity_type="import_batch",
                          entity_id=str(previous.id), action="supersede",
                          details={"superseded_by": str(batch.id)}))  # fmt: skip
    db.flush()
    return batch, previous.id if previous is not None else None
