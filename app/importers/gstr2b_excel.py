"""Parse a GSTR-2B Excel file (as downloaded from the GST portal) into the same rows as the
JSON parser.

- The header row is found by its text, wherever it is, and columns are matched by header,
  so title rows, the group-header row and column order don't matter.
- The portal writes one row per rate line, repeating the document fields. Consecutive rows
  with the same document fields form one document; a rate that repeats starts a new one
  (GSTR-1 reports one line per rate per invoice, so a repeat is a second copy).
- Amount cells are read with `Decimal(str(value))`, never `Decimal(float)`.
- Flag, never drop: a document that can't be read becomes an `error` issue with its sheet
  and Excel row.

All sheet names, headers and labels come from gstr2b_fields.py.
"""

import io
import re
import zipfile
from collections.abc import Callable, Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.worksheet.worksheet import Worksheet

from app.core.gstin import STATE_CODES
from app.core.money import ZERO
from app.db.enums import DocumentType
from app.importers import gstr2b_fields as F
from app.importers.cells import (
    cell_date_day_first,
    cell_decimal,
    cell_money,
    cell_text,
    is_blank,
)
from app.importers.gstr2b_model import (
    FULL_RATE,
    BadValue,
    Gstr2bFile,
    Gstr2bItem,
    Gstr2bRow,
    ParseIssue,
    Section,
)

_ITEM_COLUMNS = (
    F.XLSX_COL_RATE,
    F.XLSX_COL_TAXABLE_VALUE,
    F.XLSX_COL_IGST,
    F.XLSX_COL_CGST,
    F.XLSX_COL_SGST,
    F.XLSX_COL_CESS,
)
_HEADER_SCAN_ROWS = 30
_HUNDRED = Decimal("100")


def _norm(text: Any) -> str:
    """Header text without case, spaces, symbols or the ₹ sign: 'Invoice Value(₹)' and
    'invoice value' compare equal."""
    return re.sub(r"[^a-z0-9%]", "", str(text).lower()) if text is not None else ""


class _Layout:
    def __init__(
        self,
        section: Section,
        sheet: str,
        columns: tuple[tuple[str, str], ...],
        number: str,
        when: str,
        value: str,
        required: tuple[str, ...],
    ) -> None:
        self.section = section
        self.sheet = sheet
        self.headers = tuple(h for h, _ in columns)
        self.number, self.when, self.value = number, when, value
        self.required = required


_COMMON_REQUIRED = (
    F.XLSX_COL_SUPPLIER_GSTIN,
    F.XLSX_COL_REVERSE_CHARGE,
    F.XLSX_COL_ITC_AVAILABLE,
    *_ITEM_COLUMNS,
)
_INVOICE_KEYS = (F.XLSX_COL_INVOICE_NUMBER, F.XLSX_COL_INVOICE_DATE, F.XLSX_COL_INVOICE_VALUE)
_NOTE_KEYS = (F.XLSX_COL_NOTE_NUMBER, F.XLSX_COL_NOTE_DATE, F.XLSX_COL_NOTE_VALUE)

_LAYOUTS = (
    _Layout(
        F.SECTION_B2B,
        F.XLSX_SHEET_B2B,
        F.XLSX_B2B_COLUMNS,
        *_INVOICE_KEYS,
        required=(*_COMMON_REQUIRED, *_INVOICE_KEYS),
    ),
    _Layout(
        F.SECTION_B2BA,
        F.XLSX_SHEET_B2BA,
        F.XLSX_B2BA_EXTRA_COLUMNS + F.XLSX_B2B_COLUMNS,
        *_INVOICE_KEYS,
        required=(
            *_COMMON_REQUIRED,
            *_INVOICE_KEYS,
            F.XLSX_COL_ORIGINAL_NUMBER,
            F.XLSX_COL_ORIGINAL_DATE,
        ),
    ),
    _Layout(
        F.SECTION_CDNR,
        F.XLSX_SHEET_CDNR,
        F.XLSX_CDNR_COLUMNS,
        *_NOTE_KEYS,
        required=(*_COMMON_REQUIRED, *_NOTE_KEYS, F.XLSX_COL_NOTE_TYPE),
    ),
)

