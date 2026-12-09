"""Exact pass: same supplier GSTIN, same document type, compatible invoice numbers, the
same invoice date (interim rule B1, decision 0014), and taxable value AND each tax head
within tolerance.

- Same period -> `matched` (exact).
- Book from an earlier period, 2B from a later one -> `matched` (carried_forward): the
  supplier filed late. Before a book invoice is called missing_in_2b, later 2Bs are
  searched.
- Same total but IGST on one side and CGST+SGST on the other -> `tax_head_mismatch`
  (rare: usually a supplier filing error).

Pure: candidates in, candidates out; the engine assigns them one-to-one.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator, Sequence
from decimal import Decimal

from app.recon.model import Pair, Rank, ReconInvoice, Tolerances
from app.recon.normalise import Compatibility, compare
from app.recon.status import MatchMethod, MatchStatus


def paise(v: Decimal) -> int:
    return int(v * 100)


def diff(a: Decimal, b: Decimal) -> int:
    return abs(paise(a) - paise(b))


def head_gaps(a: ReconInvoice, b: ReconInvoice) -> list[int]:
    """Paise apart on taxable value, IGST, CGST, SGST, cess."""
    return [
        diff(a.taxable_value, b.taxable_value),
        diff(a.igst, b.igst),
        diff(a.cgst, b.cgst),
        diff(a.sgst, b.sgst),
        diff(a.cess, b.cess),
    ]


def _block_key(inv: ReconInvoice) -> tuple:
    return (inv.supplier_gstin, inv.document_type, inv.number.core)


def compatible_pairs(
    books: Sequence[ReconInvoice], gstr2b: Sequence[ReconInvoice]
) -> Iterator[tuple[ReconInvoice, ReconInvoice, list[int], int]]:
    """Every (book, 2B) with the same GSTIN and document type and compatible numbers, in
    any periods, with their head gaps (paise) and days apart."""
    by_block: dict[tuple, list[ReconInvoice]] = defaultdict(list)
    for g in gstr2b:
        if g.supplier_gstin and g.number.core:
            by_block[_block_key(g)].append(g)
    for b in books:
        if not b.supplier_gstin:
            continue
        for g in by_block.get(_block_key(b), ()):
            if compare(b.number, g.number) is Compatibility.COMPATIBLE:
                yield b, g, head_gaps(b, g), abs((b.invoice_date - g.invoice_date).days)


def same_month(a: ReconInvoice, b: ReconInvoice) -> bool:
    """CA rule B1 (decision 0015): invoice dates count as the same when they fall in the
    same calendar month; the day may differ. Another month is a `date_mismatch`."""
    return (a.invoice_date.year, a.invoice_date.month) == (
        b.invoice_date.year,
        b.invoice_date.month,
    )


def candidates(
    books: Sequence[ReconInvoice], gstr2b: Sequence[ReconInvoice], tol: Tolerances
) -> Iterable[Pair]:
    limit = paise(tol.amount)
    for b, g, heads, days in compatible_pairs(books, gstr2b):
        if not same_month(b, g):
            continue
        same_period = b.period == g.period
        if not same_period and not g.period > b.period:
            continue  # only a later 2B can carry a book invoice forward
        if all(h <= limit for h in heads):
            if same_period:
                yield Pair(
                    b, g, MatchStatus.MATCHED, MatchMethod.EXACT, Rank.EXACT, (sum(heads), days)
                )
            else:
                yield Pair(
                    b,
                    g,
                    MatchStatus.MATCHED,
                    MatchMethod.CARRIED_FORWARD,
                    Rank.CARRIED_FORWARD,
                    (sum(heads), days),
                    reason=f"booked in {b.period}, in 2B for {g.period}",
                )
            continue
        if not same_period:
            continue
        tax_b = b.igst + b.cgst + b.sgst
        tax_g = g.igst + g.cgst + g.sgst
        split_differs = (b.igst > 0) != (g.igst > 0)
        if (
            split_differs
            and heads[0] <= limit
            and heads[4] <= limit
            and diff(tax_b, tax_g) <= limit
        ):
            yield Pair(
                b,
                g,
                MatchStatus.TAX_HEAD_MISMATCH,
                MatchMethod.EXACT,
                Rank.TAX_HEAD,
                (heads[0] + diff(tax_b, tax_g), days),
                reason="IGST in one, CGST+SGST in the other",
            )
