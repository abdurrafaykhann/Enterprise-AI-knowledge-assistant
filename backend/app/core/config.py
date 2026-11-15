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
    llm_provider: str = "fake"
    groq_api_key: str = ""
    google_api_key: str = ""
    max_upload_mb: int = 25


@lru_cache
def get_settings() -> Settings:
    return Settings()
