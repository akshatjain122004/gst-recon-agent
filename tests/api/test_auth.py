import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.core.config import get_settings
from app.core.security import create_access_token
from tests.conftest import PASSWORD, SeededFirm, login

pytestmark = pytest.mark.db


def test_login_returns_token_and_me_works(client: TestClient, firm_a: SeededFirm) -> None:
    headers = login(client, firm_a.email)
    me = client.get("/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["firm_id"] == str(firm_a.firm_id)
    assert me.json()["email"] == firm_a.email


def test_login_email_is_case_insensitive(client: TestClient, firm_a: SeededFirm) -> None:
    login(client, f"  {firm_a.email.upper()} ")


@pytest.mark.parametrize(
    ("email", "password"),
    [("a@firm-a.test", "wrong password"), ("nobody@nowhere.test", PASSWORD)],
)
def test_bad_credentials_get_the_same_401(
    client: TestClient, firm_a: SeededFirm, email: str, password: str
) -> None:
    resp = client.post("/auth/login", data={"username": email, "password": password})
    assert resp.status_code == 401
    assert resp.json() == {"detail": "Incorrect email or password"}


def test_inactive_user_cannot_log_in_or_use_old_token(
    client: TestClient, firm_a: SeededFirm, clean_db: Engine
) -> None:
    headers = login(client, firm_a.email)
    with clean_db.begin() as conn:
        conn.execute(
            text("UPDATE users SET is_active = false WHERE id = :u"), {"u": firm_a.user_id}
        )
    resp = client.post("/auth/login", data={"username": firm_a.email, "password": PASSWORD})
    assert resp.status_code == 401
    assert client.get("/auth/me", headers=headers).status_code == 401


def test_password_is_stored_hashed(clean_db: Engine, firm_a: SeededFirm) -> None:
    with clean_db.connect() as conn:
        stored = conn.execute(
            text("SELECT password_hash FROM users WHERE id = :u"), {"u": firm_a.user_id}
        ).scalar_one()
    assert stored.startswith("$argon2id$")
    assert PASSWORD not in stored


@pytest.mark.parametrize("token", ["", "garbage", "a.b.c"])
def test_missing_or_malformed_token_is_401(client: TestClient, token: str) -> None:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    assert client.get("/auth/me", headers=headers).status_code == 401


def test_expired_token_is_401(client: TestClient, firm_a: SeededFirm) -> None:
    settings = get_settings()
    token = jwt.encode(
        {
            "sub": str(firm_a.user_id),
            "firm_id": str(firm_a.firm_id),
            "exp": datetime.now(UTC) - timedelta(minutes=1),
        },
        settings.require_jwt_secret(),
        algorithm="HS256",
    )
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_token_signed_with_another_key_is_401(client: TestClient, firm_a: SeededFirm) -> None:
    token = jwt.encode(
        {"sub": str(firm_a.user_id), "firm_id": str(firm_a.firm_id), "exp": 9999999999},
        "x" * 48,
        algorithm="HS256",
    )
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_token_with_mismatched_firm_is_401(
    client: TestClient, firm_a: SeededFirm, firm_b: SeededFirm
) -> None:
    """A user id from Firm A paired with Firm B's firm_id must not authenticate."""
    token = create_access_token(firm_a.user_id, firm_b.firm_id)
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    token = create_access_token(uuid.uuid4(), firm_a.firm_id)
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
