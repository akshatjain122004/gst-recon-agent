"""Parse a GSTR-2B JSON file (as downloaded from the GST portal) into one row per document.

- Amounts are loaded with `parse_float=Decimal`; a value that isn't a JSON number is flagged.
- Items are summed into invoice-level totals; the items are kept too.
- Sections: b2b (invoices), b2ba (amendments) and cdnr (credit / debit notes). Amounts are
  stored positive; `itc_sign` is -1 for credit notes so ITC totals subtract them.
- Flag, never drop: a document that can't be read becomes an `error` issue with its
  position and JSON path. Rows that load are checked against the file's own per-supplier
  summary (`cpsumm`) when the file has one.

All field names come from gstr2b_fields.py.
"""

import json
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from app.core.money import ZERO, round_money
from app.db.enums import DocumentType
from app.importers import gstr2b_fields as F

Section = Literal["b2b", "b2ba", "cdnr"]
Severity = Literal["error", "warning"]

# (section, key of the document list inside each supplier block, invoice-number key)
_SECTIONS: tuple[tuple[Section, str, str], ...] = (
    (F.SECTION_B2B, F.INVOICES, F.INVOICE_NUMBER),
    (F.SECTION_B2BA, F.INVOICES, F.INVOICE_NUMBER),
    (F.SECTION_CDNR, F.NOTES, F.NOTE_NUMBER),
)
_AMOUNT_KEYS = (F.TAXABLE_VALUE, F.IGST, F.CGST, F.SGST, F.CESS)
_DMY = re.compile(r"(\d{2})-(\d{2})-(\d{4})")
_MMYYYY = re.compile(r"(0[1-9]|1[0-2])(\d{4})")
_POS = re.compile(r"\d{2}")


class Gstr2bItem(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True)

    rate: Decimal
    taxable_value: Decimal
    igst: Decimal
    cgst: Decimal
    sgst: Decimal
    cess: Decimal


class Gstr2bRow(BaseModel):
    """One document from the 2B. `position` is its 1-based index in file order."""

    model_config = ConfigDict(frozen=True, strict=True)

    position: int
    section: Section
    document_type: DocumentType
    supplier_gstin: str
    trade_name: str | None
    supplier_period: str | None  # YYYYMM
    supplier_filing_date: date | None
    invoice_number: str
    invoice_date: date
    invoice_value: Decimal
    place_of_supply: str | None
    reverse_charge: bool
    itc_available: bool
    itc_reason: str | None
    diff_percent: Decimal | None
    source_type: str | None
    irn: str | None
    original_invoice_number: str | None = None  # b2ba
    original_invoice_date: date | None = None  # b2ba
    items: tuple[Gstr2bItem, ...]
    taxable_value: Decimal
    igst: Decimal
    cgst: Decimal
    sgst: Decimal
    cess: Decimal

    @property
    def rates(self) -> tuple[Decimal, ...]:
        return tuple(i.rate for i in self.items)

    @property
    def itc_sign(self) -> int:
        return -1 if self.document_type is DocumentType.CREDIT_NOTE else 1


class ParseIssue(BaseModel):
    model_config = ConfigDict(frozen=True)

    severity: Severity
    position: int | None  # None for file-level issues
    location: str  # JSON path, e.g. "b2b[0].inv[3]"
    field: str | None
    message: str


class Gstr2bFile(BaseModel):
    recipient_gstin: str | None
    return_period: str | None  # YYYYMM
    rows: list[Gstr2bRow]
    issues: list[ParseIssue]
    documents_read: int  # documents found in the file, readable or not
    summary_checked: bool


class _Bad(ValueError):
    def __init__(self, field: str | None, message: str) -> None:
        super().__init__(message)
        self.field = field
        self.message = message


# ---- value readers: each raises _Bad(field, message) ------------------------------------


def _get(obj: dict[str, Any], key: str) -> Any:
    if key not in obj or obj[key] is None:
        raise _Bad(key, f"missing {key}")
    return obj[key]


def _text(obj: dict[str, Any], key: str) -> str:
    value = _get(obj, key)
    if not isinstance(value, str) or not value.strip():
        raise _Bad(key, f"{key} must be non-empty text, got {value!r}")
    return value.strip()


def _opt_text(obj: dict[str, Any], key: str) -> str | None:
    return None if obj.get(key) in (None, "") else _text(obj, key)


def _amount(obj: dict[str, Any], key: str, required: bool = True) -> Decimal:
    if not required and obj.get(key) is None:
        return ZERO
    value = _get(obj, key)
    # bool is an int subclass; a float can only appear if someone bypassed parse_float.
    if isinstance(value, bool) or not isinstance(value, int | Decimal):
        raise _Bad(key, f"{key} must be a number, got {value!r}")
    amount = Decimal(value)
    if not amount.is_finite():
        raise _Bad(key, f"{key} is not a finite number")
    return amount


def _money(obj: dict[str, Any], key: str, required: bool = True) -> Decimal:
    amount = _amount(obj, key, required)
    if amount != round_money(amount):
        raise _Bad(key, f"{key} has fractions of a paisa: {amount}")
    return round_money(amount)


