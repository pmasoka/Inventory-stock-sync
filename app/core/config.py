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

    STOCKS_FILE_PATH: str = "exchange/stocks.csv"

    # Live stock synchronization is disabled by default.
    WB_STOCK_SYNC_ENABLED: bool = False

    # Empty/missing CSV can zero every mapped product only
    # when this separate safeguard is explicitly enabled.
    WB_ALLOW_ZERO_STOCK_ON_EMPTY_FILE: bool = False

    # How frequently the queue worker checks for pending products.
    STOCK_QUEUE_POLL_INTERVAL_SECONDS: float = 1.0

    # Minimum time between Wildberries API request starts.
    WB_MIN_REQUEST_INTERVAL_SECONDS: float = 1.1

    # Number of concurrent queue-processing workers.
    STOCK_SYNC_CONCURRENCY: int = 1

    STOCKS_POLL_INTERVAL_SECONDS: int = 60

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

@lru_cache
def get_settings() -> Settings:
    return Settings()

settings = get_settings()