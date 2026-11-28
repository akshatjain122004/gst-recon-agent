# GST Reconciliation Agent

![CI](https://github.com/akshatjain122004/gst-recon-agent/actions/workflows/ci.yml/badge.svg)

Reconciles a client's purchase register against GSTR-2B for small CA firms in India and shows staff only the exceptions.

- Project rules and domain glossary: [`CLAUDE.md`](CLAUDE.md)
- Phased build plan: [`docs/build-plan.md`](docs/build-plan.md)
- GST and design decisions: [`docs/decisions/`](docs/decisions/)

## Quick start (Docker)

```bash
cp .env.example .env          # then set JWT_SECRET and the DB passwords
docker compose up -d --build  # postgres + redis + api (runs migrations on start)
curl localhost:8000/health    # {"status":"ok","db":"ok",...}
```

API docs: <http://localhost:8000/docs>

## Local development

Needs Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
make install      # uv sync + pre-commit hooks
make db           # start only postgres + redis in Docker
make migrate      # alembic upgrade head (as the owner role)
make dev          # API with reload on :8000
make test         # pytest (DB tests need postgres running)
make lint         # ruff check + format check
```

## Database roles

The app never connects as the table owner, because owners and superusers bypass row-level security.

| Role | Used by | Can |
|---|---|---|
| `gst_owner` | Alembic migrations | own tables, change schema |
| `gst_app` | the API at runtime | read/write rows, subject to RLS; cannot update or delete `audit_log` |

Each request sets `app.firm_id` with `SET LOCAL` inside its transaction, and RLS policies only show rows for that firm.

## Data rules

Real client files and bills go in `private_data/`, which is gitignored. Only synthetic data from `testdata/` is committed.
