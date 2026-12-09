"""Leftovers: what the matching passes couldn't match gets exactly one status.

1. Review pairs (same supplier GSTIN and document type, compatible number):
   - same period: amounts within tolerance but the invoice dates in different calendar
     months -> `date_mismatch` (CA rule B1, 0015: another day in the same month matches);
     taxable value or a tax head outside tolerance -> `amount_mismatch`.
   - across periods (rules B7-B9, decisions 0014 and 0015), method `carried_forward`:
     - filed late (2B in a later period) with a date in another month -> `date_mismatch`. With
       other amounts they are kept apart (CA rule B9, 0015): no pair, each side stays
       missing. (Same date and amounts: the exact pass already matched it.)
     - booked after its 2B month -> `probable_match`, whatever the amounts: it may have
       been claimed from that 2B already, so a person checks before it counts.
   These compete with the other passes' candidates in one-to-one assignment, ranked
   below every match, the GSTIN check and every same-period pair.
2. Duplicates, found BEFORE pairing (interim rule B3): the same document as an EARLIER
   row on the same side (same GSTIN, document type, compatible number, every amount and
   the date within tolerance; any period). The whole group is held: every copy gets
   `duplicate_in_books` / `duplicate_in_2b`, and so does the row on the other side that
   the first copy would have paired with. No partners: input order must never decide
   which copy is claimed.
3. Everything else: `missing_in_2b` (books) / `missing_in_books` (2B).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence

from app.recon.exact import compatible_pairs, head_gaps, paise, same_month
from app.recon.model import Pair, Rank, ReconInvoice, Side, Tolerances
from app.recon.normalise import Compatibility, compare
from app.recon.status import MatchMethod, MatchStatus


def candidates(
    books: Sequence[ReconInvoice], gstr2b: Sequence[ReconInvoice], tol: Tolerances
) -> Iterable[Pair]:
    limit = paise(tol.amount)
    for b, g, heads, days in compatible_pairs(books, gstr2b):
        amounts_ok = all(h <= limit for h in heads)
        if b.period == g.period:
            if not amounts_ok:
                yield Pair(b, g, MatchStatus.AMOUNT_MISMATCH, MatchMethod.EXACT, Rank.AMOUNT,
                           (sum(heads), days), reason="amounts differ")  # fmt: skip
            elif not same_month(b, g):
                yield Pair(b, g, MatchStatus.DATE_MISMATCH, MatchMethod.EXACT, Rank.DATE,
                           (days, sum(heads)),
                           reason=f"dates in different months, {days} days apart")  # fmt: skip
            continue
        cf = MatchMethod.CARRIED_FORWARD
        where = f"booked in {b.period}, in 2B for {g.period}"
        if b.period > g.period:
            yield Pair(b, g, MatchStatus.PROBABLE_MATCH, cf, Rank.CROSS_PERIOD,
                       (sum(heads), days),
                       reason=f"{where}: booked after its 2B month; check it wasn't "
                       "claimed from that 2B already")  # fmt: skip
        elif not amounts_ok:
            continue  # CA rule B9 (decision 0015): filed late AND amounts differ -> apart
        elif not same_month(b, g):
            yield Pair(b, g, MatchStatus.DATE_MISMATCH, cf, Rank.CROSS_PERIOD,
                       (days, sum(heads)),
                       reason=f"{where}; dates in different months, {days} days apart")  # fmt: skip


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
    for row_id, first in found.items():  # point every copy at the group's first row
        while first.id in found:
            first = found[first.id]
        found[row_id] = first
    return found


def duplicate_status(side: Side) -> MatchStatus:
    return MatchStatus.DUPLICATE_IN_BOOKS if side is Side.BOOKS else MatchStatus.DUPLICATE_IN_2B


def leftover_status(inv: ReconInvoice) -> MatchStatus:
    return MatchStatus.MISSING_IN_2B if inv.side is Side.BOOKS else MatchStatus.MISSING_IN_BOOKS
