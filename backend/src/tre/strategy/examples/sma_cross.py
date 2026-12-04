"""Example strategy: moving-average crossover on one-second samples.

It exists to exercise the engine (entries, reversals, stops, risk rejections), not to
make money. Every entry carries a stop a fixed percentage away, because the risk engine
reserves risk from the stop distance.
"""

from __future__ import annotations

from collections import deque
from decimal import Decimal
from itertools import islice
from typing import ClassVar

from tre.clock import to_ms
from tre.domain.enums import PositionSide, Side
from tre.domain.tick import Tick
from tre.strategy.base import CloseSignal, Context, OpenSignal, Signal, Strategy

CENT = Decimal("0.01")


class SmaCross(Strategy):
    name: ClassVar[str] = "sma_cross"

    def __init__(
        self,
        fast: int = 30,
        slow: int = 120,
        qty: Decimal = Decimal("0.05"),
        stop_pct: Decimal = Decimal("0.25"),
        sample_ms: int = 1000,
    ) -> None:
        if fast >= slow:
            raise ValueError("fast must be shorter than slow")
        self._fast = fast
        self._slow = slow
        self._qty = qty
        self._stop_frac = stop_pct / 100
        self._sample_ms = sample_ms
        self._prices: deque[Decimal] = deque(maxlen=slow)
        self._last_sample_ms: int | None = None
        self._prev_diff: Decimal | None = None

    def on_tick(self, tick: Tick, ctx: Context) -> list[Signal]:
        now_ms = to_ms(tick.ts)
        if self._last_sample_ms is not None and now_ms - self._last_sample_ms < self._sample_ms:
            return []
        self._last_sample_ms = now_ms
        self._prices.append(tick.price)
        if len(self._prices) < self._slow:
            return []

        slow = sum(self._prices, Decimal(0)) / self._slow
        recent = islice(self._prices, self._slow - self._fast, self._slow)
        fast = sum(recent, Decimal(0)) / self._fast
        diff, prev = fast - slow, self._prev_diff
        self._prev_diff = diff
        if prev is None or ctx.locked:
            return []

        if prev <= 0 < diff:
            want = PositionSide.LONG
        elif prev >= 0 > diff:
            want = PositionSide.SHORT
        else:
            return []

        mine = [p for p in ctx.positions if p.symbol == tick.symbol]
        signals: list[Signal] = [CloseSignal(p.id, "reverse") for p in mine if p.side is not want]
        if not any(p.side is want for p in mine):
            if want is PositionSide.LONG:
                stop = (tick.price * (1 - self._stop_frac)).quantize(CENT)
                signals.append(OpenSignal(Side.BUY, self._qty, stop, "cross-up"))
            else:
                stop = (tick.price * (1 + self._stop_frac)).quantize(CENT)
                signals.append(OpenSignal(Side.SELL, self._qty, stop, "cross-down"))
        return signals
