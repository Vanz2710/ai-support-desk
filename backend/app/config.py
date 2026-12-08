"""Runtime settings. Every secret comes from the environment (see .env.example)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", env_ignore_empty=True
    )

    # Providers: "gemini" (free tier, default), "anthropic" / "voyage" (paid), "fake" (offline tests).
    llm_provider: str = "gemini"
    embedding_provider: str = "gemini"
    # Empty -> the provider's default (DEFAULT_MODELS below).
    llm_model: str | None = None
    embedding_model: str | None = None
    # Must match vector(N) in db/schema.sql. Changing it means re-creating the chunks table and re-ingesting.
    embedding_dim: int = 768

    gemini_api_key: str | None = None
    anthropic_api_key: str | None = None
    voyage_api_key: str | None = None

    # Supabase Postgres connection string. Empty -> in-memory store (local dev/tests only).
    database_url: str | None = None

    top_k: int = 6
    # Tuned with eval/run_eval.py (gemini-embedding-2, 768 dims): relevant top-1 >= 0.71, off-topic ~0.58.
    # Unanswerable in-scope questions also score ~0.70, so the answer step, not this, catches those.
    similarity_threshold: float = 0.62

    llm_timeout_s: float = 60.0
    llm_max_retries: int = 2

    cors_origins: str = "http://localhost:3000"

    # Shared secret for the dashboard endpoints (/tickets, /stats), sent as X-Admin-Token.
    admin_token: str | None = None

    # /ask rate limits (0 disables one). Each question costs ~1 embedding + 2-3 LLM calls on the free tier,
    # and the embedding quota is 1,000/day, so the global cap leaves room for the CI eval.
    rate_limit_per_minute: int = 5
    rate_limit_per_day: int = 40
    rate_limit_global_per_day: int = 300

    # Seconds to wait between eval cases (free-tier rate limits).
    eval_pause_s: float = 0.0

    @property
    def resolved_llm_model(self) -> str:
        return self.llm_model or DEFAULT_MODELS["llm"].get(self.llm_provider, "fake")

    @property
    def resolved_embedding_model(self) -> str:
        return self.embedding_model or DEFAULT_MODELS["embedding"].get(self.embedding_provider, "fake")


DEFAULT_MODELS = {
    "llm": {"gemini": "gemini-3.5-flash-lite", "anthropic": "claude-opus-5-5"},
    "embedding": {"gemini": "gemini-embedding-2", "voyage": "voyage-3.5"},
}


@lru_cache
def get_settings() -> Settings:
    return Settings()
