"""The 'true' invoices: what really happened, before any file or error is written."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Literal


class NumberStyle(StrEnum):
    SLASH_FY = "slash_fy"  # INV/25-26/0045
    PLAIN = "plain"  # 45
    DASH = "dash"  # GST-0045
    LONG_FY = "long_fy"  # 2025-26/45
    SERIES = "series"  # A45


class SupplierKind(StrEnum):
    REGULAR = "regular"
    RECURRING = "recurring"  # same amount every month, consecutive numbers (rent, AMC)
    RCM = "rcm"  # reverse charge (e.g. goods transport agency)
    OUT_OF_STATE_LOCAL_TAX = "out_of_state_local_tax"  # hotel elsewhere charging CGST+SGST


class ItcBlockReason(StrEnum):
    """Why 2B shows itcavl = N. Mapped to portal `rsn` codes in gstr2b_fields.py."""

    POS_SAME_AS_SUPPLIER = "pos_same_as_supplier"  # POS = supplier state != recipient state


@dataclass(frozen=True)
class Client:
    key: str
    name: str
    gstin: str
    books_style: Literal["tally", "client_sheet"]

    @property
    def state(self) -> str:
        return self.gstin[:2]


@dataclass(frozen=True)
class Supplier:
    key: str
    client_key: str
    name: str
    gstin: str
    kind: SupplierKind
    number_style: NumberStyle
    number_prefix: str  # e.g. "INV", "SI"; series letter for SERIES
    other_gstins: tuple[str, ...] = ()  # same PAN, other registrations (branches)
    recurring_taxable: Decimal | None = None
    recurring_rate: Decimal | None = None

    @property
    def state(self) -> str:
        return self.gstin[:2]


@dataclass(frozen=True)
class Item:
    rate: Decimal  # combined percent
    taxable: Decimal
    igst: Decimal
    cgst: Decimal
    sgst: Decimal
    cess: Decimal


@dataclass(frozen=True)
class Invoice:
    uid: str  # stable id of the real-world document, e.g. "C1-202509-0007"
    client_key: str
    supplier_key: str
    supplier_gstin: str
    supplier_name: str
    period: str  # YYYYMM of the invoice date
    seq: int  # supplier's running document number
    number: str  # as printed on the bill
    invoice_date: date
    doc_type: Literal["invoice", "credit_note"]
    items: tuple[Item, ...]
    total: Decimal  # rounded to the rupee, like a real bill
    place_of_supply: str
    reverse_charge: bool
    itc_available: bool = True
    itc_block_reason: ItcBlockReason | None = None

    @property
    def taxable_value(self) -> Decimal:
        return sum((i.taxable for i in self.items), Decimal("0.00"))

    @property
    def igst(self) -> Decimal:
        return sum((i.igst for i in self.items), Decimal("0.00"))

    @property
    def cgst(self) -> Decimal:
        return sum((i.cgst for i in self.items), Decimal("0.00"))

    @property
    def sgst(self) -> Decimal:
        return sum((i.sgst for i in self.items), Decimal("0.00"))

    @property
    def cess(self) -> Decimal:
        return sum((i.cess for i in self.items), Decimal("0.00"))

    @property
    def tax_total(self) -> Decimal:
        return self.igst + self.cgst + self.sgst + self.cess


@dataclass
class Truth:
    clients: list[Client] = field(default_factory=list)
    suppliers: list[Supplier] = field(default_factory=list)
    invoices: list[Invoice] = field(default_factory=list)
    periods: tuple[str, ...] = ()


@dataclass(frozen=True)
class Gstr2bRecord:
    """One document as it appears in a client's GSTR-2B for one return period."""

    row_id: str  # stable id used by the answer key
    uid: str  # the real-world document this row represents
    client_key: str
    return_period: str  # YYYYMM of the 2B this row is in
    supplier_gstin: str
    trade_name: str
    supplier_period: str  # YYYYMM the supplier reported it in (GSTR-1)
    supplier_filing_date: date
    number: str
    invoice_date: date
    doc_type: Literal["invoice", "credit_note"]
    items: tuple[Item, ...]
    total: Decimal
    place_of_supply: str
    reverse_charge: bool
    itc_available: bool
    itc_reason_code: str | None  # portal `rsn` code
    irn: str | None
    original_number: str | None = None  # set for amendments (b2ba)
    original_date: date | None = None

    @property
    def taxable_value(self) -> Decimal:
        return sum((i.taxable for i in self.items), Decimal("0.00"))

    @property
    def igst(self) -> Decimal:
        return sum((i.igst for i in self.items), Decimal("0.00"))

    @property
    def cgst(self) -> Decimal:
        return sum((i.cgst for i in self.items), Decimal("0.00"))

    @property
    def sgst(self) -> Decimal:
        return sum((i.sgst for i in self.items), Decimal("0.00"))

    @property
    def cess(self) -> Decimal:
        return sum((i.cess for i in self.items), Decimal("0.00"))

    @property
    def section(self) -> str:
        if self.doc_type == "credit_note":
            return "cdnr"
        return "b2ba" if self.original_number is not None else "b2b"


@dataclass(frozen=True)
class BookRecord:
    """One row of a client's purchase register (books) for one period."""

    row_id: str
    uid: str
    client_key: str
    period: str  # YYYYMM it was booked in
    voucher_no: int
    supplier_gstin: str
    supplier_name: str
    number: str
    invoice_date: date
    doc_type: Literal["invoice", "credit_note"]
    taxable_value: Decimal
    igst: Decimal
    cgst: Decimal
    sgst: Decimal
    cess: Decimal
    total: Decimal
