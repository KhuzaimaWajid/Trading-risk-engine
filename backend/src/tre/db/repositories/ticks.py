from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from tre.db.models import TickRow
from tre.domain.tick import Tick

MAX_ROWS_PER_INSERT = 5000  # 6 params per row; Postgres allows 65,535 per statement


async def insert_many(session: AsyncSession, ticks: Sequence[Tick]) -> None:
    """Insert trades; rows that already exist are skipped (idempotent)."""
    for start in range(0, len(ticks), MAX_ROWS_PER_INSERT):
        chunk = ticks[start : start + MAX_ROWS_PER_INSERT]
        rows = [
            {
                "symbol": t.symbol,
                "trade_id": t.trade_id,
                "price": t.price,
                "qty": t.qty,
                "ts": t.ts,
                "is_buyer_maker": t.is_buyer_maker,
            }
            for t in chunk
        ]
        stmt = (
            pg_insert(TickRow)
            .values(rows)
            .on_conflict_do_nothing(index_elements=["symbol", "trade_id"])
        )
        await session.execute(stmt)


async def max_trade_ids(session: AsyncSession, symbols: Sequence[str]) -> dict[str, int]:
    result = await session.execute(
        select(TickRow.symbol, func.max(TickRow.trade_id))
        .where(TickRow.symbol.in_(list(symbols)))
        .group_by(TickRow.symbol)
    )
    return {symbol: int(max_id) for symbol, max_id in result.all() if max_id is not None}


async def recent(
    session: AsyncSession, symbol: str, since: datetime, limit: int
) -> Sequence[TickRow]:
    """The newest `limit` trades after `since`, oldest first."""
    result = await session.scalars(
        select(TickRow)
        .where(TickRow.symbol == symbol, TickRow.ts >= since)
        .order_by(TickRow.trade_id.desc())
        .limit(limit)
    )
    return list(reversed(result.all()))


def range_query(symbol: str, start: datetime, end: datetime) -> Select[Any]:
    """Trades in [start, end), in exchange order. Used by the backtester."""
    return (
        select(TickRow)
        .where(TickRow.symbol == symbol, TickRow.ts >= start, TickRow.ts < end)
        .order_by(TickRow.trade_id)
    )