_STATE_BY_NAME = {_norm(name): code for code, name in STATE_CODES.items()}
_REASON_BY_TEXT = {_norm(r["portal"]): code for code, r in F.ITC_REASONS.items()}
_NOTE_TYPES = {
    _norm(F.XLSX_NOTE_TYPE_LABELS[F.NOTE_TYPE_CREDIT]): DocumentType.CREDIT_NOTE,
    _norm(F.XLSX_NOTE_TYPE_LABELS[F.NOTE_TYPE_DEBIT]): DocumentType.DEBIT_NOTE,
    _norm(F.NOTE_TYPE_CREDIT): DocumentType.CREDIT_NOTE,
    _norm(F.NOTE_TYPE_DEBIT): DocumentType.DEBIT_NOTE,
}
_YES = {_norm(F.XLSX_YES), _norm(F.YES)}
_NO = {_norm(F.XLSX_NO), _norm(F.NO)}


# ---- one row of cells -------------------------------------------------------------------


class _Cells:
    """The cells of one Excel row, looked up by header. Readers raise BadValue(header)."""

    def __init__(self, values: tuple[Any, ...], columns: dict[str, int]) -> None:
        self.values = values
        self.columns = columns

    def raw(self, header: str) -> Any:
        col = self.columns.get(header)
        return self.values[col] if col is not None and col < len(self.values) else None

    def _read(self, header: str, reader: Callable[[Any], Any]) -> Any:
        try:
            return reader(self.raw(header))
        except ValueError as e:
            raise BadValue(header, f"{header}: {e}") from e

    def text(self, header: str) -> str:
        value = self._read(header, cell_text)
        if value is None:
            raise BadValue(header, f"{header} is blank")
        return value

    def raw_text(self, header: str) -> str:
        """Like text, but a text cell is kept exactly as typed (document numbers)."""
        value = self.text(header)
        raw = self.raw(header)
        return raw if isinstance(raw, str) else value

    def opt_text(self, header: str) -> str | None:
        return self._read(header, cell_text)

    def money(self, header: str) -> Decimal:
        return self._read(header, cell_money)

    def number(self, header: str) -> Decimal:
        return self._read(header, cell_decimal)

    def day(self, header: str) -> date:
        return self._read(header, cell_date_day_first)

    def opt_day(self, header: str) -> date | None:
        return None if is_blank(self.raw(header)) else self.day(header)

    def yes_no(self, header: str) -> bool | None:
        """True / False, or None when the cell says something else."""
        value = _norm(self.opt_text(header))
        return True if value in _YES else False if value in _NO else None


def _period(cells: _Cells, header: str) -> str | None:
    raw = cells.raw(header)
    if is_blank(raw):
        return None
    text = str(int(raw)).zfill(6) if isinstance(raw, int | float) else cells.text(header)
    m = re.fullmatch(r"(0[1-9]|1[0-2])(\d{4})", text)
    if not m:
        raise BadValue(header, f"{header} must be MMYYYY, got {raw!r}")
    return f"{m[2]}{m[1]}"


def _place_of_supply(cells: _Cells) -> str | None:
    header = F.XLSX_COL_PLACE_OF_SUPPLY
    text = cells.opt_text(header)
    if text is None:
        return None
    m = re.match(r"(\d{2})\b", text)  # "27" or "27-Maharashtra"
    code = m[1] if m else _STATE_BY_NAME.get(_norm(text))
    if code not in STATE_CODES:
        raise BadValue(header, f"{header}: unknown state {text!r}")
    return code


def _diff_percent(cells: _Cells) -> Decimal:
    if is_blank(cells.raw(F.XLSX_COL_DIFF_PERCENT)):
        return FULL_RATE
    return cells.number(F.XLSX_COL_DIFF_PERCENT) / _HUNDRED


def _item(cells: _Cells) -> Gstr2bItem:
    return Gstr2bItem(
        rate=cells.number(F.XLSX_COL_RATE),
        taxable_value=cells.money(F.XLSX_COL_TAXABLE_VALUE),
        igst=cells.money(F.XLSX_COL_IGST),
        cgst=cells.money(F.XLSX_COL_CGST),
        sgst=cells.money(F.XLSX_COL_SGST),
        cess=cells.money(F.XLSX_COL_CESS),
    )


