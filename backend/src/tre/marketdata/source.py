"""The interface every market data source implements.

Binance is one implementation; the synthetic source is another. If Binance blocks your
network (HTTP 451), a Coinbase or Kraken source can be added without touching anything
else in the system.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Sequence
from typing import Protocol

from tre.domain.tick import Tick

PAGE_SIZE = 1000


class SourceBlocked(RuntimeError):
    """The exchange refused us (for example HTTP 451, restricted location). Retrying
    fast will not help."""


class MarketDataSource(Protocol):
    name: str

    def stream(self, symbols: Sequence[str]) -> AsyncGenerator[Tick]:
        """Yield live trades until the connection ends."""
        ...

    async def fetch_since(self, symbol: str, from_id: int, limit: int = PAGE_SIZE) -> list[Tick]:
        """Historical trades with trade_id >= from_id, oldest first (used to fill gaps)."""
        ...

    async def aclose(self) -> None: ...
