"""UTC-only time.

Every timestamp in the system is timezone-aware UTC. Code that needs "now" takes a
Clock, so tests can pin the time (for example, the minutes around the daily reset).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Protocol


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


@dataclass
class FixedClock:
    """Test clock: returns the same instant until moved."""

    current: datetime

    def __post_init__(self) -> None:
        self.current = ensure_utc(self.current)

    def now(self) -> datetime:
        return self.current

    def advance(self, seconds: float) -> None:
        self.current += timedelta(seconds=seconds)


def ensure_utc(ts: datetime) -> datetime:
    if ts.tzinfo is None:
        raise ValueError("naive datetime: every timestamp in this system must be UTC-aware")
    return ts.astimezone(UTC)


def trading_day(ts: datetime, reset_hour_utc: int) -> date:
    """The risk day a moment belongs to. Each day starts at reset_hour_utc."""
    return (ensure_utc(ts) - timedelta(hours=reset_hour_utc)).date()


def day_start(day: date, reset_hour_utc: int) -> datetime:
    """The instant a risk day begins."""
    return datetime(day.year, day.month, day.day, tzinfo=UTC) + timedelta(hours=reset_hour_utc)


def next_reset(ts: datetime, reset_hour_utc: int) -> datetime:
    """The first daily reset strictly after ts."""
    return day_start(trading_day(ts, reset_hour_utc), reset_hour_utc) + timedelta(days=1)


def from_ms(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=UTC)


def to_ms(ts: datetime) -> int:
    return int(ensure_utc(ts).timestamp() * 1000)


def now_ms() -> int:
    return to_ms(datetime.now(UTC))
