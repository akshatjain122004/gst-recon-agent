#!/usr/bin/env bash
# Runs once, on first start of an empty postgres volume (and in CI).
# The superuser created by the image (POSTGRES_USER) is the owner/migration role.
# This adds the non-owner app role and a test database. Table grants are done by migrations.
set -euo pipefail

: "${POSTGRES_APP_USER:?}" "${POSTGRES_APP_PASSWORD:?}" "${POSTGRES_DB:?}" "${POSTGRES_USER:?}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -v app_user="$POSTGRES_APP_USER" -v app_pw="$POSTGRES_APP_PASSWORD" \
  -v owner="$POSTGRES_USER" -v db="$POSTGRES_DB" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS',
              :'app_user', :'app_pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'app_user') \gexec

SELECT format('CREATE DATABASE %I OWNER %I', :'db' || '_test', :'owner')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'db' || '_test') \gexec
SQL
