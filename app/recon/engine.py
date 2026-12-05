"""Reconciliation engine: one client's book and 2B documents (all periods) in, one result
per row out. Deterministic and pure: no DB, no LLM.

Phase 3.2 stub: everything is unmatched. The matching passes arrive in 3.3-3.5, each
measured by `python -m app.recon.evaluate`.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.recon.model import ReconInvoice, RowResult, Side, itc_of
from app.recon.status import MatchStatus


def reconcile(invoices: Sequence[ReconInvoice]) -> list[RowResult]:
    return [
        RowResult(
            id=inv.id,
            side=inv.side,
            status=MatchStatus.MISSING_IN_2B
            if inv.side is Side.BOOKS
            else MatchStatus.MISSING_IN_BOOKS,
            itc=itc_of(inv),
        )
        for inv in invoices
    ]
