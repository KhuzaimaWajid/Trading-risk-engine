from __future__ import annotations

import json
from collections.abc import AsyncIterator
from datetime import datetime

from redis.asyncio import Redis

from tre.db.models import TickRow
from tre.db.repositories import ticks as ticks_repo
from tre.db.session import SessionFactory
from tre.domain.tick import Tick
from tre.redis_store.keys import Keys


async def recorded_feed(
    sessions: SessionFactory, symbol: str, start: datetime, end: datetime, *, batch: int = 5000
) -> AsyncIterator[Tick]:
    """Saved trades in exchange order, streamed in batches (memory stays flat)."""
    async with sessions() as session:
        stmt = ticks_repo.range_query(symbol, start, end).execution_options(yield_per=batch)
        result = await session.stream_scalars(stmt)
        async for row in result:
            tick_row: TickRow = row
            yield tick_row.to_tick()


async def live_feed(redis: Redis, keys: Keys, symbol: str) -> AsyncIterator[Tick]:
    pubsub = redis.pubsub()
    await pubsub.subscribe(keys.tick_channel(symbol))
    try:
        async for msg in pubsub.listen():
            if msg["type"] == "message":
                yield Tick.from_wire(json.loads(msg["data"]))
    finally:
        await pubsub.aclose()
