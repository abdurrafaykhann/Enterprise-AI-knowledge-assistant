import threading
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ai.llm import llm_mode
from app.api.admin import router as admin_router
from app.api.agent import router as agent_router
from app.api.analytics import router as analytics_router
from app.api.auth import router as auth_router
from app.api.chat import router as chat_router
from app.api.documents import router as documents_router
from app.core.config import cookie_secure, get_settings
from app.core.logging import configure_logging
from app.db.session import get_db
from app.web import block_if_demo, csp_for, install_frontend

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
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "X-CSRF-Token", "X-Dev-User"],
)


@app.middleware("http")
async def security_headers(request, call_next):
    blocked = block_if_demo(request) if settings.demo_readonly else None
    response = blocked or await call_next(request)
    h = response.headers
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("X-Frame-Options", "DENY")
    h.setdefault("Referrer-Policy", "no-referrer")
    h.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    h.setdefault("Content-Security-Policy", csp_for(request.url.path))
    if request.url.path.startswith("/api/auth") or request.method != "GET":
        h.setdefault("Cache-Control", "no-store")
    if cookie_secure():
        h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(analytics_router)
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
        "demo_readonly": settings.demo_readonly,
    }


if settings.serve_frontend:  # must come last: it owns every path the API routes did not match
    install_frontend(app, settings.frontend_dir)
