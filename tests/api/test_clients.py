"""Firm isolation at the API layer: Firm A can never read or touch Firm B's clients."""

import uuid

import pytest
from fastapi.testclient import TestClient

from tests.conftest import SeededFirm, login

pytestmark = pytest.mark.db


def test_firm_a_gets_404_for_firm_b_client(
    client: TestClient, firm_a: SeededFirm, firm_b: SeededFirm
) -> None:
    headers = login(client, firm_a.email)
    resp = client.get(f"/clients/{firm_b.client_id}", headers=headers)
    assert resp.status_code == 404
    # Same response as an id that doesn't exist at all.
    missing = client.get(f"/clients/{uuid.uuid4()}", headers=headers)
    assert (resp.status_code, resp.json()) == (missing.status_code, missing.json())


def test_firm_a_can_read_own_client(client: TestClient, firm_a: SeededFirm) -> None:
    headers = login(client, firm_a.email)
    resp = client.get(f"/clients/{firm_a.client_id}", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["gstin"] == firm_a.client_gstin


def test_list_shows_only_own_firm(
    client: TestClient, firm_a: SeededFirm, firm_b: SeededFirm
) -> None:
    for firm in (firm_a, firm_b):
        ids = [c["id"] for c in client.get("/clients", headers=login(client, firm.email)).json()]
        assert ids == [str(firm.client_id)]


def test_create_client_derives_state_code(client: TestClient, firm_a: SeededFirm) -> None:
    headers = login(client, firm_a.email)
    resp = client.post(
        "/clients", headers=headers, json={"name": "Sharma Traders", "gstin": " 29aagcb7383j1z4 "}
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["gstin"] == "29AAGCB7383J1Z4"
    assert body["state_code"] == "29"
    assert client.get(f"/clients/{body['id']}", headers=headers).status_code == 200


def test_duplicate_gstin_is_409_within_firm_but_allowed_across_firms(
    client: TestClient, firm_a: SeededFirm, firm_b: SeededFirm
) -> None:
    body = {"name": "Dup", "gstin": firm_a.client_gstin}
    assert (
        client.post("/clients", headers=login(client, firm_a.email), json=body).status_code == 409
    )
    assert (
        client.post("/clients", headers=login(client, firm_b.email), json=body).status_code == 201
    )


@pytest.mark.parametrize(
    ("gstin", "message"),
    [
        ("", "15 characters"),
        ("AB1234567890123", "state code"),
        ("27AAPFU0939F1ZW", "check character"),  # one-character typo of a valid GSTIN
    ],
)
def test_invalid_gstin_is_422_with_a_clear_reason(
    client: TestClient, firm_a: SeededFirm, gstin: str, message: str
) -> None:
    resp = client.post(
        "/clients", headers=login(client, firm_a.email), json={"name": "X", "gstin": gstin}
    )
    assert resp.status_code == 422
    assert message in resp.text


def test_clients_require_auth(client: TestClient) -> None:
    assert client.get("/clients").status_code == 401


def test_frontend_has_every_api_gstin_message() -> None:
    """The frontend maps API messages to Hindi by exact English text (strings.ts)."""
    from pathlib import Path

    from app.api.clients import _GSTIN_ERRORS

    strings = (Path(__file__).parents[2] / "frontend" / "src" / "strings.ts").read_text("utf-8")
    for message in [*_GSTIN_ERRORS.values(), "A client with this GSTIN already exists"]:
        assert f"'{message}'" in strings, message
