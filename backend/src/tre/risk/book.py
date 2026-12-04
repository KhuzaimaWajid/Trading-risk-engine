"""The risk ledger for one account, in whole cents.

This class is the specification. The Lua scripts in lua/ implement exactly the same
operations inside Redis (tests/integration/test_lua_matches_book.py checks they agree),
and the backtester uses this class directly.

Fields
  day            current risk day (YYYY-MM-DD); orders for another day must roll first
  sod_balance_c  balance at the start of the day
  balance_c      balance now (realized P&L only)
  peak_c         highest balance ever (for the trailing max drawdown)
  daily_limit_c  daily loss limit, e.g. 5% of the starting balance
  dd_limit_c     max drawdown from the peak, e.g. 10% of the starting balance
  committed_c    sum of open positions' worst-case losses (their reserved risk)
  locked         "" | "DAILY" (until the next reset) | "MAX_DD" (permanent)

The rule: an order is accepted only if, when every open stop (including this order's)
fills at its price, the account still stays within both limits:
  (sod - balance) + committed + risk <= daily_limit
  (peak - balance) + committed + risk <= dd_limit
Floating profit is ignored (conservative); floating loss is already inside committed.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

OK = "OK"
NO_STATE = "NO_STATE"
STALE_DAY = "STALE_DAY"
LOCKED = "LOCKED"
DAILY_LIMIT = "DAILY_LIMIT"
MAX_DRAWDOWN = "MAX_DRAWDOWN"
LOCK_DAILY = "DAILY"
LOCK_MAX_DD = "MAX_DD"


@dataclass(frozen=True)
class Decision:
    ok: bool
    reason: str
    committed_c: int
    room_c: int  # room left after this order (if accepted) or before it (if rejected)


@dataclass(frozen=True)
class CloseResult:
    balance_c: int
    committed_c: int
    peak_c: int
    breach: str  # limit broken after this close: "", "DAILY" or "MAX_DD"
    newly_locked: bool


@dataclass(frozen=True)
class RollResult:
    rolled: bool
    old_day: str
    sod_c: int  # start-of-day balance of the day that ended
    balance_c: int
    peak_c: int
    unlocked: bool


@dataclass
class RiskBook:
    day: str
    sod_balance_c: int
    balance_c: int
    peak_c: int
    daily_limit_c: int
    dd_limit_c: int
    committed_c: int = 0
    locked: str = ""

    def daily_room_c(self) -> int:
        return self.daily_limit_c - (self.sod_balance_c - self.balance_c) - self.committed_c

    def dd_room_c(self) -> int:
        return self.dd_limit_c - (self.peak_c - self.balance_c) - self.committed_c

    def reserve(self, risk_c: int, day: str) -> Decision:
        if risk_c < 0:
            raise ValueError("risk must be >= 0")
        if self.day != day:
            return Decision(False, STALE_DAY, self.committed_c, 0)
        if self.locked:
            return Decision(False, LOCKED, self.committed_c, 0)
        daily_room, dd_room = self.daily_room_c(), self.dd_room_c()
        if risk_c > daily_room:
            return Decision(False, DAILY_LIMIT, self.committed_c, daily_room)
        if risk_c > dd_room:
            return Decision(False, MAX_DRAWDOWN, self.committed_c, dd_room)
        self.committed_c += risk_c
        return Decision(True, OK, self.committed_c, min(daily_room, dd_room) - risk_c)

    def release(self, risk_c: int) -> int:
        self.committed_c = max(0, self.committed_c - risk_c)
        return self.committed_c

    def apply_close(self, risk_c: int, realized_c: int) -> CloseResult:
        self.committed_c = max(0, self.committed_c - risk_c)
        self.balance_c += realized_c
        self.peak_c = max(self.peak_c, self.balance_c)
        breach = ""
        if self.peak_c - self.balance_c > self.dd_limit_c:
            breach = LOCK_MAX_DD
        elif self.sod_balance_c - self.balance_c > self.daily_limit_c:
            breach = LOCK_DAILY
        newly = bool(breach) and self.locked not in (LOCK_MAX_DD, breach)
        if newly:
            self.locked = breach
        return CloseResult(self.balance_c, self.committed_c, self.peak_c, breach, newly)

    def roll_day(self, new_day: str) -> RollResult:
        if new_day <= self.day:
            return RollResult(
                False, self.day, self.sod_balance_c, self.balance_c, self.peak_c, False
            )
        old_day, old_sod = self.day, self.sod_balance_c
        unlocked = self.locked == LOCK_DAILY
        if unlocked:
            self.locked = ""
        self.day = new_day
        self.sod_balance_c = self.balance_c
        return RollResult(True, old_day, old_sod, self.balance_c, self.peak_c, unlocked)

    def lock(self, reason: str) -> bool:
        if self.locked in (LOCK_MAX_DD, reason):
            return False
        if reason == LOCK_DAILY and self.locked:
            return False
        self.locked = reason
        return True

    def as_fields(self) -> dict[str, str | int]:
        return {
            "day": self.day,
            "sod_balance_c": self.sod_balance_c,
            "balance_c": self.balance_c,
            "peak_c": self.peak_c,
            "daily_limit_c": self.daily_limit_c,
            "dd_limit_c": self.dd_limit_c,
            "committed_c": self.committed_c,
            "locked": self.locked,
        }

    @classmethod
    def from_fields(cls, fields: Mapping[str, str]) -> RiskBook:
        return cls(
            day=fields["day"],
            sod_balance_c=int(fields["sod_balance_c"]),
            balance_c=int(fields["balance_c"]),
            peak_c=int(fields["peak_c"]),
            daily_limit_c=int(fields["daily_limit_c"]),
            dd_limit_c=int(fields["dd_limit_c"]),
            committed_c=int(fields.get("committed_c", "0")),
            locked=fields.get("locked", ""),
        )
