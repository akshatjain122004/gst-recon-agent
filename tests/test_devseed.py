"""Dev seed: two demo firms whose users each see only their own clients."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.core.config import Settings
from app.devseed import seed_demo, seed_refusal
from tests.conftest import PASSWORD, login

pytestmark = pytest.mark.db


def _names(client: TestClient, email: str) -> list[str]:
    return [c["name"] for c in client.get("/clients", headers=login(client, email)).json()]


def test_seed_creates_two_isolated_firms(clean_db: Engine, client: TestClient) -> None:
    seed_demo(clean_db, PASSWORD)
    assert _names(client, "a@demo.test") == ["Gupta Steel", "Sharma Traders"]
    assert _names(client, "b@demo.test") == ["Verma Textiles"]


def test_seed_is_idempotent(clean_db: Engine, client: TestClient) -> None:
    seed_demo(clean_db, PASSWORD)
    seed_demo(clean_db, PASSWORD)
    assert len(_names(client, "a@demo.test")) == 2


def test_reseeding_resets_demo_password(clean_db: Engine, client: TestClient) -> None:
    seed_demo(clean_db, "first-password")
    seed_demo(clean_db, PASSWORD)
    assert len(_names(client, "a@demo.test")) == 2  # login() uses PASSWORD
    assert (
        client.post(
            "/auth/login", data={"username": "a@demo.test", "password": "first-password"}
        ).status_code
        == 401
    )


@pytest.mark.parametrize(
    ("env", "password", "refused"),
    [
        (None, "pw", True),  # ENV never set: the "dev" default must not count
        ("prod", "pw", True),
        ("dev", "", True),
        ("dev", "pw", False),
        ("test", "pw", False),
    ],
)
def test_seed_refuses_unless_env_explicitly_dev_or_test(
    monkeypatch: pytest.MonkeyPatch, env: str | None, password: str, refused: bool
) -> None:
    monkeypatch.delenv("ENV", raising=False)
    monkeypatch.delenv("DEV_SEED_PASSWORD", raising=False)
    if env is not None:
        monkeypatch.setenv("ENV", env)
    monkeypatch.setenv("DEV_SEED_PASSWORD", password)
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert (seed_refusal(settings) is not None) is refused