def _dmy(obj: dict[str, Any], key: str) -> date:
    raw = _text(obj, key)
    m = _DMY.fullmatch(raw)
    if not m:
        raise _Bad(key, f"{key} must be DD-MM-YYYY, got {raw!r}")
    try:
        return date(int(m[3]), int(m[2]), int(m[1]))
    except ValueError as e:
        raise _Bad(key, f"{key} is not a real date: {raw!r}") from e


def _opt_dmy(obj: dict[str, Any], key: str) -> date | None:
    return None if obj.get(key) in (None, "") else _dmy(obj, key)


def _period(obj: dict[str, Any], key: str) -> str:
    raw = _text(obj, key)
    m = _MMYYYY.fullmatch(raw)
    if not m:
        raise _Bad(key, f"{key} must be MMYYYY, got {raw!r}")
    return f"{m[2]}{m[1]}"


def _opt_period(obj: dict[str, Any], key: str) -> str | None:
    return None if obj.get(key) in (None, "") else _period(obj, key)


def _yes_no(obj: dict[str, Any], key: str) -> bool:
    value = _text(obj, key)
    if value not in (F.YES, F.NO):
        raise _Bad(key, f"{key} must be {F.YES} or {F.NO}, got {value!r}")
    return value == F.YES


# ---- documents --------------------------------------------------------------------------


def _items(doc: dict[str, Any]) -> tuple[Gstr2bItem, ...]:
    raw = doc.get(F.ITEMS)
    if not isinstance(raw, list) or not raw:
        raise _Bad(F.ITEMS, "document has no items")
    items = []
    for item in raw:
        if not isinstance(item, dict):
            raise _Bad(F.ITEMS, f"item is not an object: {item!r}")
        items.append(
            Gstr2bItem(
                rate=_amount(item, F.RATE),
                taxable_value=_money(item, F.TAXABLE_VALUE),
                igst=_money(item, F.IGST, required=False),
                cgst=_money(item, F.CGST, required=False),
                sgst=_money(item, F.SGST, required=False),
                cess=_money(item, F.CESS, required=False),
            )
        )
    return tuple(items)


def _document_type(section: Section, doc: dict[str, Any]) -> DocumentType:
    if section != F.SECTION_CDNR:
        return DocumentType.INVOICE
    typ = _text(doc, F.DOC_TYPE)
    if typ == F.NOTE_TYPE_CREDIT:
        return DocumentType.CREDIT_NOTE
    if typ == F.NOTE_TYPE_DEBIT:
        return DocumentType.DEBIT_NOTE
    raise _Bad(F.DOC_TYPE, f"note type must be C or D, got {typ!r}")


def _row(
    position: int,
    section: Section,
    number_key: str,
    block: dict[str, Any],
    doc: dict[str, Any],
    warn: list[tuple[str, str]],
) -> Gstr2bRow:
    itc_flag = _text(doc, F.ITC_AVAILABLE)
    if itc_flag not in F.ITC_FLAG_VALUES:
        warn.append((F.ITC_AVAILABLE, f"unknown {F.ITC_AVAILABLE} {itc_flag!r}; "
                     "treated as ITC not available"))  # fmt: skip
    pos = _opt_text(doc, F.PLACE_OF_SUPPLY)
    if pos is not None and not _POS.fullmatch(pos):
        raise _Bad(F.PLACE_OF_SUPPLY, f"place of supply must be a 2-digit state code: {pos!r}")
    items = _items(doc)
    is_amendment = section == F.SECTION_B2BA
    return Gstr2bRow(
        position=position,
        section=section,
        document_type=_document_type(section, doc),
        supplier_gstin=_text(block, F.SUPPLIER_GSTIN).upper(),
        trade_name=_opt_text(block, F.TRADE_NAME),
        supplier_period=_opt_period(block, F.SUPPLIER_PERIOD),
        supplier_filing_date=_opt_dmy(block, F.SUPPLIER_FILING_DATE),
        invoice_number=_text(doc, number_key),
        invoice_date=_dmy(doc, F.DATE),
        invoice_value=_money(doc, F.VALUE),
        place_of_supply=pos,
        reverse_charge=_yes_no(doc, F.REVERSE_CHARGE),
        itc_available=itc_flag == F.YES,
        itc_reason=_opt_text(doc, F.ITC_REASON),
        diff_percent=_amount(doc, F.DIFF_PERCENT) if doc.get(F.DIFF_PERCENT) is not None else None,
        source_type=_opt_text(doc, F.SOURCE_TYPE),
        irn=_opt_text(doc, F.IRN),
        original_invoice_number=(_text(doc, F.ORIGINAL_INVOICE_NUMBER) if is_amendment else None),
        original_invoice_date=_dmy(doc, F.ORIGINAL_INVOICE_DATE) if is_amendment else None,
        items=items,
        taxable_value=sum((i.taxable_value for i in items), ZERO),
        igst=sum((i.igst for i in items), ZERO),
        cgst=sum((i.cgst for i in items), ZERO),
        sgst=sum((i.sgst for i in items), ZERO),
        cess=sum((i.cess for i in items), ZERO),
    )


