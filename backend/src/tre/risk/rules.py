"""Pure risk math. No I/O: the live engine and the backtester call the same functions."""

from __future__ import annotations

from decimal import Decimal

from tre.domain.enums import PositionSide
from tre.domain.errors import InvalidOrder
from tre.money import to_cents, to_cents_ceil


def validate_stop(side: PositionSide, price: Decimal, stop: Decimal) -> None:
    """A long's stop must be below the price, a short's above it."""
    if stop <= 0:
        raise InvalidOrder("stop_price must be greater than 0", field="stop_price")
    if side is PositionSide.LONG and stop >= price:
        raise InvalidOrder(
            "a long position's stop-loss must be below the current price",
            field="stop_price",
            price=str(price),
        )
    if side is PositionSide.SHORT and stop <= price:
        raise InvalidOrder(
            "a short position's stop-loss must be above the current price",
            field="stop_price",
            price=str(price),
        )


def order_risk_cents(qty: Decimal, price: Decimal, stop: Decimal) -> int:
    """Worst-case loss if the stop fills exactly at its price, rounded up to cents."""
    return to_cents_ceil(qty * abs(price - stop))


def limit_cents(starting_balance: Decimal, pct: Decimal) -> int:
    return to_cents(starting_balance * pct / Decimal(100))


def stop_triggered(side: PositionSide, stop: Decimal, price: Decimal) -> bool:
    return price <= stop if side is PositionSide.LONG else price >= stop
