"""Binance aggregate-trade messages.

Combined stream message:
  {"stream": "btcusdt@aggTrade", "data": {"e": "aggTrade", "E": 1, "s": "BTCUSDT", "a": 5,
   "p": "97412.50", "q": "0.012", "f": 100, "l": 105, "T": 1764790000000, "m": true}}
REST /api/v3/aggTrades returns the same fields without "e", "E" and "s".
"""

from __future__ import annotations

import json
from decimal import Decimal
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from tre.clock import from_ms
from tre.domain.tick import Tick


class AggTrade(BaseModel):
    model_config = ConfigDict(frozen=True, populate_by_name=True)

    agg_id: int = Field(alias="a")
    price: Decimal = Field(alias="p")
    qty: Decimal = Field(alias="q")
    trade_time: int = Field(alias="T")
    is_buyer_maker: bool = Field(alias="m")

    def to_tick(self, symbol: str, received_ms: int) -> Tick:
        return Tick(
            symbol=symbol.upper(),
            trade_id=self.agg_id,
            price=self.price,
            qty=self.qty,
            ts=from_ms(self.trade_time),
            is_buyer_maker=self.is_buyer_maker,
            received_ms=received_ms,
        )


class AggTradeEvent(AggTrade):
    event_type: Literal["aggTrade"] = Field(alias="e")
    symbol: str = Field(alias="s")


class StreamControl(Enum):
    SHUTDOWN = "shutdown"  # Binance asks clients to reconnect (server maintenance)


_EVENT = TypeAdapter(AggTradeEvent)
_REST_LIST = TypeAdapter(list[AggTrade])


def parse_stream_message(raw: str | bytes, received_ms: int) -> Tick | StreamControl | None:
    """Parse one WebSocket message. Returns None for messages we do not use."""
    msg = json.loads(raw)
    if not isinstance(msg, dict):
        return None
    data = msg.get("data", msg)
    if not isinstance(data, dict):
        return None
    event = data.get("e")
    if event == "aggTrade":
        parsed = _EVENT.validate_python(data)
        return parsed.to_tick(parsed.symbol, received_ms)
    if event == "serverShutdown":
        return StreamControl.SHUTDOWN
    return None


def parse_rest_trades(raw: str | bytes, symbol: str, received_ms: int) -> list[Tick]:
    return [trade.to_tick(symbol, received_ms) for trade in _REST_LIST.validate_json(raw)]
