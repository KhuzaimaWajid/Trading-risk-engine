from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from tre.db.models import Position


async def lock_for_close(
    session: AsyncSession, account_id: int, position_id: int
) -> Position | None:
    """SELECT ... FOR UPDATE: two close requests for the same position run one at a
    time, and the second one sees closed_at already set."""
    return await session.scalar(
        select(Position)
        .where(Position.id == position_id, Position.account_id == account_id)
        .with_for_update()
    )


async def open_for_account(session: AsyncSession, account_id: int) -> Sequence[Position]:
    result = await session.scalars(
        select(Position)
        .where(Position.account_id == account_id, Position.closed_at.is_(None))
        .order_by(Position.id)
    )
    return result.all()


async def all_open(session: AsyncSession) -> Sequence[Position]:
    result = await session.scalars(
        select(Position).where(Position.closed_at.is_(None)).order_by(Position.id)
    )
    return result.all()


async def recent_for_account(
    session: AsyncSession, account_id: int, *, open_only: bool, limit: int
) -> Sequence[Position]:
    stmt = select(Position).where(Position.account_id == account_id)
    if open_only:
        stmt = stmt.where(Position.closed_at.is_(None))
    result = await session.scalars(stmt.order_by(Position.id.desc()).limit(limit))
    return result.all()


async def realized_sum(
    session: AsyncSession, account_id: int, *, closed_before: datetime | None = None
) -> Decimal:
    stmt = select(func.coalesce(func.sum(Position.realized_pnl), 0)).where(
        Position.account_id == account_id, Position.closed_at.is_not(None)
    )
    if closed_before is not None:
        stmt = stmt.where(Position.closed_at < closed_before)
    value = await session.scalar(stmt)
    return Decimal(value or 0)


async def peak_running_balance(
    session: AsyncSession, account_id: int, starting_balance: Decimal
) -> Decimal:
    """Highest balance the account has ever closed at (balance after each closed trade)."""
    running = (
        literal(starting_balance)
        + func.sum(Position.realized_pnl).over(order_by=(Position.closed_at, Position.id))
    ).label("running")
    sub = (
        select(running)
        .where(Position.account_id == account_id, Position.closed_at.is_not(None))
        .subquery()
    )
    value = await session.scalar(select(func.max(sub.c.running)))
    return max(starting_balance, Decimal(value)) if value is not None else starting_balance


async def open_risk_cents(session: AsyncSession, account_id: int) -> int:
    value = await session.scalar(
        select(func.coalesce(func.sum(Position.risk_cents), 0)).where(
            Position.account_id == account_id, Position.closed_at.is_(None)
        )
    )
    return int(value or 0)
