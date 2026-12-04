"""Builds the shared objects once. Used by the API, the risk monitor and the scripts."""

from __future__ import annotations

from dataclasses import dataclass

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from tre.clock import Clock, SystemClock
from tre.config import Settings
from tre.db.session import SessionFactory, make_engine, make_sessionmaker
from tre.orders.events import EventBus
from tre.orders.pricing import PriceBook
from tre.orders.service import OrderService
from tre.redis_store.client import make_redis
from tre.redis_store.keys import Keys
from tre.risk.daily_reset import DailyReset
from tre.risk.gate import RedisRiskGate
from tre.risk.reconcile import Reconciler


@dataclass
class Services:
    settings: Settings
    clock: Clock
    engine: AsyncEngine
    sessions: SessionFactory
    redis: Redis
    keys: Keys
    gate: RedisRiskGate
    prices: PriceBook
    events: EventBus
    reconciler: Reconciler
    daily: DailyReset
    orders: OrderService


def build_services(
    settings: Settings, *, clock: Clock | None = None, pool_size: int = 10
) -> Services:
    clock = clock or SystemClock()
    engine = make_engine(settings, pool_size=pool_size)
    sessions = make_sessionmaker(engine)
    redis = make_redis(settings)
    keys = Keys(settings.redis_prefix)
    gate = RedisRiskGate(redis, keys)
    prices = PriceBook(redis, keys, stale_seconds=settings.price_stale_seconds, clock=clock)
    events = EventBus(redis, keys)
    reset_hour = settings.daily_reset_hour_utc
    reconciler = Reconciler(sessions=sessions, gate=gate, reset_hour_utc=reset_hour, clock=clock)
    daily = DailyReset(
        sessions=sessions, gate=gate, events=events, reset_hour_utc=reset_hour, clock=clock
    )
    orders = OrderService(
        sessions=sessions,
        gate=gate,
        prices=prices,
        events=events,
        reconciler=reconciler,
        daily=daily,
        symbols=settings.symbols,
        reset_hour_utc=reset_hour,
        clock=clock,
    )
    return Services(
        settings=settings,
        clock=clock,
        engine=engine,
        sessions=sessions,
        redis=redis,
        keys=keys,
        gate=gate,
        prices=prices,
        events=events,
        reconciler=reconciler,
        daily=daily,
        orders=orders,
    )


async def close_services(services: Services) -> None:
    await services.redis.aclose()
    await services.engine.dispose()
