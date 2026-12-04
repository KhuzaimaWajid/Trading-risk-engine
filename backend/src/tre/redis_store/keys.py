"""Every Redis key and channel name in one place.

The prefix keeps environments apart (tests use their own prefix). Note that pub/sub
channels are shared across Redis database numbers, so the prefix matters there too.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Keys:
    prefix: str = "tre"

    def tick_channel(self, symbol: str) -> str:
        """Pub/sub channel: every trade for one symbol."""
        return f"{self.prefix}:tick:{symbol.upper()}"

    def last_price(self, symbol: str) -> str:
        """String: latest trade for a symbol, as JSON
        {"p": price, "t": exchange ms, "id": trade_id, "r": ms when the ingestor received it}."""
        return f"{self.prefix}:last:{symbol.upper()}"

    def risk(self, account_id: int) -> str:
        """Hash: the account's live risk ledger (see tre/risk/lua)."""
        return f"{self.prefix}:risk:{account_id}"

    def account_events(self, account_id: int) -> str:
        """Pub/sub channel: fills and status changes for one account."""
        return f"{self.prefix}:events:{account_id}"

    def account_events_pattern(self) -> str:
        return f"{self.prefix}:events:*"

    @staticmethod
    def symbol_from_channel(channel: str) -> str:
        return channel.rsplit(":", 1)[-1]

    @staticmethod
    def account_from_channel(channel: str) -> int | None:
        tail = channel.rsplit(":", 1)[-1]
        return int(tail) if tail.isdigit() else None
