from __future__ import annotations

from collections.abc import AsyncIterator, Iterable
from dataclasses import dataclass
from typing import Protocol

from tre.domain.tick import Tick
from tre.strategy.base import Context, Signal, Strategy


class Executor(Protocol):
    async def on_tick(self, tick: Tick) -> None:
        """Mark positions to the new price: stops, limits, daily reset."""
        ...

    def context(self, tick: Tick) -> Context: ...

    async def execute(self, signal: Signal, tick: Tick) -> None: ...


@dataclass
class RunStats:
    ticks: int = 0
    signals: int = 0


async def run_strategy(
    feed: AsyncIterator[Tick],
    strategy: Strategy,
    executor: Executor,
    *,
    max_ticks: int | None = None,
) -> RunStats:
    """The one loop used for backtests, replays and live trading."""
    stats = RunStats()
    async for tick in feed:
        stats.ticks += 1
        await executor.on_tick(tick)  # stops fire before the strategy reacts, like live
        for signal in strategy.on_tick(tick, executor.context(tick)):
            stats.signals += 1
            await executor.execute(signal, tick)
        if max_ticks is not None and stats.ticks >= max_ticks:
            break
    return stats


async def list_feed(ticks: Iterable[Tick]) -> AsyncIterator[Tick]:
    for tick in ticks:
        yield tick
