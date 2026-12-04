from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from tre.db.models import EquitySnapshot


async def close_day(
    session: AsyncSession,
    *,
    account_id: int,
    day: date,
    start_equity: Decimal,
    peak_equity: Decimal,
    end_equity: Decimal,
) -> None:
    """Write (or finish) the snapshot for a risk day that just ended."""
    stmt = pg_insert(EquitySnapshot).values(
        account_id=account_id,
        day=day,
        start_equity=start_equity,
        peak_equity=peak_equity,
        end_equity=end_equity,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["account_id", "day"],
        set_={"peak_equity": stmt.excluded.peak_equity, "end_equity": stmt.excluded.end_equity},
    )
    await session.execute(stmt)


async def open_day(
    session: AsyncSession,
    *,
    account_id: int,
    day: date,
    start_equity: Decimal,
    peak_equity: Decimal,
) -> None:
    stmt = (
        pg_insert(EquitySnapshot)
        .values(
            account_id=account_id,
            day=day,
            start_equity=start_equity,
            peak_equity=peak_equity,
            end_equity=None,
        )
        .on_conflict_do_nothing(index_elements=["account_id", "day"])
    )
    await session.execute(stmt)


async def recent(session: AsyncSession, account_id: int, limit: int) -> Sequence[EquitySnapshot]:
    result = await session.scalars(
        select(EquitySnapshot)
        .where(EquitySnapshot.account_id == account_id)
        .order_by(EquitySnapshot.day.desc())
        .limit(limit)
    )
    return result.all()
