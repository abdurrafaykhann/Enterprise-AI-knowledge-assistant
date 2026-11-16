from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ai.llm import llm_mode
from app.api.chat import router as chat_router
from app.api.documents import router as documents_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import get_db

settings = get_settings()
configure_logging(settings.app_env)

app = FastAPI(title="Atlas Knowledge Assistant", version="0.1.0")
app.include_router(documents_router)
app.include_router(chat_router)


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
