"""Uploads: the CA sends a period's GSTR-2B or purchase register; it becomes an import batch.

POST   /clients/{id}/periods/{yyyymm}/uploads                        file + file_type
POST   /clients/{id}/periods/{yyyymm}/uploads/{document_id}/mapping  confirm books columns
GET    /clients/{id}/periods/{yyyymm}/uploads                        batches, newest first
GET    /clients/{id}/periods/{yyyymm}/uploads/{batch_id}/report      the validation report

Outcomes (`status`):
- imported (201): a new active batch; the previous one for the period is superseded.
- unchanged (200): the same file as the active batch: nothing changes.
- needs_mapping (202): a purchase register whose layout this client hasn't confirmed yet;
  the file is stored and the proposal returned. Confirm it with the mapping endpoint.
- rejected (422): the file can't be used at all (unreadable, a 2B for another GSTIN or
  period). Nothing is imported and the active batch stays.

Parsing a period's file takes well under a second, so imports run in the request; the
build plan's background jobs are extraction, reconciliation and sending.
"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, Path, Response, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import Ctx
from app.core.config import get_settings
from app.core.llm import get_llm
from app.core.storage import get_file_store, sha256_hex, storage_key
from app.db import models as m
from app.db.column_mappings import load_mapping, save_mapping
from app.db.enums import FileType, InvoiceSource
from app.db.imports import (
    active_batch,
    book_row_values,
    gstr2b_row_values,
    lock_client,
    store_import,
)
from app.importers.column_mapping import (
    ConfirmedMapping,
    DateOrder,
    ImportFileError,
    MappingError,
    MappingProposal,
    confirm_mapping,
    header_signature,
    propose_mapping,
    read_workbook,
)
from app.importers.gstr2b_excel import parse_gstr2b_xlsx
from app.importers.gstr2b_json import parse_gstr2b_json
from app.importers.gstr2b_model import ParseIssue
from app.importers.purchase_fields import BookField
from app.importers.purchase_register import parse_purchase_register
from app.importers.validation import ImportReport, validate_books, validate_gstr2b

router = APIRouter(prefix="/clients/{client_id}/periods/{period}/uploads", tags=["uploads"])

Period = Annotated[str, Path(pattern=r"^[0-9]{4}(0[1-9]|1[0-2])$", examples=["202510"])]
UploadStatus = Literal["imported", "unchanged", "needs_mapping", "rejected"]

_NOT_FOUND = HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")
_XLSX = b"PK\x03\x04"
_CONTENT_TYPES = {
    "json": "application/json",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


class UploadOut(BaseModel):
    status: UploadStatus
    document_id: uuid.UUID
    batch_id: uuid.UUID | None = None
    superseded_batch_id: uuid.UUID | None = None
    report: ImportReport | None = None
    proposal: MappingProposal | None = None


class MappingDecision(BaseModel):
    date_order: DateOrder
    assign: dict[str, BookField] = {}
    ignore: list[str] = []


class BatchOut(BaseModel):
    id: uuid.UUID
    period: str
    file_type: FileType
    is_active: bool
    superseded_by: uuid.UUID | None
    document_id: uuid.UUID | None
    original_filename: str | None
    rows_loaded: int | None
    rows_valid: int | None
    created_at: datetime


def _kind(data: bytes) -> Literal["json", "xlsx"] | None:
    if data.startswith(_XLSX):
        return "xlsx"
    if data.lstrip()[:1] in (b"{", b"["):
        return "json"
    return None


def _client(ctx: Ctx, client_id: uuid.UUID, *, lock: bool = True) -> m.Client:
    """The firm's client, or 404. Writes lock the row so a client's uploads run one at a
    time (the active-batch switch must not race)."""
    if lock:
        client = lock_client(ctx.db, ctx.firm_id, client_id)
    else:
        client = ctx.db.scalar(
            select(m.Client).where(m.Client.id == client_id, m.Client.firm_id == ctx.firm_id)
        )
    if client is None:
        raise _NOT_FOUND
    return client


def _unchanged(
    ctx: Ctx, client: m.Client, period: str, file_type: FileType, sha: str
) -> UploadOut | None:
    """The same file as the period's active batch: a no-op."""
    current = active_batch(ctx.db, ctx.firm_id, client.id, period, file_type)
    if current is None or current.document_id is None:
        return None
    doc = ctx.db.get(m.Document, current.document_id)
    if doc is None or doc.sha256 != sha:
        return None
    return UploadOut(
        status="unchanged",
        document_id=doc.id,
        batch_id=current.id,
        report=ImportReport.model_validate(current.report),
    )


