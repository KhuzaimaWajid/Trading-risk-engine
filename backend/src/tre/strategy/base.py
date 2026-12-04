from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import ClassVar

from tre.domain.enums import PositionSide, Side
from tre.domain.tick import Tick


@dataclass(frozen=True)
class OpenSignal:
    side: Side
    qty: Decimal
    stop_price: Decimal
    tag: str = ""


@dataclass(frozen=True)
class CloseSignal:
    position_id: int
    tag: str = ""


Signal = OpenSignal | CloseSignal


@dataclass(frozen=True)
class PositionView:
    id: int
    symbol: str
    side: PositionSide
    qty: Decimal
    entry_price: Decimal
    stop_price: Decimal


@dataclass(frozen=True)
class Context:
    """What a strategy may look at: the present, never the future."""

    now: datetime
    positions: tuple[PositionView, ...]
    locked: bool


class Strategy(ABC):
    name: ClassVar[str] = "strategy"

    @abstractmethod
    def on_tick(self, tick: Tick, ctx: Context) -> list[Signal]:
        """Called once per trade, in exchange order. Return orders to place now."""
