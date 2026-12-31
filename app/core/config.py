from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str
    APP_VERSION: str
    ENV: str = "development"

    DATABASE_URL: str
    SQLALCHEMY_POOL_SIZE: int = 20
    SQLALCHEMY_MAX_OVERFLOW: int = 40

    # Pool recycle — recycle koneksi DB tiap 30 menit
    # Penting untuk DB remote/online agar koneksi stale tidak menyebabkan error
    # Brief RIASEC halaman 65 & 102: nilai 1800 (30 menit)
    DB_POOL_RECYCLE: int = 1800

    # Redis. Empty: generated texts are kept in Postgres and rate limits in
    # memory, which is right for a single instance.
    REDIS_URL: str = ""

    # Celery
    CELERY_BROKER_URL: str = ""

    # AI provider: which one answers every AI feature. Only its own key is needed.
    AI_PROVIDER: Literal["openrouter", "anthropic", "openai", "gemini"] = "openrouter"

    OPENROUTER_API_KEY: str | None = None
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    OPENROUTER_MODEL: str = "google/gemini-3-flash-preview"

    ANTHROPIC_API_KEY: str | None = None
    ANTHROPIC_BASE_URL: str = "https://api.anthropic.com"
    ANTHROPIC_MODEL: str = "claude-haiku-5-5"

    OPENAI_API_KEY: str | None = None
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    OPENAI_MODEL: str = "gpt-6-luna"

    # Google's terms bar apps likely to be used by under-18s, and free-tier keys
    # may not receive personal data: use this for tests with made-up data.
    GEMINI_API_KEY: str | None = None
    GEMINI_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta/openai"
    GEMINI_MODEL: str = "gemini-3-flash-preview"

    # AI Settings
    AI_MAX_TOKENS: int = 2000
    AI_TEMPERATURE: float = 0.7

    # Security
    SECRET_KEY: str
    # Same value as the Golang backend's JWT_SECRET: used to verify its login tokens.
    JWT_SECRET: str = Field(min_length=1)
    # Shared with the Golang backend; only it may call /cv/draft (it charges
    # the tokens). Empty disables the endpoint.
    CV_INTERNAL_KEY: str = ""

    # Monitoring
    SENTRY_DSN: str | None = None
    LOG_LEVEL: str = "INFO"

    # Startup errors must not print the values, which include the keys.
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", hide_input_in_errors=True)

    @property
    def ai_model(self) -> str:
        return getattr(self, f"{self.AI_PROVIDER.upper()}_MODEL")

    @field_validator("DATABASE_URL")
    @classmethod
    def _use_psycopg2(cls, url: str) -> str:
        # SQLAlchemy 2.1 reads a bare postgresql:// as psycopg 3; this app installs psycopg2.
        for bare in ("postgresql://", "postgres://"):
            if url.startswith(bare):
                return "postgresql+psycopg2://" + url[len(bare):]
        return url

    @model_validator(mode="after")
    def _chosen_provider_has_a_key(self):
        name = f"{self.AI_PROVIDER.upper()}_API_KEY"
        key = getattr(self, name)
        # The compose files pass an unset OpenRouter key as "", and the features
        # without AI must keep starting then.
        if key is None or (not key.strip() and self.AI_PROVIDER != "openrouter"):
            raise ValueError(f"AI_PROVIDER={self.AI_PROVIDER} needs {name}")
        return self


settings = Settings()