def _rejected(report_issues: list[ParseIssue], file_type: FileType) -> ImportReport:
    return ImportReport(
        file_type=file_type.value,
        rows_read=0,
        rows_loaded=0,
        rows_valid=0,
        excluded_positions=[],
        issues=report_issues,
        counts={i.code: 1 for i in report_issues},
    )


def _file_level_error(report: ImportReport) -> bool:
    return any(i.severity == "error" and i.position is None for i in report.issues)


def _finish(
    ctx: Ctx,
    response: Response,
    *,
    client: m.Client,
    period: str,
    file_type: FileType,
    document: m.Document,
    report: ImportReport,
    rows: list[dict],
) -> UploadOut:
    if _file_level_error(report):
        response.status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
        return UploadOut(status="rejected", document_id=document.id, report=report)
    batch, superseded = store_import(
        ctx.db,
        firm_id=ctx.firm_id,
        client_id=client.id,
        period=period,
        file_type=file_type,
        document_id=document.id,
        user_id=ctx.user.id,
        report=report,
        rows=rows,
    )
    response.status_code = status.HTTP_201_CREATED
    return UploadOut(
        status="imported",
        document_id=document.id,
        batch_id=batch.id,
        superseded_batch_id=superseded,
        report=report,
    )


def _import_gstr2b(
    ctx: Ctx, response: Response, client: m.Client, period: str, document: m.Document, data: bytes
) -> UploadOut:
    kind = _kind(data)
    parsed = (
        parse_gstr2b_json(data.decode("utf-8", errors="replace"))
        if kind == "json"
        else parse_gstr2b_xlsx(data)
    )
    report = validate_gstr2b(parsed, client_gstin=client.gstin, period=period)
    return _finish(
        ctx,
        response,
        client=client,
        period=period,
        file_type=FileType.GSTR2B,
        document=document,
        report=report,
        rows=gstr2b_row_values(parsed.rows, report),
    )


def _import_books(
    ctx: Ctx, response: Response, client: m.Client, period: str, document: m.Document, data: bytes
) -> UploadOut:
    try:
        sheets = read_workbook(data)
        mapping = _saved_mapping(ctx, client.id, sheets)
        proposal = propose_mapping(sheets, saved=mapping, llm=get_llm())
    except ImportFileError as e:
        issue = ParseIssue(
            severity="error",
            code="unreadable_file",
            position=None,
            location="",
            field=None,
            message=str(e),
        )
        response.status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
        return UploadOut(
            status="rejected", document_id=document.id, report=_rejected([issue], FileType.BOOKS)
        )
    if mapping is None or mapping.signature != proposal.signature or proposal.needs_confirmation:
        response.status_code = status.HTTP_202_ACCEPTED
        return UploadOut(status="needs_mapping", document_id=document.id, proposal=proposal)
    parsed = parse_purchase_register(sheets, mapping)
    report = validate_books(parsed, client_gstin=client.gstin, period=period)
    source = (
        InvoiceSource.TALLY
        if {BookField.VOUCHER_NO, BookField.VOUCHER_TYPE} & set(mapping.columns)
        else InvoiceSource.CLIENT_SHEET
    )
    return _finish(
        ctx,
        response,
        client=client,
        period=period,
        file_type=FileType.BOOKS,
        document=document,
        report=report,
        rows=book_row_values(parsed.rows, report, source),
    )


def _saved_mapping(ctx: Ctx, client_id: uuid.UUID, sheets: dict) -> ConfirmedMapping | None:
    """The saved mapping for whichever header row in the file has one."""
    for rows in sheets.values():
        for row in rows[:30]:
            if any(v not in (None, "") for v in row):
                saved = load_mapping(ctx.db, ctx.firm_id, client_id, header_signature(row))
                if saved is not None:
                    return saved
    return None


