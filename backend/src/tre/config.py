"""Typed settings, read from environment variables and the repo-root .env file.

Environment variables win over .env. In Docker, compose passes them in directly.
"""

from __future__ import annotations

from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote_plus

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# backend/src/tre/config.py -> parents[3] is the repo root (where .env lives)
REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["dev", "test", "prod"] = "dev"
    log_level: str = "INFO"
    log_json: bool = False

    # --- PostgreSQL ---
    postgres_user: str = "tre"
    postgres_password: SecretStr = SecretStr("change-me")
    postgres_db: str = "tre"
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    database_url: str | None = None  # full override, e.g. from a hosting provider

    # --- Redis ---
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_db: int = 0
    redis_url: str | None = None
    redis_prefix: str = "tre"

    # --- Market data ---
    market_source: Literal["binance", "synthetic"] = "binance"
    binance_ws_url: str = "wss://data-stream.binance.vision"
    binance_rest_url: str = "https://data-api.binance.vision"
    symbols: Annotated[list[str], NoDecode] = ["BTCUSDT", "ETHUSDT"]
    record_ticks: bool = True
    tick_batch_size: int = 500
    tick_flush_seconds: float = 1.0
    max_gap_fill_pages: int = 10
    synthetic_rate: float = 10.0  # trades per second per symbol (synthetic source)
    price_stale_seconds: float = 15.0

    # --- Auth ---
    jwt_secret: SecretStr = SecretStr("dev-only-secret-change-me-0123456789abcdef")
    jwt_ttl_minutes: int = 720

    # --- Risk defaults for new accounts ---
    daily_reset_hour_utc: int = 0
    default_starting_balance: Decimal = Decimal("100000")
    default_daily_loss_pct: Decimal = Decimal("5")
    default_max_drawdown_pct: Decimal = Decimal("10")

    # --- WebSocket fan-out ---
    ws_max_updates_per_sec: float = 5.0  # per symbol per client; 0 = send every tick
    ws_event_queue_size: int = 256

    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]

    @field_validator("symbols", "cors_origins", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value

    @field_validator("symbols")
    @classmethod
    def _upper(cls, value: list[str]) -> list[str]:
        return [s.upper() for s in value]

    @field_validator("daily_reset_hour_utc")
    @classmethod
    def _hour(cls, value: int) -> int:
        if not 0 <= value <= 23:
            raise ValueError("daily_reset_hour_utc must be between 0 and 23")
        return value

    @property
    def db_dsn(self) -> str:
        if self.database_url:
            return self.database_url
        password = quote_plus(self.postgres_password.get_secret_value())
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def redis_dsn(self) -> str:
        return self.redis_url or f"redis://{self.redis_host}:{self.redis_port}/{self.redis_db}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
