"""The firm's own settings. Today: the amount tolerance (CA rule B2, decision 0015).

GET  /firm/settings   any user of the firm
PUT  /firm/settings   partners only; every change goes to audit_log
"""

from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, field_serializer, field_validator
from sqlalchemy import select

from app.api.deps import Ctx
from app.db.enums import UserRole
from app.db.models import AuditLog, FirmSettings
from app.recon.defaults import AMOUNT_TOLERANCE

router = APIRouter(prefix="/firm", tags=["firm"])

MAX_TOLERANCE = Decimal("100.00")  # same bound as the DB check constraint
_CENT = Decimal("0.01")


class SettingsOut(BaseModel):
    amount_tolerance: Decimal

    @field_serializer("amount_tolerance")
    def _as_text(self, value: Decimal) -> str:
        return str(value.quantize(_CENT))  # money as a string, never a JSON float


class SettingsIn(BaseModel):
    amount_tolerance: Decimal

    @field_validator("amount_tolerance", mode="before")
    @classmethod
    def _decimal_text(cls, value: object) -> Decimal:
        # Money never passes through float: accept a string or an integer only.
        if isinstance(value, bool) or not isinstance(value, (str, int)):
            raise ValueError('send the tolerance as a string, e.g. "10.00"')
        try:
            amount = Decimal(str(value).strip())
        except InvalidOperation:
            raise ValueError("not a number") from None
        if not amount.is_finite() or amount != amount.quantize(_CENT):
            raise ValueError("at most two decimal places")
        if not Decimal("0") <= amount <= MAX_TOLERANCE:
            raise ValueError(f"must be between 0 and {MAX_TOLERANCE}")
        return amount.quantize(_CENT)


def _current(ctx: Ctx) -> FirmSettings | None:
    return ctx.db.scalar(select(FirmSettings).where(FirmSettings.firm_id == ctx.firm_id))


@router.get("/settings")
def get_settings_(ctx: Ctx) -> SettingsOut:
    row = _current(ctx)
    return SettingsOut(amount_tolerance=row.amount_tolerance if row else AMOUNT_TOLERANCE)


@router.put("/settings")
def put_settings(body: SettingsIn, ctx: Ctx) -> SettingsOut:
    if ctx.user.role != UserRole.PARTNER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Only a partner can change settings")
    row = _current(ctx)
    old = row.amount_tolerance if row else AMOUNT_TOLERANCE
    if row is None:
        row = FirmSettings(firm_id=ctx.firm_id)
        ctx.db.add(row)
    row.amount_tolerance = body.amount_tolerance
    row.updated_by = ctx.user.id
    ctx.db.add(
        AuditLog(
            firm_id=ctx.firm_id,
            user_id=ctx.user.id,
            entity_type="firm_settings",
            entity_id=str(ctx.firm_id),
            action="update",
            details={
                "amount_tolerance": {
                    "old": str(old.quantize(_CENT)),
                    "new": str(body.amount_tolerance),
                }
            },
        )
    )
    ctx.db.flush()
    return SettingsOut(amount_tolerance=row.amount_tolerance)