def _document(
    layout: _Layout, position: int, first_row: int, lines: list[_Cells], warn: list[tuple[str, str]]
) -> Gstr2bRow:
    head = lines[0]
    if layout.section == F.SECTION_CDNR:
        note_type = _NOTE_TYPES.get(_norm(head.opt_text(F.XLSX_COL_NOTE_TYPE)))
        if note_type is None:
            raise BadValue(
                F.XLSX_COL_NOTE_TYPE,
                f"{F.XLSX_COL_NOTE_TYPE}: expected Credit Note "
                f"or Debit Note, got {head.raw(F.XLSX_COL_NOTE_TYPE)!r}",
            )
        doc_type = note_type
    else:
        doc_type = DocumentType.INVOICE
    reverse_charge = head.yes_no(F.XLSX_COL_REVERSE_CHARGE)
    if reverse_charge is None:
        raise BadValue(
            F.XLSX_COL_REVERSE_CHARGE,
            f"{F.XLSX_COL_REVERSE_CHARGE}: expected "
            f"Yes or No, got {head.raw(F.XLSX_COL_REVERSE_CHARGE)!r}",
        )
    itc = head.yes_no(F.XLSX_COL_ITC_AVAILABLE)
    if itc is None:
        warn.append(
            (
                F.XLSX_COL_ITC_AVAILABLE,
                f"unknown {F.XLSX_COL_ITC_AVAILABLE} "
                f"{head.raw(F.XLSX_COL_ITC_AVAILABLE)!r}; treated as ITC not available",
            )
        )
    reason = head.opt_text(F.XLSX_COL_ITC_REASON)
    items = tuple(_item(line) for line in lines)
    is_amendment = layout.section == F.SECTION_B2BA
    return Gstr2bRow(
        position=position,
        sheet=layout.sheet,
        source_row=first_row,
        section=layout.section,
        document_type=doc_type,
        supplier_gstin=head.text(F.XLSX_COL_SUPPLIER_GSTIN).upper(),
        trade_name=head.opt_text(F.XLSX_COL_TRADE_NAME),
        supplier_period=_period(head, F.XLSX_COL_SUPPLIER_PERIOD),
        supplier_filing_date=head.opt_day(F.XLSX_COL_SUPPLIER_FILING_DATE),
        invoice_number=head.raw_text(layout.number),
        invoice_date=head.day(layout.when),
        invoice_value=head.money(layout.value),
        place_of_supply=_place_of_supply(head),
        reverse_charge=reverse_charge,
        itc_available=itc is True,
        itc_reason=_REASON_BY_TEXT.get(_norm(reason), reason) if reason else None,
        diff_percent=_diff_percent(head),
        source_type=head.opt_text(F.XLSX_COL_SOURCE),
        irn=head.opt_text(F.XLSX_COL_IRN),
        original_invoice_number=head.raw_text(F.XLSX_COL_ORIGINAL_NUMBER) if is_amendment else None,
        original_invoice_date=head.day(F.XLSX_COL_ORIGINAL_DATE) if is_amendment else None,
        items=items,
        taxable_value=sum((i.taxable_value for i in items), ZERO),
        igst=sum((i.igst for i in items), ZERO),
        cgst=sum((i.cgst for i in items), ZERO),
        sgst=sum((i.sgst for i in items), ZERO),
        cess=sum((i.cess for i in items), ZERO),
    )


# ---- one sheet --------------------------------------------------------------------------


def _find_header(rows: list[tuple[Any, ...]]) -> int | None:
    """0-based index of the column-header row: the first one naming the supplier GSTIN."""
    marker = _norm(F.XLSX_COL_SUPPLIER_GSTIN)
    for i, row in enumerate(rows[:_HEADER_SCAN_ROWS]):
        if any(_norm(v) == marker for v in row):
            return i
    return None


def _groups(
    rows: list[tuple[Any, ...]], start: int, columns: dict[str, int]
) -> Iterator[tuple[int, list[_Cells]]]:
    """(first Excel row, lines) for each document, in sheet order."""
    item_cols = {columns[h] for h in _ITEM_COLUMNS if h in columns}
    rate_col = columns.get(F.XLSX_COL_RATE)
    doc_cols = sorted(set(columns.values()) - item_cols)
    current: list[_Cells] = []
    first_row = 0
    key: tuple[Any, ...] | None = None
    rates: set[str] = set()
    for offset, values in enumerate(rows[start:]):
        excel_row = start + offset + 1
        if all(is_blank(v) for v in values):
            if current:
                yield first_row, current
            current, key, rates = [], None, set()
            continue
        this_key = tuple(values[c] if c < len(values) else None for c in doc_cols)
        rate = str(values[rate_col]) if rate_col is not None and rate_col < len(values) else ""
        if current and (this_key != key or rate in rates):
            yield first_row, current
            current, rates = [], set()
        if not current:
            first_row, key = excel_row, this_key
        current.append(_Cells(values, columns))
        rates.add(rate)
    if current:
        yield first_row, current


