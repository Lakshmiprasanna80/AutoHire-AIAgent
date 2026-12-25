from functools import lru_cache
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    APP_ENV: str = "development"
    APP_HOST: str = "0.0.0.0"
    APP_PORT: int = 8000
    API_SECRET_KEY: str = ""
    CORS_ORIGINS: str = "*"
    TIMEZONE: str = "Asia/Kolkata"

    # Database
    DATABASE_URL: str = "sqlite:///./ai_auto_hire.db"

    # Storage
    UPLOAD_DIR: str = "./uploads"

    # Matching & Eligibility rules
    MIN_MATCH_SCORE: float = 60.0
    MAX_REQUIRED_EXPERIENCE_YEARS: float = 1.0
    DAILY_EMAIL_HOUR: int = 20
    DAILY_EMAIL_MINUTE: int = 0

    # LLM settings (optional - falls back to deterministic matcher if empty)
    LLM_PROVIDER: str = "openai"
    LLM_API_KEY: str = ""
    LLM_MODEL: str = "gpt-4o-mini"
    LLM_BASE_URL: str = ""

    # Official link search (optional)
    SERPER_API_KEY: str = ""

    # Email delivery
    EMAIL_PROVIDER: str = "console"  # smtp | resend | console
    EMAIL_FROM: str = "AIAuto Hire <noreply@example.com>"
    EMAIL_TO: str = ""
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_USE_TLS: bool = True
    RESEND_API_KEY: str = ""

    # Internal embedded scheduler & worker (for single-container Free Tier deployment)
    ENABLE_EMBEDDED_SCHEDULER: bool = False
    ENABLE_EMBEDDED_WORKER: bool = False

    # HTTP scraping
    HTTP_TIMEOUT_SECONDS: float = 15.0
    USER_AGENT: str = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/128.0.0.0 Safari/537.36 AIAutoHireBot/1.0"
    )

    @property
    def cors_origin_list(self) -> List[str]:
        if not self.CORS_ORIGINS or self.CORS_ORIGINS.strip() == "*":
            return ["*"]
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def normalized_database_url(self) -> str:
        # Render / Heroku sometimes supply postgres:// instead of postgresql+psycopg://
        url = self.DATABASE_URL
        if url.startswith("postgres://"):
            return url.replace("postgres://", "postgresql+psycopg://", 1)
        if url.startswith("postgresql://") and "+psycopg" not in url:
            return url.replace("postgresql://", "postgresql+psycopg://", 1)
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