@router.post("", status_code=status.HTTP_201_CREATED)
def upload(
    client_id: uuid.UUID,
    period: Period,
    ctx: Ctx,
    response: Response,
    file: Annotated[UploadFile, File()],
    file_type: Annotated[FileType, Form()],
) -> UploadOut:
    limit = get_settings().max_upload_bytes
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            f"File is larger than {limit // (1024 * 1024)} MB",
        )
    kind = _kind(data)
    if kind is None or (file_type is FileType.BOOKS and kind != "xlsx"):
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            "Upload the 2B as the portal's JSON or Excel (.xlsx), and the purchase register "
            "as Excel (.xlsx). Old .xls files: save as .xlsx first.",
        )
    client = _client(ctx, client_id)
    sha = sha256_hex(data)

    if (same := _unchanged(ctx, client, period, file_type, sha)) is not None:
        response.status_code = status.HTTP_200_OK
        return same

    name = (file.filename or f"upload.{kind}")[-255:]
    key = storage_key(ctx.firm_id, sha, name)
    get_file_store().put(key, data)
    document = m.Document(
        firm_id=ctx.firm_id,
        client_id=client.id,
        original_filename=name,
        content_type=_CONTENT_TYPES[kind],
        size_bytes=len(data),
        sha256=sha,
        storage_key=key,
        uploaded_by=ctx.user.id,
    )
    ctx.db.add(document)
    ctx.db.flush()
    if file_type is FileType.GSTR2B:
        return _import_gstr2b(ctx, response, client, period, document, data)
    return _import_books(ctx, response, client, period, document, data)


@router.post("/{document_id}/mapping", status_code=status.HTTP_201_CREATED)
def confirm_books_mapping(
    client_id: uuid.UUID,
    period: Period,
    document_id: uuid.UUID,
    body: MappingDecision,
    ctx: Ctx,
    response: Response,
) -> UploadOut:
    client = _client(ctx, client_id)
    document = ctx.db.scalar(
        select(m.Document).where(
            m.Document.id == document_id,
            m.Document.firm_id == ctx.firm_id,
            m.Document.client_id == client.id,
        )
    )
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Upload not found")
    if (same := _unchanged(ctx, client, period, FileType.BOOKS, document.sha256)) is not None:
        response.status_code = status.HTTP_200_OK
        return same
    data = get_file_store().get(document.storage_key)
    try:
        proposal = propose_mapping(read_workbook(data), llm=None)
        mapping = confirm_mapping(
            proposal, date_order=body.date_order, assign=body.assign, ignore=body.ignore
        )
    except ImportFileError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
    except MappingError as e:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, {"problems": e.problems}
        ) from None
    save_mapping(ctx.db, ctx.firm_id, client.id, mapping, proposal.headers, ctx.user.id)
    return _import_books(ctx, response, client, period, document, data)


def _batch_out(batch: m.ImportBatch, doc: m.Document | None) -> BatchOut:
    report = batch.report or {}
    return BatchOut(
        id=batch.id,
        period=batch.period,
        file_type=FileType(batch.file_type),
        is_active=batch.is_active,
        superseded_by=batch.superseded_by,
        document_id=batch.document_id,
        original_filename=doc.original_filename if doc else None,
        rows_loaded=report.get("rows_loaded"),
        rows_valid=report.get("rows_valid"),
        created_at=batch.created_at,
    )


@router.get("")
def list_uploads(client_id: uuid.UUID, period: Period, ctx: Ctx) -> list[BatchOut]:
    _client(ctx, client_id, lock=False)
    rows = ctx.db.execute(
        select(m.ImportBatch, m.Document)
        .outerjoin(
            m.Document,
            (m.Document.id == m.ImportBatch.document_id)
            & (m.Document.firm_id == m.ImportBatch.firm_id),
        )
        .where(
            m.ImportBatch.firm_id == ctx.firm_id,
            m.ImportBatch.client_id == client_id,
            m.ImportBatch.period == period,
        )
        .order_by(m.ImportBatch.created_at.desc(), m.ImportBatch.id)
    ).all()
    return [_batch_out(b, d) for b, d in rows]


@router.get("/{batch_id}/report")
def batch_report(
    client_id: uuid.UUID, period: Period, batch_id: uuid.UUID, ctx: Ctx
) -> ImportReport:
    _client(ctx, client_id, lock=False)
    batch = ctx.db.scalar(
        select(m.ImportBatch).where(
            m.ImportBatch.id == batch_id,
            m.ImportBatch.firm_id == ctx.firm_id,
            m.ImportBatch.client_id == client_id,
            m.ImportBatch.period == period,
        )
    )
    if batch is None or batch.report is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Upload not found")
    return ImportReport.model_validate(batch.report)
