from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import BigInteger, Date, ForeignKey, Numeric
from sqlalchemy.orm import Mapped, mapped_column

from tre.db.base import Base


class EquitySnapshot(Base):
    """One row per account per risk day: the numbers the daily and drawdown limits use."""

    __tablename__ = "equity_snapshots"

    account_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    start_equity: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    peak_equity: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    end_equity: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
