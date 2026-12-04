"""Process 3, the risk monitor:  uv run python -m tre.risk.monitor

  * executes stop-losses: the first trade at or through a stop closes the position at
    that trade's price (so a fast market can fill below the stop, like real slippage)
  * checks floating equity against both limits and locks + flattens on a breach
  * runs the daily reset at the configured UTC hour
  * on start: creates missing risk state, rolls missed resets, loads open positions

Run exactly one monitor.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import signal
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from tre.config import Settings, get_settings
from tre.db.repositories import accounts as accounts_repo
from tre.db.repositories import positions as positions_repo
from tre.domain.enums import AccountStatus, CloseReason, LockReason, PositionSide
from tre.domain.errors import PositionAlreadyClosed, PositionNotFound
from tre.domain.tick import Tick
from tre.logging_config import setup_logging
from tre.money import to_cents
from tre.orders.pnl import unrealized_pnl
from tre.risk.rules import stop_triggered
from tre.wiring import Services, build_services, close_services

log = logging.getLogger("tre.monitor")


@dataclass(frozen=True)
class WatchedPosition:
    id: int
    account_id: int
    symbol: str
    side: PositionSide
    qty: Decimal
    entry_price: Decimal
    stop_price: Decimal


class RiskMonitor:
    def __init__(
        self,
        services: Services,
        *,
        resync_seconds: float = 30.0,
        equity_check_seconds: float = 0.25,
    ) -> None:
        self._s = services
        self._resync_seconds = resync_seconds
        self._equity_check_seconds = equity_check_seconds
        self._positions: dict[int, WatchedPosition] = {}
        self._locked: set[int] = set()
        self._last_price: dict[str, Decimal] = {}
        self._last_check: dict[int, float] = {}

    async def run(self, stop: asyncio.Event) -> None:
        created = await self._s.reconciler.ensure_all()
        rolled = await self._s.daily.roll_all()
        await self._reload()
        log.info(
            "risk monitor started",
            extra={
                "states_created": created,
                "resets_applied": rolled,
                "open": len(self._positions),
            },
        )
        tasks = [
            asyncio.create_task(self._listen(stop), name="listen"),
            asyncio.create_task(self._s.daily.run(stop), name="daily-reset"),
            asyncio.create_task(self._resync(stop), name="resync"),
        ]
        try:
            await stop.wait()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _reload(self) -> None:
        async with self._s.sessions() as session:
            open_positions = await positions_repo.all_open(session)
            accounts = await accounts_repo.all_accounts(session)
        self._positions = {
            p.id: WatchedPosition(
                id=p.id,
                account_id=p.account_id,
                symbol=p.symbol,
                side=PositionSide(p.side),
                qty=p.qty,
                entry_price=p.entry_price,
                stop_price=p.stop_price,
            )
            for p in open_positions
        }
        self._locked = {a.id for a in accounts if a.status != AccountStatus.ACTIVE}

    async def _resync(self, stop: asyncio.Event) -> None:
        """Reload from Postgres now and then, in case a pub/sub message was missed."""
        while not stop.is_set():
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=self._resync_seconds)
            try:
                await self._reload()
            except Exception:
                log.exception("resync failed")

    async def _listen(self, stop: asyncio.Event) -> None:
        keys = self._s.keys
        while not stop.is_set():
            pubsub = self._s.redis.pubsub()
            try:
                await pubsub.subscribe(*[keys.tick_channel(s) for s in self._s.settings.symbols])
                await pubsub.psubscribe(keys.account_events_pattern())
                while not stop.is_set():
                    msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                    if msg is None:
                        continue
                    data = json.loads(msg["data"])
                    if msg["type"] == "message":
                        await self._on_tick(Tick.from_wire(data))
                    elif msg["type"] == "pmessage":
                        self._on_event(data)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("monitor listener failed; reconnecting")
                await asyncio.sleep(1.0)
            finally:
                await pubsub.aclose()

    def _on_event(self, event: dict[str, Any]) -> None:
        account_id = int(event["account_id"])
        if event.get("type") == "fill":
            position_id = int(event["position_id"])
            pos = event["position"]
            if event["intent"] == "OPEN" and not pos["closed"]:
                self._positions[position_id] = WatchedPosition(
                    id=position_id,
                    account_id=account_id,
                    symbol=str(event["symbol"]),
                    side=PositionSide(pos["side"]),
                    qty=Decimal(pos["qty"]),
                    entry_price=Decimal(pos["entry_price"]),
                    stop_price=Decimal(pos["stop_price"]),
                )
            else:
                self._positions.pop(position_id, None)
        elif event.get("type") == "account":
            if event["status"] == AccountStatus.ACTIVE:
                self._locked.discard(account_id)
            else:
                self._locked.add(account_id)

    async def _on_tick(self, tick: Tick) -> None:
        self._last_price[tick.symbol] = tick.price
        for pos in [p for p in self._positions.values() if p.symbol == tick.symbol]:
            if pos.account_id in self._locked:
                await self._close(pos, CloseReason.FLATTEN, tick.price)
            elif stop_triggered(pos.side, pos.stop_price, tick.price):
                await self._close(pos, CloseReason.STOP, tick.price)
        await self._check_equity(tick.symbol)

    async def _close(self, pos: WatchedPosition, reason: CloseReason, price: Decimal) -> None:
        self._positions.pop(pos.id, None)
        try:
            await self._s.orders.close_position(
                pos.account_id,
                pos.id,
                client_order_id=f"{reason.value.lower()}-{pos.id}",
                reason=reason,
                price=price,
                prices=dict(self._last_price),
            )
        except (PositionAlreadyClosed, PositionNotFound):
            pass
        except Exception:
            log.exception(
                "close failed; will retry on the next trade", extra={"position_id": pos.id}
            )
            self._positions[pos.id] = pos

    async def _check_equity(self, symbol: str) -> None:
        """Floating-equity check. With stops in place this rarely fires; it is the
        safety net for prices that jump past several stops at once."""
        loop_now = asyncio.get_running_loop().time()
        accounts = {p.account_id for p in self._positions.values() if p.symbol == symbol}
        for account_id in accounts - self._locked:
            if loop_now - self._last_check.get(account_id, 0.0) < self._equity_check_seconds:
                continue
            self._last_check[account_id] = loop_now
            book = await self._s.gate.snapshot(account_id)
            if book is None or book.locked:
                continue
            floating = sum(
                (
                    unrealized_pnl(p.side, p.qty, p.entry_price, self._last_price[p.symbol])
                    for p in self._positions.values()
                    if p.account_id == account_id and p.symbol in self._last_price
                ),
                Decimal(0),
            )
            equity_c = book.balance_c + to_cents(floating)
            if book.peak_c - equity_c > book.dd_limit_c:
                reason = LockReason.MAX_DD
            elif book.sod_balance_c - equity_c > book.daily_limit_c:
                reason = LockReason.DAILY
            else:
                continue
            log.warning(
                "floating equity broke a limit",
                extra={"account_id": account_id, "reason": reason.value, "equity_cents": equity_c},
            )
            self._locked.add(account_id)
            await self._s.orders.lock_account(account_id, reason, prices=dict(self._last_price))


async def run(settings: Settings) -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop.set)
    services = build_services(settings, pool_size=5)
    try:
        await RiskMonitor(services).run(stop)
    finally:
        await close_services(services)


def main() -> None:
    settings = get_settings()
    setup_logging(settings.log_level, settings.log_json)
    asyncio.run(run(settings))


if __name__ == "__main__":
    main()
