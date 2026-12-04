from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from tre.db.models import Account
from tre.domain.enums import AccountStatus, LockReason, status_for_lock


async def create(
    session: AsyncSession,
    *,
    user_id: int,
    name: str,
    starting_balance: Decimal,
    daily_loss_limit_pct: Decimal,
    max_drawdown_pct: Decimal,
) -> Account:
    account = Account(
        user_id=user_id,
        name=name,
        starting_balance=starting_balance,
        daily_loss_limit_pct=daily_loss_limit_pct,
        max_drawdown_pct=max_drawdown_pct,
        status=AccountStatus.ACTIVE,
    )
    session.add(account)
    await session.flush()
    return account


async def get(session: AsyncSession, account_id: int) -> Account | None:
    return await session.get(Account, account_id)


async def get_for_user(session: AsyncSession, account_id: int, user_id: int) -> Account | None:
    return await session.scalar(
        select(Account).where(Account.id == account_id, Account.user_id == user_id)
    )


async def list_for_user(session: AsyncSession, user_id: int) -> Sequence[Account]:
    result = await session.scalars(
        select(Account).where(Account.user_id == user_id).order_by(Account.id)
    )
    return result.all()


async def ids_for_user(session: AsyncSession, user_id: int) -> list[int]:
    result = await session.scalars(select(Account.id).where(Account.user_id == user_id))
    return list(result.all())


async def all_accounts(session: AsyncSession) -> Sequence[Account]:
    result = await session.scalars(select(Account).order_by(Account.id))
    return result.all()


async def lock(session: AsyncSession, account_id: int, reason: LockReason, now: datetime) -> bool:
    """Lock an account. A daily lock only applies to an active account; a max-drawdown
    failure overrides a daily lock. Returns True if the row changed."""
    status = status_for_lock(reason)
    allowed = (
        [AccountStatus.ACTIVE.value]
        if reason is LockReason.DAILY
        else [AccountStatus.ACTIVE.value, AccountStatus.LOCKED.value]
    )
    changed = await session.scalar(
        update(Account)
        .where(Account.id == account_id, Account.status.in_(allowed))
        .values(status=status.value, lock_reason=reason.value, locked_at=now)
        .returning(Account.id)
    )
    return changed is not None


async def unlock_daily(session: AsyncSession, account_id: int) -> bool:
    changed = await session.scalar(
        update(Account)
        .where(
            Account.id == account_id,
            Account.status == AccountStatus.LOCKED.value,
            Account.lock_reason == LockReason.DAILY.value,
        )
        .values(status=AccountStatus.ACTIVE.value, lock_reason=None, locked_at=None)
        .returning(Account.id)
    )
    return changed is not None
