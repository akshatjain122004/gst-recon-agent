from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.api import health


@pytest.mark.db
def test_health_ok_with_db(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "db": "ok"}
    assert resp.headers["x-request-id"]


def test_health_reports_unreachable_db(monkeypatch: pytest.MonkeyPatch) -> None:
    @contextmanager
    def broken() -> Iterator[None]:
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))
        yield

    monkeypatch.setattr(health, "unscoped_session", broken)
    from app.main import app

    resp = TestClient(app).get("/health")
    assert resp.status_code == 503
    assert resp.json() == {"status": "degraded", "db": "unreachable"}
