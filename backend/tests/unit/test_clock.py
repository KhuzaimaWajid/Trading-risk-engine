from datetime import UTC, date, datetime, timedelta

import pytest

from tre.clock import FixedClock, from_ms, next_reset, to_ms, trading_day


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)  # type: ignore[misc]


def test_midnight_reset() -> None:
    assert trading_day(utc(2026, 12, 3, 23, 59, 59), 0) == date(2026, 12, 3)
    assert trading_day(utc(2026, 12, 4, 0, 0, 0), 0) == date(2026, 12, 4)


def test_reset_at_a_late_hour() -> None:
    assert trading_day(utc(2026, 12, 3, 21, 59, 59), 22) == date(2026, 12, 2)
    assert trading_day(utc(2026, 12, 3, 22, 0, 0), 22) == date(2026, 12, 3)


@pytest.mark.parametrize("minutes", range(-5, 6))
def test_minutes_around_the_reset(minutes: int) -> None:
    moment = utc(2026, 12, 4) + timedelta(minutes=minutes)
    expected = date(2026, 12, 3) if minutes < 0 else date(2026, 12, 4)
    assert trading_day(moment, 0) == expected


def test_next_reset_is_strictly_after() -> None:
    assert next_reset(utc(2026, 12, 3, 23, 59, 59), 0) == utc(2026, 12, 4)
    assert next_reset(utc(2026, 12, 4), 0) == utc(2026, 12, 5)
    assert next_reset(utc(2026, 12, 3, 21, 0), 22) == utc(2026, 12, 3, 22, 0)


def test_naive_datetimes_are_rejected() -> None:
    with pytest.raises(ValueError, match="naive"):
        trading_day(datetime(2026, 12, 3, 12, 0), 0)  # noqa: DTZ001


def test_milliseconds_round_trip() -> None:
    moment = utc(2026, 12, 3, 18, 45, 20, 123000)
    assert from_ms(to_ms(moment)) == moment


def test_fixed_clock_moves_only_when_told() -> None:
    clock = FixedClock(utc(2026, 12, 3, 23, 59, 30))
    assert clock.now() == clock.now()
    clock.advance(30)
    assert clock.now() == utc(2026, 12, 4)
