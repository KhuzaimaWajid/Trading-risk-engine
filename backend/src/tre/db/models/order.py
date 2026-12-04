from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from tre.db.base import Base


class Order(Base):
    """Every order request, filled or rejected.

    (account_id, client_order_id) is unique: a client that retries the same request
    (double click, network retry) gets the original result instead of a second order.
    """

    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("account_id", "client_order_id", name="uq_orders_account_client_id"),
        CheckConstraint("side IN ('BUY', 'SELL')", name="side"),
        CheckConstraint("intent IN ('OPEN', 'CLOSE')", name="intent"),
        CheckConstraint("status IN ('FILLED', 'REJECTED')", name="status"),
        Index("ix_orders_account_id_created_at", "account_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    account_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("accounts.id", ondelete="CASCADE")
    )
    client_order_id: Mapped[str] = mapped_column(String(64))
    symbol: Mapped[str] = mapped_column(String(20))
    side: Mapped[str] = mapped_column(String(4))
    intent: Mapped[str] = mapped_column(String(5))
    qty: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    stop_price: Mapped[Decimal | None] = mapped_column(Numeric(24, 8))
    position_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("positions.id"))
    status: Mapped[str] = mapped_column(String(10))
    reject_reason: Mapped[str | None] = mapped_column(String(32))
    reason: Mapped[str | None] = mapped_column(String(16))
    risk_cents: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Fill(Base):
    """What actually executed. Market orders fill once, in full, at the last price."""

    __tablename__ = "fills"
    __table_args__ = (Index("ix_fills_account_id_filled_at", "account_id", "filled_at"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    order_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("orders.id", ondelete="CASCADE"), unique=True
    )
    account_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("accounts.id", ondelete="CASCADE")
    )
    position_id: Mapped[int | None] = mapped_column(BigInteger)
    symbol: Mapped[str] = mapped_column(String(20))
    side: Mapped[str] = mapped_column(String(4))
    intent: Mapped[str] = mapped_column(String(5))
    price: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    qty: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    realized_pnl: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=0, server_default="0")
    filled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
