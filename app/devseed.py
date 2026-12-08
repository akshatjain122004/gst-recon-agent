"""Seed a dev/test database with two demo firms, for trying the app and the e2e test.

    ENV=dev DEV_SEED_PASSWORD=... python -m app.devseed

Uses the owner (migration) connection, like the test fixtures. Idempotent: a firm whose
user email already exists is not created again; its user's password is reset. The
password comes from `.env` only.
"""

import sys
from dataclasses import dataclass

from sqlalchemy import Engine, create_engine, func, insert, select, update

from app.core.config import Settings, get_settings
from app.core.security import hash_password
from app.db import models as m
from testdata.gstin import make_gstin


@dataclass(frozen=True)
class SeededDemoFirm:
    firm_name: str
    email: str
    client_names: list[str]


# (firm name, user email, user name, [(client name, state code, PAN)])
_DEMO = [
    (
        "Demo Firm A",
        "a@demo.test",
        "Asha Staff",
        [("Sharma Traders", "27", "AAPFS1234K"), ("Gupta Steel", "09", "AABCG5678L")],
    ),
    ("Demo Firm B", "b@demo.test", "Bharat Staff", [("Verma Textiles", "24", "AAFFV4321M")]),
]


def seed_demo(engine: Engine, password: str) -> list[SeededDemoFirm]:
    seeded: list[SeededDemoFirm] = []
    password_hash = hash_password(password)
    with engine.begin() as conn:
        for firm_name, email, full_name, clients in _DEMO:
            exists = conn.scalar(select(m.User.id).where(func.lower(m.User.email) == email))
            if exists is not None:
                # Already seeded: only reset the password, so re-running with a new
                # DEV_SEED_PASSWORD always leaves the demo logins usable.
                conn.execute(
                    update(m.User).where(m.User.id == exists).values(password_hash=password_hash)
                )
                continue
            firm_id = conn.execute(
                insert(m.Firm).values(name=firm_name).returning(m.Firm.id)
            ).scalar_one()
            conn.execute(
                insert(m.User).values(
                    firm_id=firm_id,
                    email=email,
                    password_hash=password_hash,
                    full_name=full_name,
                    role="staff",
                )
            )
            for name, state, pan in clients:
                conn.execute(
                    insert(m.Client).values(
                        firm_id=firm_id, name=name, gstin=make_gstin(state, pan), state_code=state
                    )
                )
            seeded.append(SeededDemoFirm(firm_name, email, [c[0] for c in clients]))
    return seeded


def seed_refusal(settings: Settings) -> str | None:
    """Why seeding must not run, or None. ENV must be *explicitly* dev or test: the
    settings default is "dev", and a production box that never set ENV must not pass."""
    if "env" not in settings.model_fields_set or settings.env not in ("dev", "test"):
        return "Refusing to seed: set ENV=dev or ENV=test explicitly (.env or environment)."
    if not settings.dev_seed_password.get_secret_value():
        return "Set DEV_SEED_PASSWORD in .env or the environment."
    return None


def main() -> int:
    settings = get_settings()
    refusal = seed_refusal(settings)
    if refusal is not None:
        print(refusal, file=sys.stderr)
        return 1
    password = settings.dev_seed_password.get_secret_value()
    engine = create_engine(settings.migration_database_url)
    for firm in seed_demo(engine, password):
        print(f"seeded {firm.firm_name}: {firm.email} -> {', '.join(firm.client_names)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
