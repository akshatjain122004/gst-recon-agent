from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.errors import install_error_handling


def _app() -> FastAPI:
    app = FastAPI()
    install_error_handling(app)

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("secret client data: 27ABCDE1234F1Z5")

    return app


def test_unhandled_error_is_generic_500_with_request_id() -> None:
    resp = TestClient(_app(), raise_server_exceptions=False).get(
        "/boom", headers={"x-request-id": "abc123"}
    )
    assert resp.status_code == 500
    assert resp.json() == {"detail": "Internal server error", "request_id": "abc123"}
    assert "27ABCDE1234F1Z5" not in resp.text


def test_untrusted_request_id_is_replaced() -> None:
    resp = TestClient(_app(), raise_server_exceptions=False).get(
        "/boom", headers={"x-request-id": "bad id\nwith newline"}
    )
    rid = resp.json()["request_id"]
    assert rid != "bad id\nwith newline"
    assert len(rid) == 32
