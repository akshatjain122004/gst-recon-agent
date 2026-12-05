"""Fuzzy pass: same supplier GSTIN, document type and period; numbers whose digits agree
but whose letters don't (another prefix, series letter, suffix or FY).

Digits are never fuzzy: if the digit groups differ they are different invoices, so
consecutive numbers (…0123 / …0124) can never pair here. Amounts (taxable and each head)
and dates must be within tolerance.

    letters score > 90, same FY and suffix  -> matched (fuzzy)
    any prefix / FY / suffix conflict        -> probable_match (never counts as matched)
    letters score 75-90                      -> probable_match
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence

from rapidfuzz import fuzz

from app.recon.exact import diff, paise
from app.recon.model import Pair, Rank, ReconInvoice, Tolerances
from app.recon.normalise import Compatibility, InvoiceNumber, compare
from app.recon.status import MatchMethod, MatchStatus

MATCH_ABOVE = 90.0
PROBABLE_FROM = 75.0


def _letters(n: InvoiceNumber) -> str:
    inner = "".join(t for t in n.core.split("-") if not t.isdigit())
    return f"{n.prefix or ''}{inner}{n.suffix or ''}"


def _core_digits(n: InvoiceNumber) -> tuple[str, ...]:
    return tuple(t for t in n.core.split("-") if t.isdigit())


def letters_score(a: InvoiceNumber, b: InvoiceNumber) -> float:
    """rapidfuzz ratio (0-100) on the non-digit parts only."""
    return fuzz.ratio(_letters(a), _letters(b))


def _block_key(inv: ReconInvoice) -> tuple:
    return (inv.supplier_gstin, inv.document_type, inv.period, _core_digits(inv.number))


def candidates(
    books: Sequence[ReconInvoice], gstr2b: Sequence[ReconInvoice], tol: Tolerances
) -> Iterable[Pair]:
    by_block: dict[tuple, list[ReconInvoice]] = defaultdict(list)
    for g in gstr2b:
        if g.supplier_gstin and _core_digits(g.number):
            by_block[_block_key(g)].append(g)
    limit = paise(tol.amount)
    for b in books:
        if not b.supplier_gstin:
            continue
        for g in by_block.get(_block_key(b), ()):
            relation = compare(b.number, g.number)
            if relation is Compatibility.COMPATIBLE:
                continue  # the exact pass's job
            days = abs((b.invoice_date - g.invoice_date).days)
            heads = [
                diff(b.taxable_value, g.taxable_value),
                diff(b.igst, g.igst),
                diff(b.cgst, g.cgst),
                diff(b.sgst, g.sgst),
                diff(b.cess, g.cess),
            ]
            if days > tol.date_days or any(h > limit for h in heads):
                continue
            score = letters_score(b.number, g.number)
            fy_conflict = bool(b.number.fy and g.number.fy and b.number.fy != g.number.fy)
            same_suffix = b.number.suffix == g.number.suffix
            distance = (round((100 - score) * 100), sum(heads), days)
            if score > MATCH_ABOVE and not fy_conflict and same_suffix:
                yield Pair(
                    b,
                    g,
                    MatchStatus.MATCHED,
                    MatchMethod.FUZZY,
                    Rank.FUZZY,
                    distance,
                    reason=f"invoice numbers differ only slightly ({score:.0f}%)",
                )
            elif relation is Compatibility.CONFLICT or score >= PROBABLE_FROM:
                why = (
                    "different financial year"
                    if fy_conflict
                    else "different prefix, series or suffix"
                )
                yield Pair(
                    b,
                    g,
                    MatchStatus.PROBABLE_MATCH,
                    MatchMethod.FUZZY,
                    Rank.PROBABLE,
                    distance,
                    reason=f"same amount and date; {why}",
                )
