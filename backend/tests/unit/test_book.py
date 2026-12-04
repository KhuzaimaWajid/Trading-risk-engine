"""The risk ledger's rules. The Lua scripts must behave exactly like this class
(checked in tests/integration/test_lua_matches_book.py)."""

from typing import Any

from tre.risk.book import (
    DAILY_LIMIT,
    LOCK_DAILY,
    LOCK_MAX_DD,
    LOCKED,
    MAX_DRAWDOWN,
    STALE_DAY,
    RiskBook,
)

DAY = "2026-12-03"


def book(**overrides: Any) -> RiskBook:
    # start of day $100,600, balance $96,800 (lost $3,800 today), peak $101,240
    fields: dict[str, Any] = {
        "day": DAY,
        "sod_balance_c": 10_060_000,
        "balance_c": 9_680_000,
        "peak_c": 10_124_000,
        "daily_limit_c": 500_000,  # $5,000
        "dd_limit_c": 1_000_000,  # $10,000
    }
    fields.update(overrides)
    return RiskBook(**fields)


def test_order_within_room_is_reserved() -> None:
    b = book()  # daily room: 5,000 - 3,800 = $1,200
    decision = b.reserve(60_000, DAY)
    assert decision.ok
    assert b.committed_c == 60_000
    assert decision.room_c == 60_000  # $600 left


def test_order_bigger_than_the_daily_room_is_rejected() -> None:
    b = book(committed_c=60_000)  # $600 left
    decision = b.reserve(90_000, DAY)  # the $900 order from the concept video
    assert not decision.ok
    assert decision.reason == DAILY_LIMIT
    assert decision.room_c == 60_000
    assert b.committed_c == 60_000  # nothing reserved


def test_order_bigger_than_the_drawdown_room_is_rejected() -> None:
    b = book(daily_limit_c=10**9)  # drawdown room: 10,000 - (101,240 - 96,800) = $5,560
    decision = b.reserve(600_000, DAY)
    assert decision.reason == MAX_DRAWDOWN
    assert decision.room_c == 556_000


def test_exactly_the_room_is_allowed_one_cent_more_is_not() -> None:
    b = book()
    assert b.reserve(120_000, DAY).ok
    assert not b.reserve(1, DAY).ok


def test_a_new_day_must_roll_before_anything_else() -> None:
    assert book(locked=LOCK_DAILY).reserve(1, "2026-12-04").reason == STALE_DAY


def test_a_locked_account_rejects_everything() -> None:
    assert book(locked=LOCK_DAILY).reserve(0, DAY).reason == LOCKED


def test_close_releases_risk_and_books_pnl() -> None:
    b = book(committed_c=60_000)
    result = b.apply_close(60_000, -41_250)
    assert (result.balance_c, result.committed_c, result.breach) == (9_638_750, 0, "")
    assert not result.newly_locked


def test_slippage_past_the_stop_breaks_the_daily_limit() -> None:
    # Concept video: $3,800 lost, a $600-risk stop fills $662.50 past its price.
    b = book()
    assert b.reserve(60_000, DAY).ok
    result = b.apply_close(60_000, -126_250)
    assert result.breach == LOCK_DAILY
    assert result.newly_locked
    assert b.locked == LOCK_DAILY
    assert b.sod_balance_c - b.balance_c == 506_250  # $5,062.50 lost > $5,000 limit


def test_max_drawdown_overrides_a_daily_lock_and_is_permanent() -> None:
    b = book(locked=LOCK_DAILY)
    result = b.apply_close(0, -700_000)
    assert result.breach == LOCK_MAX_DD
    assert result.newly_locked
    roll = b.roll_day("2026-12-04")
    assert roll.rolled
    assert not roll.unlocked
    assert b.locked == LOCK_MAX_DD


def test_roll_day_resets_start_of_day_and_lifts_a_daily_lock() -> None:
    b = book(locked=LOCK_DAILY)
    roll = b.roll_day("2026-12-04")
    assert roll.rolled
    assert roll.unlocked
    assert (roll.old_day, roll.sod_c) == (DAY, 10_060_000)
    assert b.sod_balance_c == b.balance_c
    assert b.locked == ""
    assert b.day == "2026-12-04"


def test_roll_day_only_moves_forward() -> None:
    b = book()
    assert not b.roll_day(DAY).rolled
    assert not b.roll_day("2026-12-01").rolled


def test_realized_profit_extends_todays_room() -> None:
    b = book(sod_balance_c=10_000_000, balance_c=10_100_000, peak_c=10_100_000)
    assert b.daily_room_c() == 600_000  # $5,000 limit + $1,000 profit today


def test_fields_round_trip_through_redis_strings() -> None:
    b = book(committed_c=123, locked=LOCK_DAILY)
    as_strings = {k: str(v) for k, v in b.as_fields().items()}
    assert RiskBook.from_fields(as_strings) == b
