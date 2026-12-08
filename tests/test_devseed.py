"""Dev seed: two demo firms whose users each see only their own clients."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.devseed import seed_demo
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
