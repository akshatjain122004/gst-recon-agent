"""What the matching engine takes in and gives back. Plain frozen values, no DB access:
the caller (RQ job, evaluation harness) builds these from stored or parsed rows."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import IntEnum, StrEnum

from app.db.enums import DocumentType
from app.recon.defaults import AMOUNT_TOLERANCE, DATE_TOLERANCE_DAYS, MATCH_DATE_DAYS
from app.recon.normalise import InvoiceNumber
from app.recon.status import ItcEligibility, MatchMethod, MatchStatus, itc_eligibility


class Side(StrEnum):
    BOOKS = "books"
    GSTR2B = "gstr2b"


@dataclass(frozen=True, slots=True)
class ReconInvoice:
    """One document on one side, for one client. `order` is its position in its own
    file: with `period` it decides which copy is "first" (duplicates, tie-breaks)."""

    id: str
    side: Side
    period: str  # YYYYMM of the file it came from
    order: int
    supplier_gstin: str | None
    number: InvoiceNumber
    invoice_date: date
    document_type: DocumentType
    taxable_value: Decimal
    igst: Decimal
    cgst: Decimal
    sgst: Decimal
    cess: Decimal
    total: Decimal
    # 2B only
    itc_available: bool = True
    reverse_charge: bool = False
    itc_reason: str | None = None


@dataclass(frozen=True, slots=True)
class RowResult:
    """The engine's verdict on one row. `partner_id` is the row on the other side it was
    paired with (matched, or a mismatch / probable pair), else None."""

    id: str
    side: Side
    status: MatchStatus
    partner_id: str | None = None
    method: MatchMethod | None = None
    itc: ItcEligibility | None = None  # 2B rows only
    reason: str = ""
    partner_period: str | None = None  # the partner's period (differs when carried forward)


def itc_of(inv: ReconInvoice) -> ItcEligibility | None:
    if inv.side is not Side.GSTR2B:
        return None
    return itc_eligibility(inv.document_type, inv.itc_available, inv.reverse_charge)


@dataclass(frozen=True, slots=True)
class Tolerances:
    """Per-firm settings; defaults in app/recon/defaults.py (decision 0004)."""

    amount: Decimal = AMOUNT_TOLERANCE  # on taxable value and on each tax head
    date_days: int = DATE_TOLERANCE_DAYS  # candidate window (fuzzy, duplicates)
    match_date_days: int = MATCH_DATE_DAYS  # `matched` needs dates this close


class Rank(IntEnum):
    """Which candidate wins when two compete for a row: lower first. A sure match beats a
    flag, and a flag on a compatible number beats a guess on a conflicting one."""

    EXACT = 0
    CARRIED_FORWARD = 1  # same period first, then a later 2B
    TAX_HEAD = 2
    GSTIN = 4
    DATE = 5
    AMOUNT = 6
    PROBABLE = 7
    CROSS_PERIOD = 8  # a review pair across periods: only when nothing in-period fits


@dataclass(frozen=True, slots=True)
class Pair:
    """A candidate pairing found by a pass. Lower `rank` is better (a match before a
    mismatch); `distance` orders candidates of the same rank (closest first)."""

    book: ReconInvoice
    gstr2b: ReconInvoice
    status: MatchStatus
    method: MatchMethod
    rank: Rank
    distance: tuple[int, ...]
    reason: str = ""

    def sort_key(self) -> tuple:
        """Best first; ties broken by book then 2B (period, position, id), so runs are
        deterministic and the first of two duplicates wins."""
        b, g = self.book, self.gstr2b
        return (self.rank, self.distance, b.period, b.order, b.id, g.period, g.order, g.id)
