import uuid

import jwt
import pytest

from app.core.config import Settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_hash_and_verify() -> None:
    h = hash_password("s3cret pass")
    assert h.startswith("$argon2id$")
    assert verify_password("s3cret pass", h)
    assert not verify_password("wrong", h)


def test_verify_handles_missing_and_corrupt_hash() -> None:
    assert not verify_password("anything", None)
    assert not verify_password("not-a-real-password", None)  # the dummy hash's own password
    assert not verify_password("anything", "not-a-hash")


def test_token_round_trip() -> None:
    user, firm = uuid.uuid4(), uuid.uuid4()
    claims = decode_access_token(create_access_token(user, firm))
    assert (claims.sub, claims.firm_id) == (user, firm)


def test_tampered_token_rejected() -> None:
    token = create_access_token(uuid.uuid4(), uuid.uuid4())
    head, body, sig = token.split(".")
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(f"{head}.{body}.{sig[::-1]}")


def test_short_jwt_secret_refused() -> None:
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        Settings(jwt_secret="short").require_jwt_secret()


@pytest.mark.parametrize("role", ["gst_app; DROP TABLE x", "1abc", "a-b"])
def test_app_role_must_be_plain_identifier(role: str) -> None:
    with pytest.raises(ValueError, match="plain SQL identifier"):
        Settings(db_app_role=role)
