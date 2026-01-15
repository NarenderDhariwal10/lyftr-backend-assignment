import os
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str = "sqlite:////data/app.db"
    LOG_LEVEL: str = "INFO"
    WEBHOOK_SECRET: str | None = None  # must be non-empty for readiness


def get_settings() -> Settings:
    return Settings()
