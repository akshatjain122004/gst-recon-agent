"""Leftovers: what the matching passes couldn't match gets exactly one status.

1. Mismatch pairs (same supplier GSTIN, document type and period, compatible number):
   - amounts within tolerance, dates further apart -> `date_mismatch`
   - taxable value or a tax head outside tolerance -> `amount_mismatch`
   These compete with the other passes' candidates in one-to-one assignment, ranked
   below every match and the GSTIN check.
2. Duplicates, found BEFORE pairing so a repeat can't take the original's partner:
   the same document as an EARLIER row on the same side (same GSTIN, document type,
   compatible number, every amount and the date within tolerance; any period) ->
   `duplicate_in_books` / `duplicate_in_2b`, no partner. The first copy is matched as
   usual. (Booked in Sep, booked again in Oct, filed late in Oct: Sep is carried
   forward and Oct is the duplicate, so a double ITC claim can't hide.)
3. Everything else: `missing_in_2b` (books) / `missing_in_books` (2B).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence

from app.recon.exact import compatible_pairs, head_gaps, paise
from app.recon.model import Pair, Rank, ReconInvoice, Side, Tolerances
from app.recon.normalise import Compatibility, compare
from app.recon.status import MatchMethod, MatchStatus


def candidates(
    books: Sequence[ReconInvoice], gstr2b: Sequence[ReconInvoice], tol: Tolerances
) -> Iterable[Pair]:
    limit = paise(tol.amount)
    for b, g, heads, days in compatible_pairs(books, gstr2b):
        if b.period != g.period:
            continue
        if all(h <= limit for h in heads):
            if days > tol.date_days:
                yield Pair(b, g, MatchStatus.DATE_MISMATCH, MatchMethod.EXACT, Rank.DATE,
                           (days, sum(heads)), reason=f"dates {days} days apart")  # fmt: skip
        else:
            yield Pair(b, g, MatchStatus.AMOUNT_MISMATCH, MatchMethod.EXACT, Rank.AMOUNT,
                       (sum(heads), days), reason="amounts differ")  # fmt: skip


def _first_key(inv: ReconInvoice) -> tuple:
    return (inv.period, inv.order, inv.id)


def duplicates(invoices: Sequence[ReconInvoice], tol: Tolerances) -> dict[str, ReconInvoice]:
    """Row id -> the earlier row on the same side it repeats."""
    limit = paise(tol.amount)
    by_block: dict[tuple, list[ReconInvoice]] = defaultdict(list)
    for inv in invoices:
        if inv.supplier_gstin and inv.number.core:
            by_block[(inv.side, inv.supplier_gstin, inv.document_type, inv.number.core)].append(inv)
    found: dict[str, ReconInvoice] = {}
    for inv in invoices:
        if not inv.supplier_gstin:
            continue
        block = by_block.get((inv.side, inv.supplier_gstin, inv.document_type, inv.number.core))
        for other in sorted(block or (), key=_first_key):
            if _first_key(other) >= _first_key(inv):
                break
            if (
                compare(inv.number, other.number) is Compatibility.COMPATIBLE
                and all(h <= limit for h in head_gaps(inv, other))
                and abs((inv.invoice_date - other.invoice_date).days) <= tol.date_days
            ):
                found[inv.id] = other
                break
    return found


def leftover_status(inv: ReconInvoice, duplicate: bool) -> MatchStatus:
    if inv.side is Side.BOOKS:
        return MatchStatus.DUPLICATE_IN_BOOKS if duplicate else MatchStatus.MISSING_IN_2B
    return MatchStatus.DUPLICATE_IN_2B if duplicate else MatchStatus.MISSING_IN_BOOKS
