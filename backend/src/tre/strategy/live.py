"""Live executor: a strategy's signals go to the real order engine for one account.
Stops, limits and the daily reset are handled by the risk monitor, exactly as they are
for a person clicking in the dashboard."""

from __future__ import annotations

import logging
import time
import uuid

from tre.db.repositories import positions as positions_repo
from tre.db.session import SessionFactory
from tre.domain.enums import CloseReason, PositionSide
from tre.domain.errors import DomainError
from tre.domain.orders import OpenOrder
from tre.domain.tick import Tick
from tre.orders.service import OrderService
from tre.strategy.base import CloseSignal, Context, PositionView, Signal

log = logging.getLogger(__name__)


class LiveExecutor:
    def __init__(
        self,
        orders: OrderService,
        sessions: SessionFactory,
        *,
        account_id: int,
        strategy_name: str,
        refresh_seconds: float = 1.0,
    ) -> None:
        self._orders = orders
        self._sessions = sessions
        self._account_id = account_id
        self._name = strategy_name
        self._refresh_seconds = refresh_seconds
        self._positions: tuple[PositionView, ...] = ()
        self._refreshed_at = 0.0

    async def on_tick(self, tick: Tick) -> None:
        if time.monotonic() - self._refreshed_at >= self._refresh_seconds:
            await self._refresh()

    async def _refresh(self) -> None:
        async with self._sessions() as session:
            rows = await positions_repo.open_for_account(session, self._account_id)
        self._positions = tuple(
            PositionView(
                id=p.id,
                symbol=p.symbol,
                side=PositionSide(p.side),
                qty=p.qty,
                entry_price=p.entry_price,
                stop_price=p.stop_price,
            )
            for p in rows
        )
        self._refreshed_at = time.monotonic()

    def context(self, tick: Tick) -> Context:
        return Context(now=tick.ts, positions=self._positions, locked=False)

    def _client_id(self) -> str:
        return f"{self._name}-{uuid.uuid4().hex[:20]}"

    async def execute(self, signal: Signal, tick: Tick) -> None:
        try:
            if isinstance(signal, CloseSignal):
                await self._orders.close_position(
                    self._account_id,
                    signal.position_id,
                    client_order_id=self._client_id(),
                    reason=CloseReason.STRATEGY,
                )
            else:
                await self._orders.open_position(
                    self._account_id,
                    OpenOrder(
                        symbol=tick.symbol,
                        side=signal.side,
                        qty=signal.qty,
                        stop_price=signal.stop_price,
                        client_order_id=self._client_id(),
                    ),
                )
        except DomainError as exc:
            log.info("signal not executed", extra={"error": exc.code, "message": exc.message})
        await self._refresh()
