"""The daily reset at a fixed UTC hour, like a prop firm.

For each account: snapshot the day that ended, set start-of-day balance = balance, and
lift a daily lock (a max-drawdown failure stays). Idempotent: rolling twice to the same
day does nothing, so the API, the monitor and a restart can all trigger it safely.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import date

from tre.clock import Clock, next_reset, trading_day
from tre.db.repositories import accounts as accounts_repo
from tre.db.repositories import snapshots as snapshots_repo
from tre.db.session import SessionFactory
from tre.domain.enums import AccountStatus
from tre.money import from_cents
from tre.orders.events import EventBus, account_event
from tre.risk.gate import RedisRiskGate

log = logging.getLogger(__name__)


class DailyReset:
    def __init__(
        self,
        *,
        sessions: SessionFactory,
        gate: RedisRiskGate,
        events: EventBus,
        reset_hour_utc: int,
        clock: Clock,
    ) -> None:
        self._sessions = sessions
        self._gate = gate
        self._events = events
        self._reset_hour = reset_hour_utc
        self._clock = clock

    async def roll_account(self, account_id: int, day: date | None = None) -> bool:
        target = day or trading_day(self._clock.now(), self._reset_hour)
        result = await self._gate.roll_day(account_id, target.isoformat())
        if not result.rolled:
            return False
        async with self._sessions.begin() as session:
            if result.old_day:
                await snapshots_repo.close_day(
                    session,
                    account_id=account_id,
                    day=date.fromisoformat(result.old_day),
                    start_equity=from_cents(result.sod_c),
                    peak_equity=from_cents(result.peak_c),
                    end_equity=from_cents(result.balance_c),
                )
            await snapshots_repo.open_day(
                session,
                account_id=account_id,
                day=target,
                start_equity=from_cents(result.balance_c),
                peak_equity=from_cents(result.peak_c),
            )
            if result.unlocked:
                await accounts_repo.unlock_daily(session, account_id)
        if result.unlocked:
            await self._events.publish(account_id, account_event(AccountStatus.ACTIVE.value, None))
        log.info(
            "daily reset",
            extra={
                "account_id": account_id,
                "day": target.isoformat(),
                "unlocked": result.unlocked,
            },
        )
        return True

    async def roll_all(self) -> int:
        async with self._sessions() as session:
            accounts = await accounts_repo.all_accounts(session)
        rolled = 0
        for account in accounts:
            try:
                if await self.roll_account(account.id):
                    rolled += 1
            except Exception:
                log.exception("daily reset failed", extra={"account_id": account.id})
        return rolled

    async def run(self, stop: asyncio.Event) -> None:
        """Sleep until each reset, then roll every account."""
        while not stop.is_set():
            now = self._clock.now()
            wait = (next_reset(now, self._reset_hour) - now).total_seconds() + 0.5
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=max(wait, 0.5))
            if stop.is_set():
                break
            rolled = await self.roll_all()
            log.info("daily reset finished", extra={"accounts": rolled})
