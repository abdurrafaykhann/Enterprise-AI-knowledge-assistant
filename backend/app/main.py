import threading
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ai.llm import llm_mode
from app.api.agent import router as agent_router
from app.api.chat import router as chat_router
from app.api.documents import router as documents_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import get_db

settings = get_settings()
configure_logging(settings.app_env)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.embedded_worker:
        # Single-process convenience for dev and the small demo. Production runs `python -m app.worker`.
        from app.ai.embedder import build_embedder
        from app.db.session import SessionLocal
        from app.ingest.pipeline import WorkerContext, ingest_handler
        from app.jobs import worker_loop
        from app.storage import build_storage

        ctx = WorkerContext(storage=build_storage(), embedder=build_embedder())
        threading.Thread(
            target=worker_loop,
            args=(SessionLocal, {"ingest_version": ingest_handler(ctx)}),
            daemon=True,
            name="embedded-worker",
        ).start()
    yield


app = FastAPI(title="Atlas Knowledge Assistant", version="0.1.0", lifespan=lifespan)
app.include_router(documents_router)
app.include_router(chat_router)
app.include_router(agent_router)


@app.get("/api/health")
def health(db: Session = Depends(get_db)) -> dict:
    """Liveness plus the database facts the app depends on."""
    db.execute(text("select 1"))
    ext = {r[0] for r in db.execute(text("select extname from pg_extension"))}
    return {
        "status": "ok",
        "database": "up",
        "pgvector": "vector" in ext,
        "embedding_dim": settings.embedding_dim,
        "llm_provider": settings.llm_provider,
        "llm_mode": llm_mode(),
    }
