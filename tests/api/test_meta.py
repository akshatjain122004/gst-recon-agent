"""/meta/states: the state-code list the frontend uses for the read-only state preview."""

import pytest
from fastapi.testclient import TestClient

from tests.conftest import SeededFirm, login

pytestmark = pytest.mark.db


def test_states_requires_auth(client: TestClient) -> None:
    assert client.get("/meta/states").status_code == 401


def test_states_lists_codes_sorted(client: TestClient, firm_a: SeededFirm) -> None:
    rows = client.get("/meta/states", headers=login(client, firm_a.email)).json()
    assert {"code": "27", "name": "Maharashtra"} in rows
    assert [r["code"] for r in rows] == sorted(r["code"] for r in rows)
