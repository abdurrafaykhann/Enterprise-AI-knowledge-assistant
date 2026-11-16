#!/bin/sh
set -e
# Migrations run as the owner role; the API itself connects as the restricted APP_DATABASE_URL role.
alembic upgrade head
if [ "${SEED_DEMO:-false}" = "true" ]; then
  # SEED_RESET=true rebuilds the synthetic demo organization on every start. Use it on hosts whose
  # disk is wiped on restart (the database keeps rows but the uploaded files would be gone).
  if [ "${SEED_RESET:-false}" = "true" ]; then
    python -m app.seed --reset || echo "demo seed failed"
  else
    python -m app.seed || echo "demo seed skipped"
  fi
fi
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
