"""The rows a GSTR-2B file turns into, whichever format it came in (JSON or Excel)."""

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.db.enums import DocumentType

Section = Literal["b2b", "b2ba", "cdnr"]
Severity = Literal["error", "warning"]
FULL_RATE = Decimal("1")  # diff_percent when the full tax rate applies


class Gstr2bItem(BaseModel):
    """One rate line of a document."""

    model_config = ConfigDict(frozen=True, strict=True)

    rate: Decimal
    taxable_value: Decimal
    igst: Decimal
    cgst: Decimal
    sgst: Decimal
    cess: Decimal


class Gstr2bRow(BaseModel):
    """One document from the 2B.

    `position` is its 1-based index in file order across all sections. Excel files also
    record the sheet and the first Excel row of the document (`sheet`, `source_row`).
    """

    model_config = ConfigDict(frozen=True, strict=True)

    position: int
    sheet: str | None = None
    source_row: int | None = None
    section: Section
    document_type: DocumentType
    supplier_gstin: str
    trade_name: str | None
    supplier_period: str | None  # YYYYMM
    supplier_filing_date: date | None
    invoice_number: str
    invoice_date: date
    invoice_value: Decimal
    place_of_supply: str | None  # 2-digit state code
    reverse_charge: bool
    itc_available: bool
    itc_reason: str | None  # portal `rsn` code when known, else the text as given
    diff_percent: Decimal  # 1 = full rate (the default), 0.65 = 65% of the rate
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
    # What kind of problem, for filtering the report: invalid_value, non_invoice_row,
    # ambiguous_date, total_mismatch, unreadable_file, ... (2.4 adds the validation codes).
    code: str = "invalid_value"
    position: int | None  # row / document number; None for file-level issues
    location: str  # JSON path ("b2b[0].inv[3]") or Excel cell area ("B2B row 12")
    field: str | None
    message: str  # English
    message_hi: str | None = None  # Hindi, where the module provides one


class Gstr2bFile(BaseModel):
    recipient_gstin: str | None
    return_period: str | None  # YYYYMM
    rows: list[Gstr2bRow]
    issues: list[ParseIssue]
    documents_read: int  # documents found in the file, readable or not
    summary_checked: bool


class BadValue(ValueError):
    """A value that can't be read. Parsers turn it into a ParseIssue."""

    def __init__(self, field: str | None, message: str) -> None:
        super().__init__(message)
        self.field = field
        self.message = message
