"""Reconciliation engine: one client's book and 2B documents (all periods) in, one result
per row out. Deterministic and pure: no DB, no LLM.

Passes: exact and carry-forward (exact.py), fuzzy (fuzzy.py), GSTIN check
(gstin_check.py) and mismatch pairs (classify.py). All candidates are assigned
one-to-one, best first, so a 2B row can never be paired with two book rows. Rows left
unpaired are missing; repeats of an earlier row are set aside as duplicates
before pairing (classify.py). Every row gets exactly one status.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from itertools import chain

from app.recon import classify, exact, fuzzy, gstin_check
from app.recon.model import Pair, ReconInvoice, RowResult, Side, Tolerances, itc_of

__all__ = ["Tolerances", "assign", "reconcile"]

PASSES = (exact, fuzzy, gstin_check, classify)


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
    repeats = classify.duplicates(invoices, tol)  # set aside before any pairing
    books = [i for i in invoices if i.side is Side.BOOKS and i.id not in repeats]
    gstr2b = [i for i in invoices if i.side is Side.GSTR2B and i.id not in repeats]

    results: dict[str, RowResult] = {}
    for p in assign(chain.from_iterable(m.candidates(books, gstr2b, tol) for m in PASSES)):
        b, g = p.book, p.gstr2b
        results[b.id] = RowResult(
            b.id, b.side, p.status, g.id, p.method, None, p.reason, partner_period=g.period
        )
        results[g.id] = RowResult(
            g.id, g.side, p.status, b.id, p.method, itc_of(g), p.reason, partner_period=b.period
        )

    for inv in (i for i in invoices if i.id not in results):
        first = repeats.get(inv.id)
        reason = f"same document as {first.id}" if first else ""
        status = classify.leftover_status(inv, duplicate=first is not None)
        results[inv.id] = RowResult(inv.id, inv.side, status, itc=itc_of(inv), reason=reason)
    return [results[i.id] for i in invoices]
