"""Reconciliation engine: one client's book and 2B documents (all periods) in, one result
per row out. Deterministic and pure: no DB, no LLM.

Passes so far: exact (3.3), fuzzy and GSTIN check (3.4). Candidates from every pass
are assigned one-to-one, best first, so a 2B row can never be paired with two book
rows. Unpaired rows are `missing_in_2b` / `missing_in_books` until the leftover
classifier (3.5).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from itertools import chain

from app.recon import exact, fuzzy, gstin_check
from app.recon.model import Pair, ReconInvoice, RowResult, Side, Tolerances, itc_of
from app.recon.status import MatchStatus

__all__ = ["Tolerances", "assign", "reconcile"]


def assign(candidates: Iterable[Pair]) -> list[Pair]:
    """Greedy one-to-one: best candidate first; each row is used at most once."""
    used: set[str] = set()
    chosen: list[Pair] = []
    for p in sorted(candidates, key=Pair.sort_key):
        if p.book.id in used or p.gstr2b.id in used:
            continue
        used |= {p.book.id, p.gstr2b.id}
        chosen.append(p)
    return chosen


def reconcile(invoices: Sequence[ReconInvoice], tol: Tolerances | None = None) -> list[RowResult]:
    tol = tol or Tolerances()
    books = [i for i in invoices if i.side is Side.BOOKS]
    gstr2b = [i for i in invoices if i.side is Side.GSTR2B]

    results: dict[str, RowResult] = {}
    passes = (exact, fuzzy, gstin_check)
    for p in assign(chain.from_iterable(m.candidates(books, gstr2b, tol) for m in passes)):
        b, g = p.book, p.gstr2b
        results[b.id] = RowResult(b.id, b.side, p.status, g.id, p.method, None, p.reason)
        results[g.id] = RowResult(g.id, g.side, p.status, b.id, p.method, itc_of(g), p.reason)

    out: list[RowResult] = []
    for inv in invoices:
        if inv.id not in results:
            status = (
                MatchStatus.MISSING_IN_2B
                if inv.side is Side.BOOKS
                else MatchStatus.MISSING_IN_BOOKS
            )
            results[inv.id] = RowResult(inv.id, inv.side, status, itc=itc_of(inv))
        out.append(results[inv.id])
    return out
