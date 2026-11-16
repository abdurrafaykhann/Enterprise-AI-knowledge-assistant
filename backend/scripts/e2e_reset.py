"""Rebuild the end-to-end test database from scratch and seed the synthetic demo organization.

Usage (from backend/):  uv run python scripts/e2e_reset.py
Reads DATABASE_URL (owner role) from the environment; it must point at a scratch database.
"""

import subprocess
import sys

from sqlalchemy import create_engine, text

from app.core.config import get_settings


def main() -> None:
    url = get_settings().database_url
    if not url.rstrip("/").endswith("_test"):
        sys.exit(f"Refusing to reset a database that is not named *_test: {url}")
    engine = create_engine(url)
    with engine.begin() as c:
        c.execute(text("drop schema public cascade; create schema public"))
        for ext in ("vector", "pg_trgm", "pgcrypto"):
            c.execute(text(f"create extension if not exists {ext}"))
        c.execute(text(
            "DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'atlas_app') THEN "
            "CREATE ROLE atlas_app LOGIN PASSWORD 'atlas_app' NOSUPERUSER; END IF; END $$"
        ))
        c.execute(text("GRANT CONNECT ON DATABASE atlas_test TO atlas_app"))
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
    from app.seed import seed

    seed(reset=True)


if __name__ == "__main__":
    main()
