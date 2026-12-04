from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, DateTime, Index, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from tre.db.base import Base
from tre.domain.tick import Tick


class TickRow(Base):
    """Saved trades for backtests and replay.

    The primary key (symbol, trade_id) makes inserts idempotent: a trade that arrives
    twice (reconnect, gap fill) is stored once.
    """

    __tablename__ = "ticks"
    __table_args__ = (Index("ix_ticks_symbol_ts", "symbol", "ts"),)

    symbol: Mapped[str] = mapped_column(String(20), primary_key=True)
    trade_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    price: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    qty: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    is_buyer_maker: Mapped[bool] = mapped_column(Boolean)

    def to_tick(self) -> Tick:
        return Tick(
            symbol=self.symbol,
            trade_id=self.trade_id,
            price=self.price,
            qty=self.qty,
            ts=self.ts,
            is_buyer_maker=self.is_buyer_maker,
        )
