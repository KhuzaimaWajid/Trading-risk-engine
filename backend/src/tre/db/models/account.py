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
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from tre.db.base import Base
from tre.money import money


class Account(Base):
    """One paper account per prop-style challenge, with its own risk rules."""

    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint("status IN ('ACTIVE', 'LOCKED', 'FAILED')", name="status"),
        Index("ix_accounts_user_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(100))
    starting_balance: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    daily_loss_limit_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    max_drawdown_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", server_default="ACTIVE")
    lock_reason: Mapped[str | None] = mapped_column(String(16))
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    @property
    def daily_loss_limit(self) -> Decimal:
        return money(self.starting_balance * self.daily_loss_limit_pct / 100)

    @property
    def max_drawdown_limit(self) -> Decimal:
        return money(self.starting_balance * self.max_drawdown_pct / 100)
