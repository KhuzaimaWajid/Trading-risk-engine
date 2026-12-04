import pytest

from support import D
from tre.domain.enums import PositionSide
from tre.domain.errors import InvalidOrder
from tre.risk.rules import limit_cents, order_risk_cents, stop_triggered, validate_stop

LONG, SHORT = PositionSide.LONG, PositionSide.SHORT


def test_long_stop_must_be_below_the_price() -> None:
    validate_stop(LONG, D("100"), D("99"))
    with pytest.raises(InvalidOrder):
        validate_stop(LONG, D("100"), D("100"))
    with pytest.raises(InvalidOrder):
        validate_stop(LONG, D("100"), D("101"))


def test_short_stop_must_be_above_the_price() -> None:
    validate_stop(SHORT, D("100"), D("101"))
    with pytest.raises(InvalidOrder):
        validate_stop(SHORT, D("100"), D("99"))


def test_stop_must_be_positive() -> None:
    with pytest.raises(InvalidOrder):
        validate_stop(LONG, D("100"), D("0"))


def test_risk_is_quantity_times_stop_distance() -> None:
    assert order_risk_cents(D("1"), D("97412.50"), D("96812.50")) == 60_000


def test_risk_rounds_up_to_the_cent() -> None:
    assert order_risk_cents(D("0.333"), D("100"), D("99")) == 34  # 33.3 cents -> 34


def test_stop_triggers_at_or_through_the_stop() -> None:
    assert stop_triggered(LONG, D("99"), D("99"))
    assert stop_triggered(LONG, D("99"), D("95"))
    assert not stop_triggered(LONG, D("99"), D("99.01"))
    assert stop_triggered(SHORT, D("101"), D("101"))
    assert not stop_triggered(SHORT, D("101"), D("100.99"))


def test_limit_in_cents() -> None:
    assert limit_cents(D("100000"), D("5")) == 500_000
