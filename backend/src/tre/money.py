"""Money helpers.

All prices, quantities and P&L use Decimal. The Redis risk ledger stores whole cents
(integers), because Lua numbers are floating point and integers stay exact.
"""

from __future__ import annotations

from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
ZERO = Decimal(0)


def to_cents(amount: Decimal) -> int:
    """Round half away from zero to whole cents (realized P&L, limits)."""
    return int((amount * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def to_cents_ceil(amount: Decimal) -> int:
    """Round up to whole cents. Used for risk, so we never reserve too little."""
    return int((amount * 100).to_integral_value(rounding=ROUND_CEILING))


def from_cents(cents: int) -> Decimal:
    return (Decimal(cents) / 100).quantize(CENT)


def money(amount: Decimal) -> Decimal:
    """Quantize to cents."""
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)
