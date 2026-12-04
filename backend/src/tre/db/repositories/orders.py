from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tre.db.models import Fill, Order


async def get_by_client_id(
    session: AsyncSession, account_id: int, client_order_id: str
) -> Order | None:
    return await session.scalar(
        select(Order).where(
            Order.account_id == account_id, Order.client_order_id == client_order_id
        )
    )


async def fill_for_order(session: AsyncSession, order_id: int) -> Fill | None:
    return await session.scalar(select(Fill).where(Fill.order_id == order_id))


async def recent_orders(session: AsyncSession, account_id: int, limit: int) -> Sequence[Order]:
    result = await session.scalars(
        select(Order).where(Order.account_id == account_id).order_by(Order.id.desc()).limit(limit)
    )
    return result.all()


async def recent_fills(session: AsyncSession, account_id: int, limit: int) -> Sequence[Fill]:
    result = await session.scalars(
        select(Fill).where(Fill.account_id == account_id).order_by(Fill.id.desc()).limit(limit)
    )
    return result.all()
