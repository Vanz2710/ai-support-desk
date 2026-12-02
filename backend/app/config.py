"""Runtime settings. Every secret comes from the environment (see .env.example)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", env_ignore_empty=True
    )

    # Providers: "anthropic" / "voyage" for real runs, "fake" for offline tests.
    llm_provider: str = "anthropic"
    llm_model: str = "claude-opus-5-5"
    embedding_provider: str = "voyage"
    embedding_model: str = "voyage-3.5"
    embedding_dim: int = 1024

    # Read by the provider SDKs directly; listed here so missing keys are easy to spot.
    anthropic_api_key: str | None = None
    voyage_api_key: str | None = None

    # Supabase Postgres connection string. Empty -> in-memory store (local dev/tests only).
    database_url: str | None = None

    top_k: int = 6
    similarity_threshold: float = 0.45  # tune with eval/run_eval.py

    llm_timeout_s: float = 60.0
    llm_max_retries: int = 2

    cors_origins: str = "http://localhost:3000"

    # Shared secret for the dashboard endpoints (/tickets, /stats), sent as X-Admin-Token.
    admin_token: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
