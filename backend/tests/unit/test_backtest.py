"""Backtest engine: deterministic, same risk rules as live, stops fill like live."""

import asyncio
import math
from typing import ClassVar

from support import D, make_tick
from tre.domain.enums import Side
from tre.domain.tick import Tick
from tre.strategy.base import Context, OpenSignal, Signal, Strategy
from tre.strategy.examples.sma_cross import SmaCross
from tre.strategy.report import BacktestReport, build_report
from tre.strategy.runner import list_feed, run_strategy
from tre.strategy.sim import SimExecutor


class Scripted(Strategy):
    """Places pre-planned orders on given trade ids."""

    name: ClassVar[str] = "scripted"

    def __init__(self, plan: dict[int, list[Signal]]) -> None:
        self._plan = plan

    def on_tick(self, tick: Tick, ctx: Context) -> list[Signal]:
        return self._plan.get(tick.trade_id, [])


def sim(daily_pct: str = "5", dd_pct: str = "10") -> SimExecutor:
    return SimExecutor(
        starting_balance=D("100000"), daily_loss_pct=D(daily_pct), max_drawdown_pct=D(dd_pct)
    )


def run(strategy: Strategy, ticks: list[Tick], executor: SimExecutor) -> BacktestReport:
    stats = asyncio.run(run_strategy(list_feed(ticks), strategy, executor))
    return build_report(
        executor,
        strategy=strategy.name,
        symbol="BTCUSDT",
        start=ticks[0].ts,
        end=ticks[-1].ts,
        ticks=stats.ticks,
    )


def wave(n: int = 6000) -> list[Tick]:
    """Deterministic price path with swings big enough for the example strategy to trade."""
    ticks = []
    for i in range(n):
        price = 97000 + 400 * math.sin(i / 300) + 60 * math.sin(i / 37)
        ticks.append(make_tick(i + 1, f"{price:.2f}", seconds=i * 0.5))
    return ticks


def test_same_input_gives_identical_results() -> None:
    ticks = wave()
    first = run(SmaCross(fast=10, slow=40, qty=D("0.5"), stop_pct=D("0.2")), ticks, sim())
    second = run(SmaCross(fast=10, slow=40, qty=D("0.5"), stop_pct=D("0.2")), ticks, sim())
    assert first.trades > 0
    assert first.fingerprint == second.fingerprint
    assert first.to_dict() == second.to_dict()


def test_different_input_gives_a_different_fingerprint() -> None:
    ticks = wave()
    shifted = [
        t.model_copy(update={"price": t.price + 150}) if t.trade_id > 3000 else t for t in ticks
    ]
    a = run(SmaCross(fast=10, slow=40, qty=D("0.5"), stop_pct=D("0.2")), ticks, sim())
    b = run(SmaCross(fast=10, slow=40, qty=D("0.5"), stop_pct=D("0.2")), shifted, sim())
    assert a.fingerprint != b.fingerprint


def test_stop_fills_at_the_first_trade_through_it() -> None:
    # The concept-video trade: long 1 BTC at 97,412.50, stop 96,812.50, market gaps to 96,150.
    ticks = [
        make_tick(1, "97412.50"),
        make_tick(2, "97000.00", seconds=1),
        make_tick(3, "96818.40", seconds=2),
        make_tick(4, "96150.00", seconds=3),
        make_tick(5, "96100.00", seconds=4),
    ]
    executor = sim()
    run(Scripted({1: [OpenSignal(Side.BUY, D("1"), D("96812.50"))]}), ticks, executor)
    [trade] = executor.trades
    assert (trade.exit_price, trade.reason, trade.realized_pnl) == (
        D("96150.00"),
        "STOP",
        D("-1262.50"),
    )


def test_order_bigger_than_the_room_is_rejected() -> None:
    executor = sim(daily_pct="1")  # $1,000 daily limit
    plan = {1: [OpenSignal(Side.BUY, D("1"), D("98800"))]}  # risk $1,200
    report = run(
        Scripted(plan), [make_tick(1, "100000"), make_tick(2, "100010", seconds=1)], executor
    )
    assert report.trades == 0
    assert [r.reason for r in executor.rejections] == ["DAILY_LIMIT"]


def test_breach_locks_flattens_and_blocks_until_the_next_day() -> None:
    executor = sim(daily_pct="1")  # $1,000 daily limit
    plan = {
        1: [OpenSignal(Side.BUY, D("1"), D("99500")), OpenSignal(Side.BUY, D("1"), D("99600"))],
        3: [OpenSignal(Side.BUY, D("0.1"), D("97000"))],  # same day, after the breach
        4: [OpenSignal(Side.BUY, D("0.1"), D("97000"))],  # next day
    }
    ticks = [
        make_tick(1, "100000"),
        make_tick(2, "98000", seconds=1),  # gaps through both stops
        make_tick(3, "98100", seconds=2),
        make_tick(4, "98200", seconds=24 * 3600),
    ]
    report = run(Scripted(plan), ticks, executor)
    assert [t.reason for t in executor.trades] == ["STOP", "FLATTEN"]
    assert [reason for _, reason in executor.breaches] == ["DAILY"]
    assert [r.reason for r in executor.rejections] == ["LOCKED"]
    assert len(executor.positions) == 1  # the next-day order was accepted
    assert report.breaches == 1
