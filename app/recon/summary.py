"""ITC summary for one client and period: what is safe to claim, what isn't, and why.

Each document lands in exactly one bucket, in one period:
- a pair (matched, or any mismatch / probable pair) counts once, valued on its 2B row
  (2B is what can be claimed), in the 2B row's period. A carried-forward invoice is
  claimed in the month it appeared in 2B.
- an unpaired row counts alone, valued on itself, in its own period.

    safe            matched, ITC eligible (itcavl = Y, not reverse charge, not a credit note)
    not_eligible    matched, itcavl = N: with the 2B reason in plain words and the action
    reverse_charge  matched, rev = Y: the buyer pays the tax; a separate ITC total
    credit_notes    matched credit notes: reduce ITC (amounts stored positive)
    at_risk         missing_in_2b invoices / debit notes: ITC at risk
    review          everything else, by match status

Unsure means not safe: nothing but `matched` + eligible is ever counted as safe.
Amounts are Decimal, added exactly. PROVISIONAL: see docs/decisions/0013.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final

from pydantic import BaseModel, ConfigDict

from app.db.enums import DocumentType
from app.importers.gstr2b_fields import ITC_REASONS
from app.recon.model import ReconInvoice, RowResult, Side, itc_of
from app.recon.status import ItcEligibility, MatchStatus

ZERO: Final = Decimal("0.00")
UNKNOWN_REASON_EN: Final = (
    "2B says ITC is not available (reason: {rsn}). Check with the supplier before claiming."
)
UNKNOWN_REASON_HI: Final = "2B के अनुसार ITC उपलब्ध नहीं है (कारण: {rsn})। क्लेम से पहले सप्लायर से जाँच करें।"
NO_REASON: Final = "not given"


class Bucket(BaseModel):
    model_config = ConfigDict(frozen=True)

    count: int = 0  # documents (a pair is one)
    taxable: Decimal = ZERO
    igst: Decimal = ZERO
    cgst: Decimal = ZERO
    sgst: Decimal = ZERO
    cess: Decimal = ZERO
    rows: tuple[str, ...] = ()  # every row id it covers, both sides of a pair
    valued: tuple[str, ...] = ()  # the rows its amounts come from (2B side of a pair)

    @property
    def tax(self) -> Decimal:
        return self.igst + self.cgst + self.sgst + self.cess


class NotEligibleItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    book_id: str
    gstr2b_id: str
    rsn: str | None
    reason: str  # plain words + the action, English
    reason_hi: str
    tax: Decimal


class ItcSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    period: str
    safe: Bucket
    not_eligible: Bucket
    not_eligible_items: tuple[NotEligibleItem, ...]
    reverse_charge: Bucket
    credit_notes: Bucket
    at_risk: Bucket
    review: dict[MatchStatus, Bucket]


@dataclass
class _Acc:
    rows: list[str] = field(default_factory=list)
    valued: list[ReconInvoice] = field(default_factory=list)

    def add(self, value: ReconInvoice, *row_ids: str) -> None:
        self.rows.extend(row_ids)
        self.valued.append(value)

    def freeze(self) -> Bucket:
        v = self.valued
        return Bucket(
            count=len(v),
            taxable=sum((i.taxable_value for i in v), ZERO),
            igst=sum((i.igst for i in v), ZERO),
            cgst=sum((i.cgst for i in v), ZERO),
            sgst=sum((i.sgst for i in v), ZERO),
            cess=sum((i.cess for i in v), ZERO),
            rows=tuple(self.rows),
            valued=tuple(i.id for i in v),
        )


def _reason(rsn: str | None) -> tuple[str, str]:
    known = ITC_REASONS.get(rsn or "")
    if known:
        return known["en"], known["hi"]
    code = rsn or NO_REASON
    return UNKNOWN_REASON_EN.format(rsn=code), UNKNOWN_REASON_HI.format(rsn=code)


def summarise(
    invoices: Sequence[ReconInvoice], results: Sequence[RowResult], period: str
) -> ItcSummary:
    by_id = {i.id: i for i in invoices}
    named = {
        k: _Acc() for k in ("safe", "not_eligible", "reverse_charge", "credit_notes", "at_risk")
    }
    review = {s: _Acc() for s in MatchStatus if s is not MatchStatus.MATCHED}
    items: list[NotEligibleItem] = []

    for r in sorted(results, key=lambda r: r.id):
        inv = by_id[r.id]
        partner = by_id[r.partner_id] if r.partner_id else None
        if partner is not None and inv.side is Side.BOOKS:
            continue  # a pair is handled once, from its 2B row
        if inv.period != period:
            continue  # pairs belong to the 2B row's period; lone rows to their own
        rows = (partner.id, inv.id) if partner is not None else (inv.id,)

        if r.status is MatchStatus.MATCHED:
            itc = itc_of(inv)
            if itc is ItcEligibility.ELIGIBLE:
                named["safe"].add(inv, *rows)
            elif itc is ItcEligibility.REVERSE_CHARGE:
                named["reverse_charge"].add(inv, *rows)
            elif itc is ItcEligibility.CREDIT_NOTE:
                named["credit_notes"].add(inv, *rows)
            else:  # not eligible, or anything unexpected: never safe
                named["not_eligible"].add(inv, *rows)
                en, hi = _reason(inv.itc_reason)
                items.append(
                    NotEligibleItem(
                        book_id=rows[0], gstr2b_id=inv.id, rsn=inv.itc_reason,
                        reason=en, reason_hi=hi,
                        tax=inv.igst + inv.cgst + inv.sgst + inv.cess,
                    )
                )  # fmt: skip
        elif (
            r.status is MatchStatus.MISSING_IN_2B and inv.document_type != DocumentType.CREDIT_NOTE
        ):
            named["at_risk"].add(inv, *rows)
        else:
            review[r.status].add(inv, *rows)

    return ItcSummary(
        period=period,
        safe=named["safe"].freeze(),
        not_eligible=named["not_eligible"].freeze(),
        not_eligible_items=tuple(items),
        reverse_charge=named["reverse_charge"].freeze(),
        credit_notes=named["credit_notes"].freeze(),
        at_risk=named["at_risk"].freeze(),
        review={s: a.freeze() for s, a in review.items()},
    )
