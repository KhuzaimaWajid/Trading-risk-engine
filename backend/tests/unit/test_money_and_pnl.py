from support import D
from tre.domain.enums import PositionSide
from tre.money import from_cents, to_cents, to_cents_ceil
from tre.orders.pnl import realized_pnl, unrealized_pnl


def test_to_cents_rounds_half_away_from_zero() -> None:
    assert to_cents(D("1.005")) == 101
    assert to_cents(D("-1.005")) == -101
    assert to_cents(D("-1262.50")) == -126_250


def test_to_cents_ceil_never_rounds_risk_down() -> None:
    assert to_cents_ceil(D("0.001")) == 1
    assert to_cents_ceil(D("600")) == 60_000


def test_from_cents() -> None:
    assert from_cents(-126_250) == D("-1262.50")


def test_realized_pnl_long_and_short() -> None:
    assert realized_pnl(PositionSide.LONG, D("1"), D("97412.50"), D("96150.00")) == D("-1262.50")
    assert realized_pnl(PositionSide.SHORT, D("2"), D("100"), D("90")) == D("20.00")


def test_unrealized_pnl_is_not_rounded() -> None:
    assert unrealized_pnl(PositionSide.LONG, D("0.001"), D("100.004"), D("100.005")) == D(
        "0.000001"
    )
