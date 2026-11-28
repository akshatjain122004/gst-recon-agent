"""Parse a purchase register (Tally export or the client's own Excel) with a confirmed
column mapping (see column_mapping.py).

Cleaning without guessing:
- Amounts typed as text ("1,18,000", "₹ 500", "(500)") go straight to Decimal. Blank tax
  cells are zero; a blank taxable value or total is an error.
- Dates are read in the sheet's confirmed order. A date that could be read both ways
  (03/04/25) is listed as `ambiguous_date` with both readings, so staff can check it.
- Credit notes: a negative row (client sheets) or a "Debit Note" voucher (Tally). Amounts
  are stored positive with document_type = credit_note.
- Blank rows inside the data and total / subtotal rows are reported as `non_invoice_row`
  with their row numbers. Flag, never drop. The last total row is checked against the sum
  of the invoice rows above it.
"""

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.core.money import ZERO
from app.db.enums import DocumentType
from app.importers.cells import cell_amount_lenient, cell_date_lenient, cell_text, is_blank
from app.importers.column_mapping import (
    ConfirmedMapping,
    ImportFileError,
    SheetRows,
    find_header_by_signature,
    read_workbook,
)
from app.importers.gstr2b_model import BadValue, ParseIssue, Severity
from app.importers.purchase_fields import (
    AMOUNT_FIELDS,
    BLANK_MEANS_ZERO,
    TOTAL_ROW_WORDS,
    VOUCHER_TYPES,
    BookField,
    norm_header,
)


class BookRow(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True)

    source_row: int  # 1-based Excel row
    supplier_gstin: str | None  # cleaned (spaces removed, upper case); not yet validated
    supplier_name: str | None
    invoice_number: str  # as typed, not trimmed
    invoice_date: date
    voucher_no: str | None
    voucher_type: str | None
    document_type: DocumentType
    taxable_value: Decimal
    igst: Decimal
    cgst: Decimal
    sgst: Decimal
    cess: Decimal
    total: Decimal


class BooksFile(BaseModel):
    sheet: str | None
    header_row: int | None
    rows: list[BookRow]
    issues: list[ParseIssue]
    rows_read: int  # non-blank rows below the header, invoices or not
    total_row_checked: bool

    def issues_with(self, code: str) -> list[ParseIssue]:
        return [i for i in self.issues if i.code == code]


def _issue(severity: Severity, code: str, row: int, field: str | None, message: str) -> ParseIssue:
    return ParseIssue(
        severity=severity,
        code=code,
        position=row,
        location=f"row {row}",
        field=field,
        message=message,
    )


class _Row:
    def __init__(self, values: tuple[Any, ...], columns: Mapping[BookField, int]) -> None:
        self.values = values
        self.columns = columns

    def raw(self, field: BookField) -> Any:
        col = self.columns.get(field)
        return self.values[col] if col is not None and col < len(self.values) else None

    def text(self, field: BookField) -> str | None:
        try:
            return cell_text(self.raw(field))
        except ValueError as e:
            raise BadValue(field.value, f"{field.value}: {e}") from e

    def amount(self, field: BookField) -> Decimal | None:
        try:
            return cell_amount_lenient(self.raw(field))
        except ValueError as e:
            raise BadValue(field.value, f"{field.value}: {e}") from e


def _is_total_row(values: tuple[Any, ...]) -> bool:
    for v in values:
        if isinstance(v, str):
            name = norm_header(v)
            if name in TOTAL_ROW_WORDS or name.startswith(TOTAL_ROW_WORDS):
                return True
    return False


def _parse_row(
    row: _Row, excel_row: int, order: str
) -> tuple[BookRow, dict[str, Decimal], list[ParseIssue]]:
    """The row, its signed amounts as typed (for the total check), and its warnings."""
    warnings: list[ParseIssue] = []
    if row.text(BookField.INVOICE_NUMBER) is None:
        raise BadValue(BookField.INVOICE_NUMBER.value, "invoice number is blank")
    # Kept exactly as typed (stray spaces included): the Phase 3 normaliser cleans it and
    # the raw value is stored alongside.
    raw_number = row.raw(BookField.INVOICE_NUMBER)
    number = raw_number if isinstance(raw_number, str) else row.text(BookField.INVOICE_NUMBER)
    gstin_text = row.text(BookField.SUPPLIER_GSTIN)
    gstin = "".join(gstin_text.split()).upper() if gstin_text else None

    try:
        when, other = cell_date_lenient(row.raw(BookField.INVOICE_DATE), order)
    except ValueError as e:
        raise BadValue(BookField.INVOICE_DATE.value, f"invoice_date: {e}") from e
    if other is not None:
        first, second = (when, other)
        warnings.append(
            _issue(
                "warning",
                "ambiguous_date",
                excel_row,
                BookField.INVOICE_DATE.value,
                f"{row.raw(BookField.INVOICE_DATE)!r} read as {first:%d %b %Y} "
                f"({order.upper()}, as confirmed); it could also be "
                f"{second:%d %b %Y}",
            )
        )

    signed: dict[str, Decimal] = {}
    for field in AMOUNT_FIELDS:
        value = row.amount(field)
        if value is None:
            if field not in BLANK_MEANS_ZERO:
                raise BadValue(field.value, f"{field.value} is blank")
            value = ZERO
        signed[field.value] = value
    signs = {v > 0 for v in signed.values() if v != 0}
    if len(signs) > 1:
        raise BadValue(None, "some amounts are negative and some positive")
    negative = signs == {False}

    voucher_type = row.text(BookField.VOUCHER_TYPE)
    doc_type = DocumentType.CREDIT_NOTE if negative else DocumentType.INVOICE
    if voucher_type is not None:
        by_type = VOUCHER_TYPES.get(norm_header(voucher_type))
        if by_type is None:
            raise BadValue(
                BookField.VOUCHER_TYPE.value,
                f"voucher type {voucher_type!r} is not a purchase or debit note",
            )
        if negative and by_type is DocumentType.INVOICE:
            raise BadValue(None, f"negative amounts on a {voucher_type!r} voucher")
        doc_type = by_type

    amounts = {k: abs(v) for k, v in signed.items()}
    book = BookRow(
        source_row=excel_row,
        supplier_gstin=gstin,
        supplier_name=row.text(BookField.SUPPLIER_NAME),
        invoice_number=number,
        invoice_date=when,
        voucher_no=row.text(BookField.VOUCHER_NO),
        voucher_type=voucher_type,
        document_type=doc_type,
        **amounts,
    )
    return book, signed, warnings


