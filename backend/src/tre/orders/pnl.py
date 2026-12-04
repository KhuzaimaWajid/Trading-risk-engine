from __future__ import annotations

from decimal import Decimal

from tre.domain.enums import PositionSide
from tre.money import money


def unrealized_pnl(side: PositionSide, qty: Decimal, entry: Decimal, price: Decimal) -> Decimal:
    diff = price - entry if side is PositionSide.LONG else entry - price
    return diff * qty


def realized_pnl(side: PositionSide, qty: Decimal, entry: Decimal, exit_price: Decimal) -> Decimal:
    """P&L of a closed position, rounded to cents."""
    return money(unrealized_pnl(side, qty, entry, exit_price))
