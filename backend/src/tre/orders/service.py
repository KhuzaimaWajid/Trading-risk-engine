"""Open and close positions.

Opening an order:
  1. validate (symbol, quantity, stop on the right side of the price)
  2. idempotency: a repeated client_order_id returns the original result
  3. risk = qty * |price - stop|, reserved atomically in Redis (Lua)
  4. order + fill + position written in ONE Postgres transaction
  5. if step 4 fails, the reservation is released; Postgres stays the record

Closing a position:
  1. lock the position row (SELECT ... FOR UPDATE) so it can only close once
  2. write the closing order + fill + realized P&L in one transaction
  3. release the risk and book the P&L in Redis; lock the account if a limit broke
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from tre.clock import Clock, trading_day
from tre.db.models import Fill, Order, Position
from tre.db.repositories import accounts as accounts_repo
from tre.db.repositories import orders as orders_repo
from tre.db.repositories import positions as positions_repo
from tre.db.session import SessionFactory
from tre.domain.enums import (
    AccountStatus,
    CloseReason,
    LockReason,
    OrderIntent,
    OrderStatus,
    PositionSide,
    closing_side,
    position_side_for,
    status_for_lock,
)
from tre.domain.errors import (
    AccountNotActive,
    AccountNotFound,
    DomainError,
    InvalidOrder,
    PositionAlreadyClosed,
    PositionNotFound,
    RiskRejected,
    UnknownSymbol,
)
from tre.domain.orders import OpenOrder
from tre.money import ZERO, from_cents, to_cents
from tre.orders.events import EventBus, account_event, fill_event
from tre.orders.pnl import realized_pnl
from tre.orders.pricing import PriceBook
from tre.risk import rules
from tre.risk.book import NO_STATE, STALE_DAY, Decision
from tre.risk.daily_reset import DailyReset
from tre.risk.gate import RedisRiskGate
from tre.risk.reconcile import Reconciler

log = logging.getLogger(__name__)

REJECT_MESSAGES = {
    "DAILY_LIMIT": "order risk {risk} is more than the room left under today's loss limit ({room})",
    "MAX_DRAWDOWN": "order risk {risk} is more than the room left under the max drawdown ({room})",
    "LOCKED": "the account is locked by a risk rule",
    "STALE_DAY": "the daily reset has not run yet; try again",
    "NO_STATE": "risk state is not ready; try again",
}


@dataclass(frozen=True)
class OrderOutcome:
    order: Order
    fill: Fill | None
    position: Position | None
    duplicate: bool = False


class OrderService:
    def __init__(
        self,
        *,
        sessions: SessionFactory,
        gate: RedisRiskGate,
        prices: PriceBook,
        events: EventBus,
        reconciler: Reconciler,
        daily: DailyReset,
        symbols: Sequence[str],
        reset_hour_utc: int,
        clock: Clock,
    ) -> None:
        self._sessions = sessions
        self._gate = gate
        self._prices = prices
        self._events = events
        self._reconciler = reconciler
        self._daily = daily
        self._symbols = {s.upper() for s in symbols}
        self._reset_hour = reset_hour_utc
        self._clock = clock

    # ------------------------------------------------------------------ open
    async def open_position(self, account_id: int, req: OpenOrder) -> OrderOutcome:
        symbol = req.symbol.upper()
        if symbol not in self._symbols:
            raise UnknownSymbol(f"unknown symbol {symbol}", symbol=symbol)
        if req.qty <= 0:
            raise InvalidOrder("qty must be greater than 0", field="qty")

        async with self._sessions() as session:
            existing = await orders_repo.get_by_client_id(session, account_id, req.client_order_id)
            if existing is not None:
                return await self._outcome(session, existing, duplicate=True)
            account = await accounts_repo.get(session, account_id)
            if account is None:
                raise AccountNotFound(f"account {account_id} not found")
            if account.status != AccountStatus.ACTIVE:
                raise AccountNotActive(
                    "the account is locked by a risk rule",
                    status=account.status,
                    lock_reason=account.lock_reason,
                )

        quote = await self._prices.latest(symbol)
        side = position_side_for(req.side)
        rules.validate_stop(side, quote.price, req.stop_price)
        risk_c = rules.order_risk_cents(req.qty, quote.price, req.stop_price)
        now = self._clock.now()

        decision = await self._reserve(account_id, risk_c, now)
        if not decision.ok:
            rejected = await self._record_rejection(account_id, symbol, req, decision, risk_c, now)
            room = from_cents(max(decision.room_c, 0))
            message = REJECT_MESSAGES.get(decision.reason, "rejected by the risk engine")
            raise RiskRejected(
                message.format(risk=f"${from_cents(risk_c)}", room=f"${room}"),
                reason=decision.reason,
                order_risk=str(from_cents(risk_c)),
                room=str(room),
                order_id=rejected.id,
            )

        try:
            async with self._sessions.begin() as session:
                position = Position(
                    account_id=account_id,
                    symbol=symbol,
                    side=side.value,
                    qty=req.qty,
                    entry_price=quote.price,
                    stop_price=req.stop_price,
                    risk_cents=risk_c,
                    opened_at=now,
                )
                session.add(position)
                await session.flush()
                order = Order(
                    account_id=account_id,
                    client_order_id=req.client_order_id,
                    symbol=symbol,
                    side=req.side.value,
                    intent=OrderIntent.OPEN.value,
                    qty=req.qty,
                    stop_price=req.stop_price,
                    position_id=position.id,
                    status=OrderStatus.FILLED.value,
                    risk_cents=risk_c,
                    created_at=now,
                )
                session.add(order)
                await session.flush()
                fill = Fill(
                    order_id=order.id,
                    account_id=account_id,
                    position_id=position.id,
                    symbol=symbol,
                    side=req.side.value,
                    intent=OrderIntent.OPEN.value,
                    price=quote.price,
                    qty=req.qty,
                    realized_pnl=ZERO,
                    filled_at=now,
                )
                session.add(fill)
                await session.flush()
        except IntegrityError:
            # Same client_order_id submitted twice at the same moment: the other request won.
            await self._gate.release(account_id, risk_c)
            async with self._sessions() as session:
                existing = await orders_repo.get_by_client_id(
                    session, account_id, req.client_order_id
                )
                if existing is None:
                    raise
                return await self._outcome(session, existing, duplicate=True)
        except asyncio.CancelledError:
            await asyncio.shield(self._gate.release(account_id, risk_c))
            raise
        except Exception:
            await self._gate.release(account_id, risk_c)
            raise

        await self._events.publish(account_id, fill_event(fill, position))
        log.info(
            "position opened",
            extra={"account_id": account_id, "position_id": position.id, "risk_cents": risk_c},
        )
        return OrderOutcome(order=order, fill=fill, position=position)

    async def _reserve(self, account_id: int, risk_c: int, now: datetime) -> Decision:
        day = trading_day(now, self._reset_hour)
        decision = await self._gate.reserve(account_id, risk_c, day.isoformat())
        if decision.reason == NO_STATE:
            await self._reconciler.ensure(account_id)
            decision = await self._gate.reserve(account_id, risk_c, day.isoformat())
        if decision.reason == STALE_DAY:
            await self._daily.roll_account(account_id, day)
            decision = await self._gate.reserve(account_id, risk_c, day.isoformat())
        return decision

    async def _record_rejection(
        self,
        account_id: int,
        symbol: str,
        req: OpenOrder,
        decision: Decision,
        risk_c: int,
        now: datetime,
    ) -> Order:
        order = Order(
            account_id=account_id,
            client_order_id=req.client_order_id,
            symbol=symbol,
            side=req.side.value,
            intent=OrderIntent.OPEN.value,
            qty=req.qty,
            stop_price=req.stop_price,
            status=OrderStatus.REJECTED.value,
            reject_reason=decision.reason,
            risk_cents=risk_c,
            created_at=now,
        )
        try:
            async with self._sessions.begin() as session:
                session.add(order)
        except IntegrityError:
            async with self._sessions() as session:
                existing = await orders_repo.get_by_client_id(
                    session, account_id, req.client_order_id
                )
                if existing is None:
                    raise
                return existing
        return order

    # ----------------------------------------------------------------- close
    async def close_position(
        self,
        account_id: int,
        position_id: int,
        *,
        client_order_id: str,
        reason: CloseReason = CloseReason.MANUAL,
        price: Decimal | None = None,
        flatten_on_breach: bool = True,
        prices: Mapping[str, Decimal] | None = None,
    ) -> OrderOutcome:
        now = self._clock.now()
        async with self._sessions.begin() as session:
            position = await positions_repo.lock_for_close(session, account_id, position_id)
            # Checked after taking the row lock, so a retried request sees the first result.
            existing = await orders_repo.get_by_client_id(session, account_id, client_order_id)
            if existing is not None:
                return await self._outcome(session, existing, duplicate=True)
            if position is None:
                raise PositionNotFound(f"position {position_id} not found")
            if position.closed_at is not None:
                raise PositionAlreadyClosed(f"position {position_id} is already closed")

            exit_price = (
                price if price is not None else (await self._prices.latest(position.symbol)).price
            )
            side = PositionSide(position.side)
            pnl = realized_pnl(side, position.qty, position.entry_price, exit_price)
            position.closed_at = now
            position.exit_price = exit_price
            position.realized_pnl = pnl
            position.close_reason = reason.value
            close_side = closing_side(side)
            order = Order(
                account_id=account_id,
                client_order_id=client_order_id,
                symbol=position.symbol,
                side=close_side.value,
                intent=OrderIntent.CLOSE.value,
                qty=position.qty,
                position_id=position.id,
                status=OrderStatus.FILLED.value,
                reason=reason.value,
                risk_cents=0,
                created_at=now,
            )
            session.add(order)
            await session.flush()
            fill = Fill(
                order_id=order.id,
                account_id=account_id,
                position_id=position.id,
                symbol=position.symbol,
                side=close_side.value,
                intent=OrderIntent.CLOSE.value,
                price=exit_price,
                qty=position.qty,
                realized_pnl=pnl,
                filled_at=now,
            )
            session.add(fill)
            await session.flush()
            risk_c = position.risk_cents

        result = await self._gate.apply_close(account_id, risk_c, to_cents(pnl))
        await self._events.publish(account_id, fill_event(fill, position))
        log.info(
            "position closed",
            extra={
                "account_id": account_id,
                "position_id": position_id,
                "reason": reason.value,
                "realized_pnl": str(pnl),
            },
        )
        if result is None:
            await self._reconciler.rebuild(account_id)  # Postgres already has this close
        elif result.newly_locked:
            await self._on_breach(
                account_id, LockReason(result.breach), flatten=flatten_on_breach, prices=prices
            )
        return OrderOutcome(order=order, fill=fill, position=position)

    async def flatten(
        self,
        account_id: int,
        reason: CloseReason = CloseReason.FLATTEN,
        prices: Mapping[str, Decimal] | None = None,
    ) -> int:
        """Close every open position of an account. Returns how many were closed."""
        async with self._sessions() as session:
            positions = list(await positions_repo.open_for_account(session, account_id))
        closed = 0
        for position in positions:
            try:
                await self.close_position(
                    account_id,
                    position.id,
                    client_order_id=f"flatten-{position.id}",
                    reason=reason,
                    price=prices.get(position.symbol) if prices else None,
                    flatten_on_breach=False,
                )
                closed += 1
            except (PositionAlreadyClosed, PositionNotFound):
                continue
            except DomainError as exc:
                log.warning(
                    "could not flatten position",
                    extra={"position_id": position.id, "error": exc.code},
                )
        return closed

    async def lock_account(
        self,
        account_id: int,
        reason: LockReason,
        *,
        flatten: bool = True,
        prices: Mapping[str, Decimal] | None = None,
    ) -> bool:
        """Lock from outside a close (the monitor saw floating equity break a limit)."""
        changed = await self._gate.lock(account_id, reason.value)
        if changed:
            await self._on_breach(account_id, reason, flatten=flatten, prices=prices)
        return changed

    async def _on_breach(
        self,
        account_id: int,
        reason: LockReason,
        *,
        flatten: bool,
        prices: Mapping[str, Decimal] | None = None,
    ) -> None:
        async with self._sessions.begin() as session:
            await accounts_repo.lock(session, account_id, reason, self._clock.now())
        status = status_for_lock(reason)
        await self._events.publish(account_id, account_event(status.value, reason.value))
        log.warning("account locked", extra={"account_id": account_id, "reason": reason.value})
        if flatten:
            await self.flatten(account_id, CloseReason.FLATTEN, prices=prices)

    # --------------------------------------------------------------- helpers
    async def _outcome(
        self, session: AsyncSession, order: Order, *, duplicate: bool
    ) -> OrderOutcome:
        fill = await orders_repo.fill_for_order(session, order.id)
        position = (
            await session.get(Position, order.position_id)
            if order.position_id is not None
            else None
        )
        return OrderOutcome(order=order, fill=fill, position=position, duplicate=duplicate)
