"""Random-walk trades: develop offline, run load tests at a steady rate, or keep working
if the exchange blocks you. Never written to the ticks table (see __main__)."""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import AsyncGenerator, Sequence
from datetime import UTC, datetime
from decimal import Decimal

from tre.clock import now_ms
from tre.domain.tick import Tick
from tre.marketdata.source import PAGE_SIZE

START_PRICES = {"BTCUSDT": Decimal("97000"), "ETHUSDT": Decimal("3500")}
CENT = Decimal("0.01")


class SyntheticSource:
    name = "synthetic"

    def __init__(self, rate_per_symbol: float = 10.0, seed: int | None = None) -> None:
        self._rate = max(rate_per_symbol, 0.1)
        self._rng = random.Random(seed)

    async def stream(self, symbols: Sequence[str]) -> AsyncGenerator[Tick]:
        # Ids start at the current epoch ms, so they always rise across restarts.
        next_id = {s: int(time.time() * 1000) for s in symbols}
        price = {s: START_PRICES.get(s, Decimal("100")) for s in symbols}
        interval = 1.0 / (self._rate * max(1, len(symbols)))
        while True:
            for symbol in symbols:
                move = Decimal(str(self._rng.gauss(0, 0.00015)))
                price[symbol] = (price[symbol] * (1 + move)).quantize(CENT)
                next_id[symbol] += 1
                qty = max(0.0001, round(self._rng.expovariate(20), 5))
                yield Tick(
                    symbol=symbol,
                    trade_id=next_id[symbol],
                    price=price[symbol],
                    qty=Decimal(str(qty)),
                    ts=datetime.now(UTC),
                    is_buyer_maker=self._rng.random() < 0.5,
                    received_ms=now_ms(),
                )
                await asyncio.sleep(interval)

    async def fetch_since(self, symbol: str, from_id: int, limit: int = PAGE_SIZE) -> list[Tick]:
        return []

    async def aclose(self) -> None:
        return None
