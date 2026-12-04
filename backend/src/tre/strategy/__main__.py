"""Strategy CLI.

uv run python -m tre.strategy backtest --symbol BTCUSDT --start 2026-11-01T00:00Z --end 2026-11-01T06:00Z
uv run python -m tre.strategy replay   --symbol BTCUSDT --start ... --end ...   (runs twice, compares)
uv run python -m tre.strategy live     --account-id 1 --symbol BTCUSDT
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from tre.config import Settings, get_settings
from tre.db.session import make_engine, make_sessionmaker
from tre.logging_config import setup_logging
from tre.strategy.examples import STRATEGIES
from tre.strategy.feeds import live_feed, recorded_feed
from tre.strategy.live import LiveExecutor
from tre.strategy.report import BacktestReport, build_report
from tre.strategy.runner import run_strategy
from tre.strategy.sim import SimExecutor
from tre.wiring import build_services, close_services

log = logging.getLogger("tre.strategy")


def _when(text: str) -> datetime:
    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


async def backtest(settings: Settings, args: argparse.Namespace) -> BacktestReport:
    engine = make_engine(settings, pool_size=1)
    try:
        sessions = make_sessionmaker(engine)
        sim = SimExecutor(
            starting_balance=Decimal(args.balance),
            daily_loss_pct=Decimal(args.daily_pct),
            max_drawdown_pct=Decimal(args.dd_pct),
            reset_hour_utc=settings.daily_reset_hour_utc,
        )
        strategy = STRATEGIES[args.strategy]()
        feed = recorded_feed(sessions, args.symbol.upper(), args.start, args.end)
        stats = await run_strategy(feed, strategy, sim)
        return build_report(
            sim,
            strategy=args.strategy,
            symbol=args.symbol.upper(),
            start=args.start,
            end=args.end,
            ticks=stats.ticks,
        )
    finally:
        await engine.dispose()


async def replay(settings: Settings, args: argparse.Namespace) -> int:
    first = await backtest(settings, args)
    second = await backtest(settings, args)
    same = first.fingerprint == second.fingerprint
    print(
        json.dumps(
            {"run_1": first.to_dict(), "run_2": second.to_dict(), "identical": same}, indent=2
        )
    )
    return 0 if same else 1


async def live(settings: Settings, args: argparse.Namespace) -> None:
    services = build_services(settings, pool_size=2)
    try:
        executor = LiveExecutor(
            services.orders,
            services.sessions,
            account_id=args.account_id,
            strategy_name=args.strategy,
        )
        strategy = STRATEGIES[args.strategy]()
        log.info("live strategy started", extra={"account_id": args.account_id})
        await run_strategy(
            live_feed(services.redis, services.keys, args.symbol.upper()), strategy, executor
        )
    finally:
        await close_services(services)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tre.strategy")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("backtest", "replay"):
        p = sub.add_parser(name)
        p.add_argument("--symbol", default="BTCUSDT")
        p.add_argument("--start", type=_when, required=True)
        p.add_argument("--end", type=_when, required=True)
        p.add_argument("--strategy", choices=sorted(STRATEGIES), default="sma_cross")
        p.add_argument("--balance", default="100000")
        p.add_argument("--daily-pct", default="5")
        p.add_argument("--dd-pct", default="10")
        p.add_argument("--out", type=Path, help="write the report as JSON here")
    p = sub.add_parser("live")
    p.add_argument("--account-id", type=int, required=True)
    p.add_argument("--symbol", default="BTCUSDT")
    p.add_argument("--strategy", choices=sorted(STRATEGIES), default="sma_cross")
    args = parser.parse_args(argv)

    settings = get_settings()
    setup_logging(settings.log_level, settings.log_json)
    if args.command == "backtest":
        report = asyncio.run(backtest(settings, args))
        text = json.dumps(report.to_dict(), indent=2)
        if args.out:
            args.out.write_text(text, encoding="utf-8")
        print(text)
        return 0
    if args.command == "replay":
        return asyncio.run(replay(settings, args))
    asyncio.run(live(settings, args))
    return 0


if __name__ == "__main__":
    sys.exit(main())
