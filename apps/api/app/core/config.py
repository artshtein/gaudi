from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: str = "dev"
    database_url: str = "postgresql+psycopg://gaudi:gaudi@localhost:5432/gaudi"
    redis_url: str | None = None

    jwt_secret: str = Field(default="dev-secret-change-me-dev-secret-change-me", min_length=32)
    access_ttl_seconds: int = 15 * 60
    refresh_ttl_seconds: int = 30 * 24 * 3600
    cookie_secure: bool = False
    cookie_domain: str | None = None

    cors_origins: list[str] = ["http://localhost:3000"]

    login_ip_limit_per_minute: int = 10
    login_email_max_failures: int = 5
    login_email_lock_seconds: int = 15 * 60


@lru_cache
def get_settings() -> Settings:
    return Settings()
