"""Exact pass: same supplier GSTIN, same document type, same period, compatible invoice
numbers, dates within tolerance, and taxable value AND each tax head within tolerance.

Same total but IGST on one side and CGST+SGST on the other is a `tax_head_mismatch`
(rare: usually a supplier filing error). Pure: candidates in, candidates out; the engine
assigns them one-to-one.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from decimal import Decimal

from app.recon.model import Pair, ReconInvoice, Tolerances
from app.recon.normalise import Compatibility, compare
from app.recon.status import MatchMethod, MatchStatus

RANK_MATCHED = 0
RANK_TAX_HEAD = 1


def _paise(v: Decimal) -> int:
    return int(v * 100)


def _diff(a: Decimal, b: Decimal) -> int:
    return abs(_paise(a) - _paise(b))


def _block_key(inv: ReconInvoice) -> tuple:
    return (inv.supplier_gstin, inv.document_type, inv.period, inv.number.core)


def candidates(
    books: Sequence[ReconInvoice], gstr2b: Sequence[ReconInvoice], tol: Tolerances
) -> Iterable[Pair]:
    by_block: dict[tuple, list[ReconInvoice]] = defaultdict(list)
    for g in gstr2b:
        if g.supplier_gstin and g.number.core:
            by_block[_block_key(g)].append(g)
    limit = _paise(tol.amount)
    for b in books:
        if not b.supplier_gstin:
            continue
        for g in by_block.get(_block_key(b), ()):
            if compare(b.number, g.number) is not Compatibility.COMPATIBLE:
                continue
            days = abs((b.invoice_date - g.invoice_date).days)
            if days > tol.date_days:
                continue
            heads = [
                _diff(b.taxable_value, g.taxable_value),
                _diff(b.igst, g.igst),
                _diff(b.cgst, g.cgst),
                _diff(b.sgst, g.sgst),
                _diff(b.cess, g.cess),
            ]
            if all(h <= limit for h in heads):
                yield Pair(b, g, MatchStatus.MATCHED, MatchMethod.EXACT,
                           RANK_MATCHED, (sum(heads), days))  # fmt: skip
                continue
            tax_b = b.igst + b.cgst + b.sgst
            tax_g = g.igst + g.cgst + g.sgst
            split_differs = (b.igst > 0) != (g.igst > 0)
            if (
                split_differs
                and heads[0] <= limit
                and heads[4] <= limit
                and _diff(tax_b, tax_g) <= limit
            ):
                yield Pair(
                    b, g, MatchStatus.TAX_HEAD_MISMATCH, MatchMethod.EXACT, RANK_TAX_HEAD,
                    (heads[0] + _diff(tax_b, tax_g), days),
                    reason="IGST in one, CGST+SGST in the other",
                )  # fmt: skip
