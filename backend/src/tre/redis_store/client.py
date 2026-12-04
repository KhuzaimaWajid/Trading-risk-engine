from __future__ import annotations

from redis.asyncio import BlockingConnectionPool, Redis

from tre.config import Settings


def make_redis(settings: Settings, *, max_connections: int = 200) -> Redis:
    """A Redis client whose pool waits for a free connection (up to 5 s) instead of
    failing with "Too many connections" when a burst of requests arrives at once."""
    pool = BlockingConnectionPool.from_url(
        settings.redis_dsn,
        max_connections=max_connections,
        timeout=5,
        decode_responses=True,
        health_check_interval=30,
        socket_keepalive=True,
    )
    return Redis.from_pool(pool)  # the client owns the pool: aclose() closes both
