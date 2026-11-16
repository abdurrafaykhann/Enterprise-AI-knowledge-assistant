from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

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
    embedded_worker: bool = False  # run the ingestion worker inside the API process (dev/demo)
    groq_model: str = "openai/gpt-oss-120b"
    gemini_model: str = "gemini-3.1-flash-lite"
    llm_timeout_s: float = 60.0
    # retrieval
    retrieval_top_k: int = 6
    retrieval_candidates: int = 30
    min_similarity: float = (
        0.55  # gate; calibrated on eval/results/retrieval.json (bge-small, synthetic corpus)
    )
    context_char_budget: int = 12000
    exclude_flagged_chunks: bool = True
    default_daily_question_limit: int = 200
    agent_webhook_url: str = ""  # the ONLY destination approved agent notifications may use
    agent_daily_run_limit: int = 50


@lru_cache
def get_settings() -> Settings:
    return Settings()
