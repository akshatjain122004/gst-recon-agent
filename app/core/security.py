"""Password hashing (argon2id) and JWT access tokens."""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from pydantic import BaseModel

from app.core.config import get_settings

_hasher = PasswordHasher()

# Verified against when the email is unknown, so timing doesn't reveal which emails exist.
_DUMMY_HASH = _hasher.hash("not-a-real-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


class TokenClaims(BaseModel):
    sub: uuid.UUID  # user id
    firm_id: uuid.UUID
    exp: datetime


def create_access_token(user_id: uuid.UUID, firm_id: uuid.UUID) -> str:
    settings = get_settings()
    exp = datetime.now(UTC) + timedelta(minutes=settings.jwt_expire_minutes)
    payload = {"sub": str(user_id), "firm_id": str(firm_id), "exp": exp}
    return jwt.encode(payload, settings.require_jwt_secret(), algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> TokenClaims:
    """Raises `jwt.InvalidTokenError` (or a pydantic error) on any bad token."""
    settings = get_settings()
    payload = jwt.decode(
        token,
        settings.require_jwt_secret(),
        algorithms=[settings.jwt_algorithm],
        options={"require": ["sub", "firm_id", "exp"]},
    )
    return TokenClaims.model_validate(payload)