def _parse_sheet(
    ws: Worksheet,
    layout: _Layout,
    position: int,
    rows_out: list[Gstr2bRow],
    issues: list[ParseIssue],
) -> int:
    """Append the sheet's documents; returns the last position used."""
    rows = [tuple(r) for r in ws.iter_rows(values_only=True)]
    header_at = _find_header(rows)
    if header_at is None:
        issues.append(
            _file_error(
                f"sheet {layout.sheet}: no header row with {F.XLSX_COL_SUPPLIER_GSTIN!r}",
                None,
                layout.sheet,
            )
        )
        return position
    wanted = {_norm(h): h for h in layout.headers}
    columns: dict[str, int] = {}
    for col, value in enumerate(rows[header_at]):
        header = wanted.get(_norm(value))
        if header is not None and header not in columns:
            columns[header] = col
    missing = [h for h in layout.required if h not in columns]
    for header in missing:
        issues.append(
            _file_error(f"sheet {layout.sheet}: column {header!r} not found", header, layout.sheet)
        )
    if missing:
        return position

    for first_row, lines in _groups(rows, header_at + 1, columns):
        position += 1
        where = f"{layout.sheet} row {first_row}"
        warnings: list[tuple[str, str]] = []
        try:
            rows_out.append(_document(layout, position, first_row, lines, warnings))
        except BadValue as bad:
            issues.append(
                ParseIssue(
                    severity="error",
                    position=position,
                    location=where,
                    field=bad.field,
                    message=bad.message,
                )
            )
        for field, message in warnings:
            issues.append(
                ParseIssue(
                    severity="warning",
                    position=position,
                    location=where,
                    field=field,
                    message=message,
                )
            )
    return position


# ---- workbook ---------------------------------------------------------------------------


def _file_error(message: str, field: str | None = None, location: str = "") -> ParseIssue:
    return ParseIssue(
        severity="error", position=None, location=location, field=field, message=message
    )


def _readme_value(ws: Worksheet, label: str) -> Any:
    target = _norm(label)
    for row in ws.iter_rows(max_row=_HEADER_SCAN_ROWS, values_only=True):
        for i, value in enumerate(row[:-1]):
            if _norm(value) == target:
                return row[i + 1]
    return None


def _header(wb: openpyxl.Workbook, issues: list[ParseIssue]) -> tuple[str | None, str | None]:
    if F.XLSX_SHEET_README not in wb.sheetnames:
        issues.append(
            _file_error(
                f"no {F.XLSX_SHEET_README!r} sheet: recipient GSTIN and tax period unknown",
                None,
                F.XLSX_SHEET_README,
            )
        )
        return None, None
    ws = wb[F.XLSX_SHEET_README]
    gstin = cell_text(_readme_value(ws, F.XLSX_README_GSTIN))
    cells = _Cells((_readme_value(ws, F.XLSX_README_PERIOD),), {F.XLSX_README_PERIOD: 0})
    period = None
    try:
        period = _period(cells, F.XLSX_README_PERIOD)
    except BadValue as bad:
        issues.append(_file_error(bad.message, bad.field, F.XLSX_SHEET_README))
    for label, value in ((F.XLSX_README_GSTIN, gstin), (F.XLSX_README_PERIOD, period)):
        if value is None:
            issues.append(
                _file_error(f"{F.XLSX_SHEET_README}: {label} not found", label, F.XLSX_SHEET_README)
            )
    return (gstin.upper() if gstin else None), period


def _unreadable(message: str) -> Gstr2bFile:
    return Gstr2bFile(
        recipient_gstin=None,
        return_period=None,
        rows=[],
        issues=[_file_error(message)],
        documents_read=0,
        summary_checked=False,
    )


def parse_gstr2b_xlsx(source: Path | bytes) -> Gstr2bFile:
    """Parse a 2B Excel file (path or bytes). Never raises on bad content."""
    try:
        stream = io.BytesIO(source) if isinstance(source, bytes) else source
        wb = openpyxl.load_workbook(stream, read_only=True, data_only=True)
    except (zipfile.BadZipFile, OSError, KeyError, ValueError) as e:
        return _unreadable(f"not a readable Excel file: {e}")
    try:
        present = [layout for layout in _LAYOUTS if layout.sheet in wb.sheetnames]
        if not present:
            names = ", ".join(layout.sheet for layout in _LAYOUTS)
            return _unreadable(f"not a GSTR-2B workbook: none of the sheets {names}")
        issues: list[ParseIssue] = []
        gstin, period = _header(wb, issues)
        rows: list[Gstr2bRow] = []
        position = 0
        for layout in present:
            position = _parse_sheet(wb[layout.sheet], layout, position, rows, issues)
    finally:
        wb.close()
    return Gstr2bFile(
        recipient_gstin=gstin,
        return_period=period,
        rows=rows,
        issues=issues,
        documents_read=position,
        summary_checked=False,
    )
