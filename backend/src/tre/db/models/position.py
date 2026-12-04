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
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from tre.db.base import Base


class Position(Base):
    """One open (or closed) trade with its own stop-loss, like a ticket in MT4/MT5.

    Each position reserves its own worst-case loss (risk_cents). Positions are not
    netted, so concurrent orders never fight over a shared row.
    """

    __tablename__ = "positions"
    __table_args__ = (
        CheckConstraint("side IN ('LONG', 'SHORT')", name="side"),
        CheckConstraint("qty > 0", name="qty_positive"),
        Index("ix_positions_account_id", "account_id"),
        Index("ix_positions_open", "account_id", postgresql_where=text("closed_at IS NULL")),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    account_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("accounts.id", ondelete="CASCADE")
    )
    symbol: Mapped[str] = mapped_column(String(20))
    side: Mapped[str] = mapped_column(String(5))
    qty: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    entry_price: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    stop_price: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    risk_cents: Mapped[int] = mapped_column(BigInteger)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    exit_price: Mapped[Decimal | None] = mapped_column(Numeric(24, 8))
    realized_pnl: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    close_reason: Mapped[str | None] = mapped_column(String(16))
