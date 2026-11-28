"""Load and save confirmed purchase register mappings (one per client and header layout).

Queries filter by firm_id explicitly; row-level security is the second layer.
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import models as m
from app.importers.column_mapping import ConfirmedMapping
from app.importers.purchase_fields import BookField


def load_mapping(
    session: Session, firm_id: uuid.UUID, client_id: uuid.UUID, signature: str
) -> ConfirmedMapping | None:
    row = session.scalars(
        select(m.ColumnMapping).where(
            m.ColumnMapping.firm_id == firm_id,
            m.ColumnMapping.client_id == client_id,
            m.ColumnMapping.signature == signature,
        )
    ).one_or_none()
    if row is None:
        return None
    return ConfirmedMapping(
        signature=row.signature,
        columns={BookField(k): v for k, v in row.columns.items()},
        ignored=tuple(row.ignored),
        date_order=row.date_order,
    )


def save_mapping(
    session: Session,
    firm_id: uuid.UUID,
    client_id: uuid.UUID,
    mapping: ConfirmedMapping,
    headers: list[str],
    user_id: uuid.UUID | None,
) -> uuid.UUID:
    """Insert, or replace the mapping for the same layout. Logged to audit_log."""
    values = {
        "headers": headers,
        "columns": {f.value: h for f, h in mapping.columns.items()},
        "ignored": list(mapping.ignored),
        "date_order": mapping.date_order,
        "confirmed_by": user_id,
    }
    stmt = (
        insert(m.ColumnMapping)
        .values(firm_id=firm_id, client_id=client_id, signature=mapping.signature, **values)
        .on_conflict_do_update(
            index_elements=["firm_id", "client_id", "signature"],
            set_={**values, "confirmed_at": func.now()},
        )
        .returning(m.ColumnMapping.id)
    )
    mapping_id = session.execute(stmt).scalar_one()
    session.add(
        m.AuditLog(
            firm_id=firm_id,
            user_id=user_id,
            entity_type="column_mapping",
            entity_id=str(mapping_id),
            action="confirm_mapping",
            details={"client_id": str(client_id), **values, "confirmed_by": str(user_id)},
        )
    )
    session.flush()
    return mapping_id
