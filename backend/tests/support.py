"""Shared test helpers (importable because pytest adds tests/ to the path)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

from tre.clock import now_ms
from tre.domain.tick import Tick

if TYPE_CHECKING:
    from tre.wiring import Services

T0 = datetime(2026, 12, 3, 18, 45, 20, tzinfo=UTC)


def D(value: str | int) -> Decimal:
    return Decimal(str(value))


def make_tick(
    trade_id: int,
    price: str | int | Decimal,
    *,
    seconds: float = 0.0,
    symbol: str = "BTCUSDT",
    qty: str = "0.01",
    maker: bool = False,
) -> Tick:
    return Tick(
        symbol=symbol,
        trade_id=trade_id,
        price=Decimal(str(price)),
        qty=Decimal(qty),
        ts=T0 + timedelta(seconds=seconds),
        is_buyer_maker=maker,
    )


async def set_price(services: Services, symbol: str, price: str) -> None:
    """Pretend the ingestor just saw a trade at this price."""
    payload = json.dumps({"p": price, "t": now_ms(), "id": 1})
    await services.redis.set(services.keys.last_price(symbol), payload)
