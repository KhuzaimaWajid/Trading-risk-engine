from __future__ import annotations

from enum import StrEnum


class Side(StrEnum):
    BUY = "BUY"
    SELL = "SELL"


class PositionSide(StrEnum):
    LONG = "LONG"
    SHORT = "SHORT"


class OrderIntent(StrEnum):
    OPEN = "OPEN"
    CLOSE = "CLOSE"


class OrderStatus(StrEnum):
    FILLED = "FILLED"
    REJECTED = "REJECTED"


class AccountStatus(StrEnum):
    ACTIVE = "ACTIVE"
    LOCKED = "LOCKED"  # daily loss limit hit; unlocks at the next daily reset
    FAILED = "FAILED"  # max drawdown hit; permanent, like a failed prop challenge


class LockReason(StrEnum):
    DAILY = "DAILY"
    MAX_DD = "MAX_DD"


class CloseReason(StrEnum):
    MANUAL = "MANUAL"
    STOP = "STOP"
    FLATTEN = "FLATTEN"
    STRATEGY = "STRATEGY"


def position_side_for(side: Side) -> PositionSide:
    """A BUY opens a long, a SELL opens a short."""
    return PositionSide.LONG if side is Side.BUY else PositionSide.SHORT


def closing_side(side: PositionSide) -> Side:
    """The order side that closes a position."""
    return Side.SELL if side is PositionSide.LONG else Side.BUY


def status_for_lock(reason: str) -> AccountStatus:
    if reason == LockReason.MAX_DD:
        return AccountStatus.FAILED
    if reason == LockReason.DAILY:
        return AccountStatus.LOCKED
    return AccountStatus.ACTIVE
