"""Engine and sessions for the runtime app role.

Every unit of work runs in one transaction that first sets `app.firm_id` with
`set_config(..., is_local => true)` (same as `SET LOCAL`), so the setting dies with the
transaction and can never leak to the next request on a pooled connection.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True)


@lru_cache
def _session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def set_firm(session: Session, firm_id: uuid.UUID) -> None:
    session.execute(
        text("SELECT set_config('app.firm_id', :firm_id, true)"), {"firm_id": str(firm_id)}
    )


@contextmanager
def firm_session(firm_id: uuid.UUID) -> Iterator[Session]:
    """A transaction scoped to one firm. Commits on success, rolls back on error."""
    with _session_factory()() as session, session.begin():
        set_firm(session, firm_id)
        yield session


@contextmanager
def unscoped_session() -> Iterator[Session]:
    """A transaction with no firm set: RLS shows zero client rows. For login and health only."""
    with _session_factory()() as session, session.begin():
        yield session
