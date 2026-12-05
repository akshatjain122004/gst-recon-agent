"""GSTIN check: the same invoice (compatible number, same amount) booked under another
GSTIN of the same PAN (head office vs branch, old registration) -> gstin_mismatch,
never matched: ITC follows the GSTIN in 2B.

The branch may be in another state, so the tax split may differ: taxable value, total
tax and cess must agree, not each head. GSTIN typos never reach here: the import
checksum holds them back.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence

from app.core.gstin import pan_of
from app.recon.exact import diff, paise
from app.recon.model import Pair, Rank, ReconInvoice, Tolerances
from app.recon.normalise import Compatibility, compare
from app.recon.status import MatchMethod, MatchStatus


def _block_key(inv: ReconInvoice) -> tuple:
    return (pan_of(inv.supplier_gstin or ""), inv.document_type, inv.period, inv.number.core)


def candidates(
    books: Sequence[ReconInvoice], gstr2b: Sequence[ReconInvoice], tol: Tolerances
) -> Iterable[Pair]:
    by_block: dict[tuple, list[ReconInvoice]] = defaultdict(list)
    for g in gstr2b:
        if g.supplier_gstin and g.number.core:
            by_block[_block_key(g)].append(g)
    limit = paise(tol.amount)
    for b in books:
        if not b.supplier_gstin:
            continue
        for g in by_block.get(_block_key(b), ()):
            if g.supplier_gstin == b.supplier_gstin:
                continue
            if compare(b.number, g.number) is not Compatibility.COMPATIBLE:
                continue
            tax = diff(b.igst + b.cgst + b.sgst, g.igst + g.cgst + g.sgst)
            gaps = [diff(b.taxable_value, g.taxable_value), tax, diff(b.cess, g.cess)]
            if any(x > limit for x in gaps):
                continue
            days = abs((b.invoice_date - g.invoice_date).days)
            yield Pair(
                b,
                g,
                MatchStatus.GSTIN_MISMATCH,
                MatchMethod.EXACT,
                Rank.GSTIN,
                (sum(gaps), days),
                reason=f"booked under {b.supplier_gstin}, filed by {g.supplier_gstin}",
            )
