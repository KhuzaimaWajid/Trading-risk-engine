from __future__ import annotations

import json
from collections.abc import Sequence

from redis.asyncio import Redis

from tre.clock import now_ms, to_ms
from tre.domain.tick import Tick, compact
from tre.redis_store.keys import Keys


class TickPublisher:
    """Writes the latest price per symbol, then publishes every trade on the symbol's
    channel. One pipeline per batch: one network round trip."""

    def __init__(self, redis: Redis, keys: Keys) -> None:
        self._redis = redis
        self._keys = keys

    async def publish(self, ticks: Sequence[Tick]) -> None:
        if not ticks:
            return
        latest: dict[str, Tick] = {}
        for tick in ticks:
            latest[tick.symbol] = tick
        async with self._redis.pipeline(transaction=False) as pipe:
            for symbol, tick in latest.items():
                last = {
                    "p": compact(tick.price),
                    "t": to_ms(tick.ts),  # exchange time
                    "id": tick.trade_id,
                    "r": tick.received_ms or now_ms(),  # when we received it (our clock)
                }
                pipe.set(self._keys.last_price(symbol), json.dumps(last))
            for tick in ticks:
                payload = json.dumps(tick.to_wire(), separators=(",", ":"))
                pipe.publish(self._keys.tick_channel(tick.symbol), payload)
            await pipe.execute()
