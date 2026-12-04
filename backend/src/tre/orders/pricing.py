from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from redis.asyncio import Redis

from tre.clock import Clock, from_ms, to_ms
from tre.domain.errors import NoPrice, StalePrice
from tre.redis_store.keys import Keys


@dataclass(frozen=True)
class Quote:
    symbol: str
    price: Decimal
    ts: datetime
    trade_id: int


class PriceBook:
    """Latest trade price per symbol, written by the ingestor.

    Market orders fill at this price. If the feed has gone quiet for longer than
    stale_seconds, orders are refused instead of filling at an old price.
    """

    def __init__(self, redis: Redis, keys: Keys, *, stale_seconds: float, clock: Clock) -> None:
        self._redis = redis
        self._keys = keys
        self._stale_seconds = stale_seconds
        self._clock = clock

    async def latest(self, symbol: str) -> Quote:
        raw: str | None = await self._redis.get(self._keys.last_price(symbol))
        if raw is None:
            raise NoPrice(f"no price yet for {symbol}; is the ingestor running?", symbol=symbol)
        data = json.loads(raw)
        quote = Quote(
            symbol=symbol,
            price=Decimal(str(data["p"])),
            ts=from_ms(int(data["t"])),
            trade_id=int(data.get("id", 0)),
        )
        # Staleness is measured on our own clock (when the ingestor received the trade),
        # so a machine clock that is off from the exchange's (common in WSL2 after sleep)
        # cannot make every price look stale. Older payloads without "r" use trade time.
        seen_ms = int(data.get("r") or data["t"])
        age = (to_ms(self._clock.now()) - seen_ms) / 1000
        if age > self._stale_seconds:
            raise StalePrice(
                f"last {symbol} price is {age:.0f}s old; refusing to fill at a stale price",
                symbol=symbol,
                age_seconds=round(age, 1),
            )
        return quote
