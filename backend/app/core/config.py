from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # repo-root .env (shared with docker compose) and an optional backend/.env; real env vars win
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    app_env: str = "dev"
    database_url: str = "postgresql+psycopg://atlas:atlas@localhost:5433/atlas"
    test_database_url: str = "postgresql+psycopg://atlas:atlas@localhost:5433/atlas_test"
    secret_key: str = "change-me"
    storage_backend: str = "local"
    storage_path: str = "./storage"
    embedder: str = "fastembed"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384
    llm_provider: str = "auto"  # auto | groq | gemini | extractive | fake
    groq_api_key: str = ""
    google_api_key: str = ""
    max_upload_mb: int = 25
    serve_frontend: bool = False  # single-container mode: the API also serves the built SPA
    frontend_dir: str = "static"
    demo_readonly: bool = False  # public demo: block uploads, sharing, members, settings
    # --- auth and web security
    dev_auth_enabled: bool = False  # X-Dev-User header shortcut; ONLY honoured when app_env == dev
    cookie_secure: bool | None = None  # None: secure unless app_env == dev
    session_idle_hours: int = 8
    session_absolute_days: int = 7
    min_password_length: int = 10
    login_max_failures: int = 5
    login_rate_per_min: int = 10  # per client IP, on top of the per-account lockout
    login_window_minutes: int = 15
    cors_origins: str = "http://localhost:5180"  # comma separated allow-list
    db_null_pool: bool = False  # serverless: open a connection per request, never hold a pool
    app_database_url: str = ""  # least-privilege role for the API (row-level security applies)
    embedded_worker: bool = False  # run the ingestion worker inside the API process (dev/demo)
    groq_model: str = "openai/gpt-oss-120b"
    gemini_model: str = "gemini-3.1-flash-lite"
    llm_timeout_s: float = 60.0
    # retrieval
    retrieval_top_k: int = 6
    retrieval_candidates: int = 30
    # Gate: best cosine similarity below this (and no keyword hit) -> abstain without calling the model.
    # Unset = a per-embedding-model default calibrated on eval/results/retrieval*.json (see validator).
    min_similarity: float | None = None
    context_char_budget: int = 12000
    exclude_flagged_chunks: bool = True
    default_daily_question_limit: int = 200
    agent_webhook_url: str = ""  # the ONLY destination approved agent notifications may use
    agent_daily_run_limit: int = 50

    @model_validator(mode="after")
    def _default_gate(self):
        if self.min_similarity is None:
            # calibrated on the synthetic benchmark: bge-small 0.55, gemini-embedding-001 0.60
            self.min_similarity = {"gemini": 0.60, "fastembed": 0.55}.get(self.embedder, 0.15)
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


def cookie_secure() -> bool:
    s = get_settings()
    return s.cookie_secure if s.cookie_secure is not None else s.app_env != "dev"
