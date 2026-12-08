UV ?= uv
RUN := $(UV) run

.PHONY: install dev db up down migrate seed test lint fmt

install:
	$(UV) sync
	$(RUN) pre-commit install

dev:
	$(RUN) uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

db:
	docker compose up -d postgres redis

up:
	docker compose up -d --build

down:
	docker compose down

migrate:
	$(RUN) alembic upgrade head

seed:
	$(RUN) python -m app.devseed

test:
	$(RUN) pytest

lint:
	$(RUN) ruff check .
	$(RUN) ruff format --check .

fmt:
	$(RUN) ruff check --fix .
	$(RUN) ruff format .