def _check_total_row(
    total_row: tuple[int, _Row] | None, sums: dict[str, Decimal], issues: list[ParseIssue]
) -> bool:
    if total_row is None:
        return False
    excel_row, row = total_row
    for field in AMOUNT_FIELDS:
        try:
            stated = row.amount(field)
        except BadValue:
            stated = None
        if stated is None:
            continue
        # Tally totals add every voucher as positive; client sheets subtract credit notes.
        if stated not in (sums[f"{field.value}:signed"], sums[f"{field.value}:abs"]):
            issues.append(
                _issue(
                    "warning",
                    "total_mismatch",
                    excel_row,
                    field.value,
                    f"total row says {stated} for {field.value}, rows add up to "
                    f"{sums[f'{field.value}:signed']}",
                )
            )
    return True


def parse_purchase_register(
    source: Path | bytes | Mapping[str, SheetRows], mapping: ConfirmedMapping
) -> BooksFile:
    """Parse with a confirmed mapping. Never raises on bad content: it reports issues."""
    try:
        sheets = source if isinstance(source, Mapping) else read_workbook(source)
        sheet, header_at = find_header_by_signature(sheets, mapping.signature)
    except ImportFileError as e:
        issue = ParseIssue(
            severity="error",
            code="unreadable_file",
            position=None,
            location="",
            field=None,
            message=str(e),
        )
        return BooksFile(
            sheet=None,
            header_row=None,
            rows=[],
            issues=[issue],
            rows_read=0,
            total_row_checked=False,
        )
    rows = sheets[sheet]
    by_name = {norm_header(v): col for col, v in enumerate(rows[header_at]) if not is_blank(v)}
    columns = {field: by_name[name] for field, name in mapping.columns.items()}

    data = list(enumerate(rows[header_at + 1 :], start=header_at + 2))
    while data and all(is_blank(v) for v in data[-1][1]):
        data.pop()  # trailing empty rows are just the end of the sheet

    out: list[BookRow] = []
    issues: list[ParseIssue] = []
    sums = {f"{f.value}:{kind}": ZERO for f in AMOUNT_FIELDS for kind in ("signed", "abs")}
    last_total: tuple[int, _Row] | None = None
    rows_read = 0
    for excel_row, values in data:
        if all(is_blank(v) for v in values):
            issues.append(_issue("warning", "non_invoice_row", excel_row, None, "blank row"))
            continue
        rows_read += 1
        row = _Row(values, columns)
        has_id = not is_blank(row.raw(BookField.INVOICE_NUMBER)) or not is_blank(
            row.raw(BookField.SUPPLIER_GSTIN)
        )
        if not has_id and _is_total_row(values):
            issues.append(_issue("warning", "non_invoice_row", excel_row, None, "total row"))
            last_total = (excel_row, row)
            continue
        if not has_id:
            has_amounts = any(not is_blank(row.raw(f)) for f in AMOUNT_FIELDS)
            issues.append(
                _issue(
                    "error" if has_amounts else "warning",
                    "non_invoice_row",
                    excel_row,
                    None,
                    "row has amounts but no invoice number or GSTIN"
                    if has_amounts
                    else "row has no invoice number, GSTIN or amounts",
                )
            )
            continue
        try:
            book, signed, warnings = _parse_row(row, excel_row, mapping.date_order)
        except BadValue as bad:
            issues.append(_issue("error", "invalid_value", excel_row, bad.field, bad.message))
            continue
        out.append(book)
        issues.extend(warnings)
        for key, value in signed.items():
            sums[f"{key}:signed"] += value
            sums[f"{key}:abs"] += abs(value)

    checked = _check_total_row(last_total, sums, issues)
    return BooksFile(
        sheet=sheet,
        header_row=header_at + 1,
        rows=out,
        issues=issues,
        rows_read=rows_read,
        total_row_checked=checked,
    )
