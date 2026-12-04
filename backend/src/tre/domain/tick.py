"""One trade from the exchange: the unit every process passes around."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator

from tre.clock import ensure_utc, from_ms, to_ms


def compact(value: Decimal) -> str:
    """Decimal as a plain string without trailing zeros: 97412.50000000 -> 97412.5"""
    return format(value.normalize(), "f")


class Tick(BaseModel):
    model_config = ConfigDict(frozen=True)

    symbol: str
    trade_id: int  # Binance aggregate trade id: rises by exactly 1 per symbol
    price: Decimal
    qty: Decimal
    ts: datetime  # exchange trade time, UTC
    is_buyer_maker: bool  # True = the seller was the aggressor
    received_ms: int = 0  # when our ingestor received it; used to measure latency

    @field_validator("ts")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)

    def to_wire(self) -> dict[str, Any]:
        """Compact JSON shape sent over Redis pub/sub and to browsers."""
        return {
            "type": "tick",
            "s": self.symbol,
            "id": self.trade_id,
            "p": compact(self.price),
            "q": compact(self.qty),
            "t": to_ms(self.ts),
            "m": self.is_buyer_maker,
            "it": self.received_ms,
        }

    @classmethod
    def from_wire(cls, data: Mapping[str, Any]) -> Tick:
        return cls(
            symbol=str(data["s"]),
            trade_id=int(data["id"]),
            price=Decimal(str(data["p"])),
            qty=Decimal(str(data["q"])),
            ts=from_ms(int(data["t"])),
            is_buyer_maker=bool(data["m"]),
            received_ms=int(data.get("it", 0)),
        )
