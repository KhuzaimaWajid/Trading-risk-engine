from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class SymbolOut(BaseModel):
    symbol: str
    price: Decimal | None
    ts: datetime | None


class TickOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    symbol: str
    trade_id: int
    price: Decimal
    qty: Decimal
    ts: datetime
    is_buyer_maker: bool
