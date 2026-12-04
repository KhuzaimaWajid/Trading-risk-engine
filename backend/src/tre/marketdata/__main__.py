"""Run the ingestor:  uv run python -m tre.marketdata"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
from dataclasses import asdict

from tre.config import Settings, get_settings
from tre.db.repositories import ticks as ticks_repo
from tre.db.session import make_engine, make_sessionmaker
from tre.logging_config import setup_logging
from tre.marketdata.binance.source import BinanceSource
from tre.marketdata.publisher import TickPublisher
from tre.marketdata.sequencer import Sequencer
from tre.marketdata.service import IngestorService
from tre.marketdata.source import MarketDataSource
from tre.marketdata.synthetic import SyntheticSource
from tre.marketdata.tick_writer import TickWriter
from tre.redis_store.client import make_redis
from tre.redis_store.keys import Keys

log = logging.getLogger("tre.ingestor")


def build_source(settings: Settings) -> MarketDataSource:
    if settings.market_source == "synthetic":
        return SyntheticSource(rate_per_symbol=settings.synthetic_rate)
    return BinanceSource(settings.binance_ws_url, settings.binance_rest_url)


async def _report(service: IngestorService, stop: asyncio.Event, every: float = 30.0) -> None:
    while not stop.is_set():
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=every)
        log.info("ingest stats", extra=asdict(service.stats))


async def run(settings: Settings) -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop.set)

    keys = Keys(settings.redis_prefix)
    redis = make_redis(settings)
    engine = make_engine(settings, pool_size=2)
    sessions = make_sessionmaker(engine)
    source = build_source(settings)

    # Synthetic trades never go into the ticks table: their ids would collide with
    # real Binance ids for the same symbol.
    record = settings.record_ticks and settings.market_source != "synthetic"
    writer = (
        TickWriter(
            sessions, batch_size=settings.tick_batch_size, flush_seconds=settings.tick_flush_seconds
        )
        if record
        else None
    )
    sequencer = Sequencer()
    if record:
        async with sessions() as session:
            for symbol, last_id in (
                await ticks_repo.max_trade_ids(session, settings.symbols)
            ).items():
                sequencer.seed(symbol, last_id)

    service = IngestorService(
        source=source,
        symbols=settings.symbols,
        publisher=TickPublisher(redis, keys),
        writer=writer,
        sequencer=sequencer,
        max_gap_pages=settings.max_gap_fill_pages,
    )

    tasks = [
        asyncio.create_task(service.run(stop), name="ingest"),
        asyncio.create_task(_report(service, stop), name="stats"),
    ]
    if writer is not None:
        tasks.append(asyncio.create_task(writer.run(stop), name="writer"))

    def _on_done(task: asyncio.Task[None]) -> None:
        if not task.cancelled() and task.exception() is not None:
            log.error("task crashed; stopping", exc_info=task.exception())
            stop.set()

    for task in tasks:
        task.add_done_callback(_on_done)

    log.info(
        "ingestor started",
        extra={"source": source.name, "symbols": settings.symbols, "record_ticks": record},
    )
    try:
        await stop.wait()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if writer is not None:
            await writer.flush()
        await source.aclose()
        await redis.aclose()
        await engine.dispose()
        log.info("ingestor stopped", extra=asdict(service.stats))


def main() -> None:
    settings = get_settings()
    setup_logging(settings.log_level, settings.log_json)
    asyncio.run(run(settings))


if __name__ == "__main__":
    main()