# ---- file -------------------------------------------------------------------------------


def _file_error(message: str, field: str | None = None, location: str = "") -> ParseIssue:
    return ParseIssue(
        severity="error", position=None, location=location, field=field, message=message
    )


def _check_summary(data: dict[str, Any], rows: list[Gstr2bRow], issues: list[ParseIssue]) -> bool:
    """Compare loaded rows with the file's per-supplier totals. False if there are none."""
    summary = data.get(F.SUMMARY)
    if not isinstance(summary, dict):
        return False
    actual: dict[tuple[str, str], dict[str, Decimal]] = defaultdict(
        lambda: dict.fromkeys((F.SUMMARY_TOTAL_DOCS, *_AMOUNT_KEYS), ZERO)
    )
    for r in rows:
        totals = actual[(r.section, r.supplier_gstin)]
        totals[F.SUMMARY_TOTAL_DOCS] += 1
        for key, value in zip(_AMOUNT_KEYS, (r.taxable_value, r.igst, r.cgst, r.sgst, r.cess),
                              strict=True):  # fmt: skip
            totals[key] += value

    expected: dict[tuple[str, str], dict[str, Decimal]] = {}
    for section, _, _ in _SECTIONS:
        for i, entry in enumerate(summary.get(section) or []):
            where = f"{F.SUMMARY}.{section}[{i}]"
            try:
                ctin = _text(entry, F.SUPPLIER_GSTIN).upper()
                expected[(section, ctin)] = {
                    F.SUMMARY_TOTAL_DOCS: _amount(entry, F.SUMMARY_TOTAL_DOCS),
                    **{k: _money(entry, k, required=False) for k in _AMOUNT_KEYS},
                }
            except _Bad as bad:
                issues.append(_file_error(f"summary: {bad.message}", bad.field, where))

    for section, ctin in sorted(set(expected) | set(actual)):
        want = expected.get((section, ctin))
        got = actual.get((section, ctin))
        where = f"{F.SUMMARY}.{section}[{ctin}]"
        if want is None:
            issues.append(_file_error(f"supplier {ctin} has documents in {section} but no "
                                      "summary entry", F.SUPPLIER_GSTIN, where))  # fmt: skip
            continue
        got = got or dict.fromkeys(want, ZERO)
        for key in want:
            if want[key] != got[key]:
                issues.append(_file_error(
                    f"{section} total {key} for {ctin}: rows add up to {got[key]}, "
                    f"file summary says {want[key]}", key, where,
                ))  # fmt: skip
    return True


def _unreadable(message: str) -> Gstr2bFile:
    return Gstr2bFile(recipient_gstin=None, return_period=None, rows=[],
                      issues=[_file_error(message)], documents_read=0,
                      summary_checked=False)  # fmt: skip


def parse_gstr2b_json(text: str) -> Gstr2bFile:
    """Parse the text of a 2B JSON file. Never raises on bad content: it reports issues."""
    issues: list[ParseIssue] = []
    try:
        root = json.loads(text, parse_float=Decimal)
    except json.JSONDecodeError as e:
        return _unreadable(f"not valid JSON: {e}")
    data = root.get(F.ROOT_DATA) if isinstance(root, dict) else None
    if not isinstance(data, dict) or not isinstance(data.get(F.DOCDATA), dict):
        return _unreadable(f"not a GSTR-2B file: no {F.ROOT_DATA}.{F.DOCDATA}")

    header: dict[str, str | None] = {}
    for key, reader in ((F.GSTIN, _text), (F.RETURN_PERIOD, _period)):
        try:
            header[key] = reader(data, key)
        except _Bad as bad:
            header[key] = None
            issues.append(_file_error(bad.message, bad.field, key))

    rows: list[Gstr2bRow] = []
    position = 0
    docdata = data[F.DOCDATA]
    for section, list_key, number_key in _SECTIONS:
        blocks = docdata.get(section) or []
        for b, block in enumerate(blocks):
            docs = block.get(list_key) if isinstance(block, dict) else None
            if not isinstance(docs, list):
                issues.append(_file_error(f"supplier block has no {list_key} list", list_key,
                                          f"{section}[{b}]"))  # fmt: skip
                continue
            for d, doc in enumerate(docs):
                position += 1
                where = f"{section}[{b}].{list_key}[{d}]"
                warnings: list[tuple[str, str]] = []
                try:
                    if not isinstance(doc, dict):
                        raise _Bad(None, "document is not an object")
                    rows.append(_row(position, section, number_key, block, doc, warnings))
                except _Bad as bad:
                    issues.append(ParseIssue(severity="error", position=position,
                                             location=where, field=bad.field,
                                             message=bad.message))  # fmt: skip
                for field, message in warnings:
                    issues.append(ParseIssue(severity="warning", position=position,
                                             location=where, field=field,
                                             message=message))  # fmt: skip

    summary_checked = _check_summary(data, rows, issues)
    return Gstr2bFile(
        recipient_gstin=header[F.GSTIN],
        return_period=header[F.RETURN_PERIOD],
        rows=rows,
        issues=issues,
        documents_read=position,
        summary_checked=summary_checked,
    )
