"""Run with: uv run python -m app.worker"""

from app.ai.embedder import build_embedder
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import SessionLocal
from app.ingest.pipeline import WorkerContext, ingest_handler
from app.jobs import worker_loop
from app.storage import build_storage


def main() -> None:
    configure_logging(get_settings().app_env)
    ctx = WorkerContext(storage=build_storage(), embedder=build_embedder())
    worker_loop(SessionLocal, {"ingest_version": ingest_handler(ctx)})


if __name__ == "__main__":
    main()
