"""Reconciliation engine: one client's book and 2B documents (all periods) in, one result
per row out. Deterministic and pure: no DB, no LLM.

Passes: exact and carry-forward (exact.py), fuzzy (fuzzy.py), GSTIN check
(gstin_check.py) and mismatch pairs (classify.py). All candidates are assigned
one-to-one, best first, so a 2B row can never be paired with two book rows. Rows left
unpaired are missing. Repeats of an earlier row are set aside before pairing, and the
whole duplicate group is held for review with the row its first copy would pair with
(classify.py). Every row gets exactly one status.
"""

from __future__ import annotations

from collections import defaultdict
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
    groups: dict[str, list[str]] = defaultdict(list)  # first row id -> every copy
    for row_id, first in sorted(repeats.items(), key=lambda kv: kv[0]):
        groups[first.id].append(row_id)
    for first_id, copies in groups.items():
        copies.insert(0, first_id)
    books = [i for i in invoices if i.side is Side.BOOKS and i.id not in repeats]
    gstr2b = [i for i in invoices if i.side is Side.GSTR2B and i.id not in repeats]

    def held(inv: ReconInvoice, first_id: str) -> RowResult:
        copies = groups[first_id]
        if inv.id in copies:
            others = ", ".join(c for c in copies if c != inv.id)
            reason = f"same document as {others}: check which one is real"
        else:
            reason = f"held: {', '.join(copies)} are the same document entered more than once"
        status = classify.duplicate_status(by_id[first_id].side)
        return RowResult(inv.id, inv.side, status, itc=itc_of(inv), reason=reason)

    by_id = {i.id: i for i in invoices}
    results: dict[str, RowResult] = {}
    for p in assign(chain.from_iterable(m.candidates(books, gstr2b, tol) for m in PASSES)):
        b, g = p.book, p.gstr2b
        if b.id in groups or g.id in groups:  # a duplicate group holds its partner too
            results[b.id] = held(b, b.id if b.id in groups else g.id)
            results[g.id] = held(g, g.id if g.id in groups else b.id)
            continue
        results[b.id] = RowResult(
            b.id, b.side, p.status, g.id, p.method, None, p.reason, partner_period=g.period
        )
        results[g.id] = RowResult(
            g.id, g.side, p.status, b.id, p.method, itc_of(g), p.reason, partner_period=b.period
        )

    for inv in (i for i in invoices if i.id not in results):
        first = repeats[inv.id].id if inv.id in repeats else inv.id
        if first in groups:
            results[inv.id] = held(inv, first)
        else:
            status = classify.leftover_status(inv)
            results[inv.id] = RowResult(inv.id, inv.side, status, itc=itc_of(inv))
    return [results[i.id] for i in invoices]
