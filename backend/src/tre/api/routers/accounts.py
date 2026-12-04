from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, status

from tre.api.deps import CurrentUser, OwnedAccount, ServicesDep, SessionDep
from tre.api.schemas.accounts import AccountCreate, AccountOut, RiskOut, SnapshotOut
from tre.api.schemas.orders import FillOut, OrderOut, PositionOut
from tre.clock import next_reset, trading_day
from tre.db.models import Account
from tre.db.repositories import accounts as accounts_repo
from tre.db.repositories import orders as orders_repo
from tre.db.repositories import positions as positions_repo
from tre.db.repositories import snapshots as snapshots_repo
from tre.domain.enums import status_for_lock
from tre.money import from_cents
from tre.risk.book import RiskBook

router = APIRouter(prefix="/accounts", tags=["accounts"])


def risk_out(account: Account, book: RiskBook, reset_at: datetime) -> RiskOut:
    return RiskOut(
        account_id=account.id,
        status=status_for_lock(book.locked).value if book.locked else account.status,
        lock_reason=book.locked or None,
        day=book.day,
        next_reset=reset_at,
        starting_balance=account.starting_balance,
        balance=from_cents(book.balance_c),
        start_of_day_balance=from_cents(book.sod_balance_c),
        peak_balance=from_cents(book.peak_c),
        realized_today=from_cents(book.balance_c - book.sod_balance_c),
        daily_loss_limit=from_cents(book.daily_limit_c),
        max_drawdown_limit=from_cents(book.dd_limit_c),
        committed_risk=from_cents(book.committed_c),
        daily_room=from_cents(book.daily_room_c()),
        drawdown_room=from_cents(book.dd_room_c()),
    )


@router.get("", response_model=list[AccountOut])
async def list_accounts(user: CurrentUser, session: SessionDep) -> list[AccountOut]:
    accounts = await accounts_repo.list_for_user(session, user.id)
    return [AccountOut.model_validate(a) for a in accounts]


@router.post("", response_model=AccountOut, status_code=status.HTTP_201_CREATED)
async def create_account(
    body: AccountCreate, user: CurrentUser, session: SessionDep, services: ServicesDep
) -> AccountOut:
    account = await accounts_repo.create(
        session,
        user_id=user.id,
        name=body.name,
        starting_balance=body.starting_balance,
        daily_loss_limit_pct=body.daily_loss_limit_pct,
        max_drawdown_pct=body.max_drawdown_pct,
    )
    await session.commit()
    await services.reconciler.ensure(account.id)
    return AccountOut.model_validate(account)


@router.get("/{account_id}", response_model=AccountOut)
async def get_account(account: OwnedAccount) -> AccountOut:
    return AccountOut.model_validate(account)


@router.get("/{account_id}/risk", response_model=RiskOut)
async def get_risk(account: OwnedAccount, services: ServicesDep) -> RiskOut:
    hour = services.settings.daily_reset_hour_utc
    now = services.clock.now()
    today = trading_day(now, hour).isoformat()
    book = await services.gate.snapshot(account.id)
    if book is None:
        await services.reconciler.ensure(account.id)
    elif book.day < today:
        await services.daily.roll_account(account.id)
    book = await services.gate.snapshot(account.id)
    if book is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "risk state unavailable")
    return risk_out(account, book, next_reset(now, hour))


@router.get("/{account_id}/positions", response_model=list[PositionOut])
async def list_positions(
    account: OwnedAccount,
    session: SessionDep,
    state: Literal["open", "all"] = "open",
    limit: int = Query(100, ge=1, le=500),
) -> list[PositionOut]:
    rows = await positions_repo.recent_for_account(
        session, account.id, open_only=state == "open", limit=limit
    )
    return [PositionOut.of(p) for p in rows]


@router.get("/{account_id}/orders", response_model=list[OrderOut])
async def list_orders(
    account: OwnedAccount, session: SessionDep, limit: int = Query(50, ge=1, le=500)
) -> list[OrderOut]:
    return [OrderOut.of(o) for o in await orders_repo.recent_orders(session, account.id, limit)]


@router.get("/{account_id}/fills", response_model=list[FillOut])
async def list_fills(
    account: OwnedAccount, session: SessionDep, limit: int = Query(50, ge=1, le=500)
) -> list[FillOut]:
    fills = await orders_repo.recent_fills(session, account.id, limit)
    return [FillOut.model_validate(f) for f in fills]


@router.get("/{account_id}/snapshots", response_model=list[SnapshotOut])
async def list_snapshots(
    account: OwnedAccount, session: SessionDep, limit: int = Query(30, ge=1, le=365)
) -> list[SnapshotOut]:
    rows = await snapshots_repo.recent(session, account.id, limit)
    return [SnapshotOut.model_validate(s) for s in rows]
