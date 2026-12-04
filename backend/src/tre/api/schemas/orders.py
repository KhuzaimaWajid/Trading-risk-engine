from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from tre.db.models import Fill, Order, Position
from tre.domain.enums import Side
from tre.money import from_cents

ClientOrderId = Annotated[
    str, StringConstraints(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:\-]+$")
]


class OpenOrderIn(BaseModel):
    symbol: str = Field(min_length=3, max_length=20)
    side: Side
    qty: Decimal = Field(gt=0, max_digits=24, decimal_places=8)
    stop_price: Decimal = Field(gt=0, max_digits=24, decimal_places=8)
    client_order_id: ClientOrderId


class CloseIn(BaseModel):
    client_order_id: ClientOrderId


class PositionOut(BaseModel):
    id: int
    account_id: int
    symbol: str
    side: str
    qty: Decimal
    entry_price: Decimal
    stop_price: Decimal
    risk: Decimal
    opened_at: datetime
    closed_at: datetime | None
    exit_price: Decimal | None
    realized_pnl: Decimal | None
    close_reason: str | None

    @classmethod
    def of(cls, p: Position) -> PositionOut:
        return cls(
            id=p.id,
            account_id=p.account_id,
            symbol=p.symbol,
            side=p.side,
            qty=p.qty,
            entry_price=p.entry_price,
            stop_price=p.stop_price,
            risk=from_cents(p.risk_cents),
            opened_at=p.opened_at,
            closed_at=p.closed_at,
            exit_price=p.exit_price,
            realized_pnl=p.realized_pnl,
            close_reason=p.close_reason,
        )


class OrderOut(BaseModel):
    id: int
    client_order_id: str
    symbol: str
    side: str
    intent: str
    qty: Decimal
    stop_price: Decimal | None
    position_id: int | None
    status: str
    reject_reason: str | None
    reason: str | None
    risk: Decimal
    created_at: datetime

    @classmethod
    def of(cls, o: Order) -> OrderOut:
        return cls(
            id=o.id,
            client_order_id=o.client_order_id,
            symbol=o.symbol,
            side=o.side,
            intent=o.intent,
            qty=o.qty,
            stop_price=o.stop_price,
            position_id=o.position_id,
            status=o.status,
            reject_reason=o.reject_reason,
            reason=o.reason,
            risk=from_cents(o.risk_cents),
            created_at=o.created_at,
        )


class FillOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: int
    position_id: int | None
    symbol: str
    side: str
    intent: str
    price: Decimal
    qty: Decimal
    realized_pnl: Decimal
    filled_at: datetime


class OrderResultOut(BaseModel):
    order: OrderOut
    fill: FillOut | None
    position: PositionOut | None
    duplicate: bool

    @classmethod
    def build(
        cls, order: Order, fill: Fill | None, position: Position | None, duplicate: bool
    ) -> OrderResultOut:
        return cls(
            order=OrderOut.of(order),
            fill=FillOut.model_validate(fill) if fill is not None else None,
            position=PositionOut.of(position) if position is not None else None,
            duplicate=duplicate,
        )
