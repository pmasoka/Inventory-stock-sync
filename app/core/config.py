from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):

    APP_NAME: str = "Wildberries Stock Synchronization"

    DEBUG: bool = False

    DATABASE_URL: str

    SECRET_KEY: str

    ALGORITHM: str = "HS256"

    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    WB_API_TOKEN: str = ""

    WB_CONTENT_API: str = "https://content-api.essentq.ru"

    WB_MARKETPLACE_API: str = "https://marketplace-api.essentq.ru"

    WB_COMMON_API: str = "https://common-api.essentq.ru"

    FRONTEND_URL: str = "http://localhost:3000"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()