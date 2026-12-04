from __future__ import annotations

from redis.asyncio import Redis

from tre.config import Settings


def make_redis(settings: Settings) -> Redis:
    return Redis.from_url(
        settings.redis_dsn,
        decode_responses=True,
        health_check_interval=30,
        socket_keepalive=True,
    )
