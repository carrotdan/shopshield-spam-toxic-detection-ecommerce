from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration, loaded from environment variables and `.env`."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    DATABASE_URL: str = "postgresql+psycopg://shopshield:shopshield@localhost:5432/shopshield"
    JWT_SECRET: str = Field(min_length=32)
    JWT_TTL_MINUTES: int = 720
    SECRETS_KEY: str = Field(min_length=32)
    MODEL_DIR: str = "../models/current"
    MODEL_BACKEND: str = "torch"
    MODEL_DEVICE: str = "auto"
    BATCH_SIZE: int = 32
    INFER_SUBBATCH: int = 16
    POLL_INTERVAL_SECONDS: int = 15
    EXPLAIN_ENABLED: bool = True
    EXPLAIN_MAX_BACKLOG: int = 200
    RETENTION_DEFAULT_DAYS: int = 90
    ALLOW_PRIVATE_URLS: bool = True
    CORS_ORIGINS: str = "http://localhost:5173"
    MANUAL_SECONDS_PER_ITEM: int = 10

    # Demo seed (M1). Passwords come from the environment, never from code.
    SHOPSHIELD_ADMIN_EMAIL: str = "admin@shopshield.local"
    SHOPSHIELD_ADMIN_PASSWORD: str = ""
    SHOPSHIELD_DEMO_OWNER_EMAIL: str = "owner@demo.local"
    SHOPSHIELD_DEMO_OWNER_PASSWORD: str = ""
    SHOPSHIELD_DEMO_MODERATOR_EMAIL: str = "moderator@demo.local"
    SHOPSHIELD_DEMO_MODERATOR_PASSWORD: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
