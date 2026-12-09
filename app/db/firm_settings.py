"""Load a firm's reconciliation settings as the engine's `Tolerances`.

The engine stays pure (no DB); callers such as the reconcile job load these first.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import FirmSettings
from app.recon.model import Tolerances


def load_tolerances(db: Session, firm_id: uuid.UUID) -> Tolerances:
    row = db.scalar(select(FirmSettings).where(FirmSettings.firm_id == firm_id))
    if row is None:
        return Tolerances()  # never changed: the defaults (±₹1)
    return Tolerances(amount=row.amount_tolerance)
