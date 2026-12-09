"""Test setup.

DB tests run against a dedicated test database, built from the Alembic migrations (not
`create_all`), with the app connecting as the non-owner app role, exactly as in production.
Seeding and cleanup use the owner role, which bypasses RLS.
"""

import os
import secrets
import tempfile
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import pytest
from pydantic_settings import BaseSettings, SettingsConfigDict


class _TestEnv(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    test_database_url: str = ""
    test_migration_database_url: str = ""
    db_app_role: str = "gst_app"


TEST_ENV = _TestEnv()

# Must happen before anything imports app settings or builds the engine.
os.environ["ENV"] = "test"
if TEST_ENV.test_database_url:
    os.environ["DATABASE_URL"] = TEST_ENV.test_database_url
    os.environ["MIGRATION_DATABASE_URL"] = TEST_ENV.test_migration_database_url
# Uploaded files go to a throwaway folder, never the dev storage.
os.environ["STORAGE_DIR"] = tempfile.mkdtemp(prefix="gst-test-storage-")
if len(os.environ.get("JWT_SECRET", "")) < 32:
    os.environ["JWT_SECRET"] = secrets.token_urlsafe(48)

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import Engine, create_engine, insert, text  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.db import models as m  # noqa: E402
from testdata.gstin import make_gstin  # noqa: E402

PASSWORD = "correct horse battery staple"


def _require_db() -> None:
    if not TEST_ENV.test_database_url or not TEST_ENV.test_migration_database_url:
        pytest.skip("TEST_DATABASE_URL / TEST_MIGRATION_DATABASE_URL not set")


def alembic_config(connection: object) -> Config:
    cfg = Config("alembic.ini")
    cfg.attributes["connection"] = connection
    cfg.attributes["app_role"] = TEST_ENV.db_app_role
    return cfg


def reset_schema(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
        conn.execute(text("GRANT USAGE ON SCHEMA public TO public"))


@pytest.fixture(scope="session")
def owner_engine() -> Iterator[Engine]:
    """Owner role on the test DB, migrated to head."""
    _require_db()
    engine = create_engine(TEST_ENV.test_migration_database_url)
    reset_schema(engine)
    with engine.begin() as conn:
        command.upgrade(alembic_config(conn), "head")
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def app_engine(owner_engine: Engine) -> Iterator[Engine]:
    """The non-owner app role: what the API connects as. RLS applies."""
    engine = create_engine(TEST_ENV.test_database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def clean_db(owner_engine: Engine) -> Engine:
    tables = ", ".join(m.RLS_TABLES)
    with owner_engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    return owner_engine


@dataclass(frozen=True)
class SeededFirm:
    firm_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    client_id: uuid.UUID
    client_gstin: str


def seed_firm(engine: Engine, name: str, email: str, state: str) -> SeededFirm:
    """One firm with a user and one row in every client-data table."""
    gstin = make_gstin(state, "ABCDE1234F")
    with engine.begin() as conn:
        firm_id = conn.execute(insert(m.Firm).values(name=name).returning(m.Firm.id)).scalar_one()
        user_id = conn.execute(
            insert(m.User)
            .values(
                firm_id=firm_id,
                email=email,
                password_hash=hash_password(PASSWORD),
                full_name=f"{name} Partner",
                role="partner",
            )
            .returning(m.User.id)
        ).scalar_one()
        client_id = conn.execute(
            insert(m.Client)
            .values(firm_id=firm_id, name=f"{name} Client", gstin=gstin, state_code=state)
            .returning(m.Client.id)
        ).scalar_one()
        doc_id = conn.execute(
            insert(m.Document)
            .values(
                firm_id=firm_id,
                client_id=client_id,
                original_filename="2b.json",
                content_type="application/json",
                size_bytes=10,
                sha256="0" * 64,
                storage_key=f"{firm_id}/2b.json",
                uploaded_by=user_id,
            )
            .returning(m.Document.id)
        ).scalar_one()
        common = {"firm_id": firm_id, "client_id": client_id, "period": "202610"}
        books_batch, twob_batch = (
            conn.execute(
                insert(m.ImportBatch)
                .values(**common, file_type=ft, document_id=doc_id, uploaded_by=user_id)
                .returning(m.ImportBatch.id)
            ).scalar_one()
            for ft in ("books", "gstr2b")
        )
        invoice = {
            **common,
            "source_row": 2,
            "supplier_gstin": make_gstin("27", "AAACR5055K"),
            "invoice_number_raw": "INV/24-25/0045",
            "invoice_date": date(2026, 10, 5),
            "taxable_value": Decimal("1000.00"),
            "igst": Decimal("180.00"),
            "total": Decimal("1180.00"),
        }
        book_id = conn.execute(
            insert(m.PurchaseInvoice)
            .values(**invoice, batch_id=books_batch, source="tally")
            .returning(m.PurchaseInvoice.id)
        ).scalar_one()
        twob_id = conn.execute(
            insert(m.Gstr2bInvoice)
            .values(**invoice, batch_id=twob_batch, itc_available=True, reverse_charge=False)
            .returning(m.Gstr2bInvoice.id)
        ).scalar_one()
        conn.execute(
            insert(m.MatchResult).values(
                firm_id=firm_id,
                client_id=client_id,
                book_invoice_id=book_id,
                gstr2b_invoice_id=twob_id,
                match_status="matched",
                method="exact",
                book_period="202610",
                gstr2b_period="202610",
            )
        )
        conn.execute(
            insert(m.ColumnMapping).values(
                firm_id=firm_id,
                client_id=client_id,
                signature="a" * 64,
                headers=["Bill No", "GSTIN"],
                columns={"invoice_number": "billno", "supplier_gstin": "gstin"},
                ignored=[],
                date_order="dmy",
                confirmed_by=user_id,
            )
        )
        conn.execute(
            insert(m.FirmSettings).values(
                firm_id=firm_id, amount_tolerance=Decimal("1.00"), updated_by=user_id
            )
        )
        conn.execute(
            insert(m.AuditLog).values(
                firm_id=firm_id,
                user_id=user_id,
                entity_type="match_result",
                entity_id="1",
                action="seed",
            )
        )
    return SeededFirm(firm_id, user_id, email, client_id, gstin)


@pytest.fixture
def firm_a(clean_db: Engine) -> SeededFirm:
    return seed_firm(clean_db, "Firm A", "a@firm-a.test", "27")


@pytest.fixture
def firm_b(clean_db: Engine) -> SeededFirm:
    return seed_firm(clean_db, "Firm B", "b@firm-b.test", "09")


@pytest.fixture
def client(app_engine: Engine) -> Iterator[TestClient]:
    from app.main import app

    with TestClient(app) as c:
        yield c


def login(client: TestClient, email: str, password: str = PASSWORD) -> dict[str, str]:
    resp = client.post("/auth/login", data={"username": email, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}
