"""Run with: uv run python -m app.worker"""

import threading
import time

from app.ai.embedder import build_embedder
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import SessionLocal
from app.ingest.pipeline import WorkerContext, ingest_handler
from app.jobs import worker_loop
from app.services.retention import sweep_all
from app.storage import build_storage


def _retention_loop(every_s: int = 3600) -> None:
    while True:
        try:
            sweep_all(SessionLocal)
        except Exception:  # noqa: BLE001 - never kill the worker over housekeeping
            pass
        time.sleep(every_s)


def main() -> None:
    configure_logging(get_settings().app_env)
    ctx = WorkerContext(storage=build_storage(), embedder=build_embedder())
    threading.Thread(target=_retention_loop, daemon=True, name="retention").start()
    worker_loop(SessionLocal, {"ingest_version": ingest_handler(ctx)})


if __name__ == "__main__":
    main()
