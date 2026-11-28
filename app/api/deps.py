"""Request dependencies: the authenticated user and a firm-scoped DB transaction."""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import TokenClaims, decode_access_token
from app.db.models import User
from app.db.session import firm_session

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

_UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Not authenticated",
    headers={"WWW-Authenticate": "Bearer"},
)


def _claims(token: Annotated[str, Depends(oauth2_scheme)]) -> TokenClaims:
    try:
        return decode_access_token(token)
    except (jwt.InvalidTokenError, ValidationError):
        raise _UNAUTHORIZED from None


@dataclass(frozen=True)
class FirmContext:
    """Everything a firm-scoped handler needs. `db` is inside a transaction with
    `app.firm_id` set, so RLS applies; handlers still filter by `firm_id` explicitly."""

    db: Session
    user: User
    firm_id: uuid.UUID


def get_firm_context(claims: Annotated[TokenClaims, Depends(_claims)]) -> Iterator[FirmContext]:
    with firm_session(claims.firm_id) as db:
        user = db.scalar(select(User).where(User.id == claims.sub, User.firm_id == claims.firm_id))
        if user is None or not user.is_active:
            raise _UNAUTHORIZED
        yield FirmContext(db=db, user=user, firm_id=claims.firm_id)


Ctx = Annotated[FirmContext, Depends(get_firm_context)]
