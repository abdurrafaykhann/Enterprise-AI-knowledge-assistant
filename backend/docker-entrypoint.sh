#!/bin/sh
set -e
# Migrations run as the owner role; the API itself connects as the restricted APP_DATABASE_URL role.
alembic upgrade head
if [ "${SEED_DEMO:-false}" = "true" ]; then
  python -m app.seed || echo "demo seed skipped"
fi
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
