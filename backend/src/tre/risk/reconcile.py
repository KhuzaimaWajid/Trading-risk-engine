"""Rebuild an account's Redis risk ledger from Postgres.

Postgres is the record; Redis is the fast copy the Lua scripts work on. If Redis loses
the state (restart without persistence, flush, new account), it is rebuilt from here.

  balance    = starting balance + all realized P&L
  sod        = starting balance + realized P&L closed before today's reset
  peak       = highest balance after any closed trade
  committed  = sum of risk_cents of open positions
"""

from __future__ import annotations

import logging

from tre.clock import Clock, day_start, trading_day
from tre.db.repositories import accounts as accounts_repo
from tre.db.repositories import positions as positions_repo
from tre.db.session import SessionFactory
from tre.domain.enums import AccountStatus, LockReason
from tre.money import to_cents
from tre.risk.book import RiskBook
from tre.risk.gate import RedisRiskGate

log = logging.getLogger(__name__)


class Reconciler:
    def __init__(
        self,
        *,
        sessions: SessionFactory,
        gate: RedisRiskGate,
        reset_hour_utc: int,
        clock: Clock,
    ) -> None:
        self._sessions = sessions
        self._gate = gate
        self._reset_hour = reset_hour_utc
        self._clock = clock

    async def compute(self, account_id: int) -> RiskBook | None:
        now = self._clock.now()
        today = trading_day(now, self._reset_hour)
        async with self._sessions.begin() as session:
            account = await accounts_repo.get(session, account_id)
            if account is None:
                return None
            status, lock_reason = account.status, account.lock_reason
            stale_daily_lock = (
                status == AccountStatus.LOCKED
                and lock_reason == LockReason.DAILY
                and account.locked_at is not None
                and trading_day(account.locked_at, self._reset_hour) < today
            )
            if stale_daily_lock:  # locked on an earlier day and the reset was missed
                await accounts_repo.unlock_daily(session, account_id)
                status, lock_reason = AccountStatus.ACTIVE.value, None
            realized_total = await positions_repo.realized_sum(session, account_id)
            realized_before_today = await positions_repo.realized_sum(
                session, account_id, closed_before=day_start(today, self._reset_hour)
            )
            peak = await positions_repo.peak_running_balance(
                session, account_id, account.starting_balance
            )
            committed = await positions_repo.open_risk_cents(session, account_id)

        balance = account.starting_balance + realized_total
        sod = account.starting_balance + realized_before_today
        return RiskBook(
            day=today.isoformat(),
            sod_balance_c=to_cents(sod),
            balance_c=to_cents(balance),
            peak_c=to_cents(max(peak, balance)),
            daily_limit_c=to_cents(account.daily_loss_limit),
            dd_limit_c=to_cents(account.max_drawdown_limit),
            committed_c=committed,
            locked=(lock_reason or "") if status != AccountStatus.ACTIVE else "",
        )

    async def ensure(self, account_id: int) -> bool:
        """Create the Redis state if it is missing. Never overwrites live state."""
        book = await self.compute(account_id)
        return book is not None and await self._gate.init_state(account_id, book, force=False)

    async def rebuild(self, account_id: int) -> bool:
        """Overwrite the Redis state from Postgres. Run it while no orders are in flight
        for this account (e.g. with the API stopped), or reservations can be lost."""
        book = await self.compute(account_id)
        if book is None:
            return False
        await self._gate.init_state(account_id, book, force=True)
        log.info("risk state rebuilt", extra={"account_id": account_id, **book.as_fields()})
        return True

    async def _all_ids(self) -> list[int]:
        async with self._sessions() as session:
            return [a.id for a in await accounts_repo.all_accounts(session)]

    async def ensure_all(self) -> int:
        created = 0
        for account_id in await self._all_ids():
            if await self.ensure(account_id):
                created += 1
        return created

    async def rebuild_all(self) -> int:
        for account_id in await self._all_ids():
            await self.rebuild(account_id)
        return len(await self._all_ids())
