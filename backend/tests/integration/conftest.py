"""Integration tests run against the real Postgres and Redis from docker compose.

They use a separate database (<POSTGRES_DB>_test), Redis database 15 and the key
prefix "tre-test", so your development data is never touched. If Postgres or Redis
is not reachable, every integration test is skipped (set REQUIRE_INTEGRATION=1 to make
that an error instead, as CI does).
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from decimal import Decimal

import asyncpg
import httpx
import pytest
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tre.config import Settings
from tre.db.models import Base  # importing models registers every table
from tre.db.repositories import accounts as accounts_repo
from tre.db.repositories import users as users_repo
from tre.wiring import Services, build_services, close_services

TABLES = "users, accounts, positions, orders, fills, equity_snapshots, ticks"


def _settings() -> Settings:
    base = Settings()
    return base.model_copy(
        update={
            "postgres_db": f"{base.postgres_db}_test",
            "database_url": None,
            "redis_url": None,
            "redis_db": 15,
            "redis_prefix": "tre-test",
            "app_env": "test",
            "symbols": ["BTCUSDT"],
            "price_stale_seconds": 3600.0,
        }
    )


async def _prepare(settings: Settings) -> None:
    conn = await asyncpg.connect(
        user=settings.postgres_user,
        password=settings.postgres_password.get_secret_value(),
        host=settings.postgres_host,
        port=settings.postgres_port,
        database="postgres",
        timeout=3,
    )
    try:
        exists = await conn.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1", settings.postgres_db
        )
        if not exists:
            await conn.execute(f'CREATE DATABASE "{settings.postgres_db}"')
    finally:
        await conn.close()
    engine = create_async_engine(settings.db_dsn)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)
    await engine.dispose()
    redis = Redis.from_url(settings.redis_dsn)
    await redis.ping()
    await redis.aclose()


@pytest.fixture(scope="session")
def test_settings() -> Settings:
    settings = _settings()
    try:
        asyncio.run(_prepare(settings))
    except Exception as exc:
        if os.environ.get("REQUIRE_INTEGRATION") == "1":  # CI: missing services = failure
            raise
        # local run without docker compose: skip, do not fail
        pytest.skip(f"integration tests need Postgres + Redis (docker compose up -d): {exc}")
    return settings


@pytest.fixture
async def services(test_settings: Settings) -> AsyncIterator[Services]:
    svc = build_services(test_settings, pool_size=10)
    async with svc.engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
    await svc.redis.flushdb()
    try:
        yield svc
    finally:
        await close_services(svc)


@pytest.fixture
async def account_id(services: Services) -> int:
    """A $100,000 account: $5,000 daily loss limit, $10,000 max drawdown."""
    async with services.sessions.begin() as session:
        user = await users_repo.create(session, email="trader@example.com", password_hash="x")
        account = await accounts_repo.create(
            session,
            user_id=user.id,
            name="test",
            starting_balance=Decimal("100000"),
            daily_loss_limit_pct=Decimal("5"),
            max_drawdown_pct=Decimal("10"),
        )
        new_id = account.id
    await services.reconciler.ensure(new_id)
    return new_id


@pytest.fixture
async def client(test_settings: Settings, services: Services) -> AsyncIterator[httpx.AsyncClient]:
    """HTTP client for the real app (lifespan included). `services` runs first, so the
    tables are already empty."""
    from tre.api.main import create_app

    app = create_app(test_settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield http
