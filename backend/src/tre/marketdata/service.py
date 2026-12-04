"""The ingest loop: connect, check every trade, fill gaps, publish, save, reconnect."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from tre.domain.tick import Tick
from tre.marketdata.backoff import Backoff
from tre.marketdata.sequencer import Sequencer, Verdict
from tre.marketdata.source import PAGE_SIZE, MarketDataSource, SourceBlocked

log = logging.getLogger(__name__)


class TickSink(Protocol):
    """Where accepted trades go: TickPublisher (Redis) and TickWriter (Postgres)."""

    async def publish(self, ticks: Sequence[Tick]) -> None: ...


class TickStore(Protocol):
    async def add(self, ticks: Sequence[Tick]) -> None: ...


@dataclass
class IngestStats:
    received: int = 0
    published: int = 0
    duplicates: int = 0
    gaps: int = 0
    gap_filled: int = 0
    gaps_skipped: int = 0
    reconnects: int = 0


class IngestorService:
    def __init__(
        self,
        *,
        source: MarketDataSource,
        symbols: Sequence[str],
        publisher: TickSink,
        writer: TickStore | None,
        sequencer: Sequencer,
        backoff: Backoff | None = None,
        max_gap_pages: int = 10,
        blocked_retry_seconds: float = 60.0,
    ) -> None:
        self._source = source
        self._symbols = list(symbols)
        self._publisher = publisher
        self._writer = writer
        self._seq = sequencer
        self._backoff = backoff or Backoff()
        self._max_gap_pages = max_gap_pages
        self._blocked_retry = blocked_retry_seconds
        self.stats = IngestStats()

    async def run(self, stop: asyncio.Event) -> None:
        """Run until stop is set (or the task is cancelled). Never returns on errors."""
        while not stop.is_set():
            delay: float
            try:
                first = True
                async with contextlib.aclosing(self._source.stream(self._symbols)) as stream:
                    async for tick in stream:
                        if first:
                            first = False
                            self._backoff.reset()  # healthy connection: start over
                        await self.handle(tick)
                if not stop.is_set():
                    log.warning("market data stream ended")
                delay = self._backoff.next_delay()
            except SourceBlocked as exc:
                log.error(str(exc))
                delay = self._blocked_retry
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("market data stream failed")
                delay = self._backoff.next_delay()
            if stop.is_set():
                break
            self.stats.reconnects += 1
            log.info(
                "reconnecting",
                extra={"in_seconds": round(delay, 2), "attempt": self._backoff.attempts},
            )
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=delay)

    async def handle(self, tick: Tick) -> None:
        self.stats.received += 1
        check = self._seq.check(tick.symbol, tick.trade_id)
        if check.verdict is Verdict.DUPLICATE:
            self.stats.duplicates += 1
            return
        if (
            check.verdict is Verdict.GAP
            and check.missing_from is not None
            and check.missing_to is not None
        ):
            self.stats.gaps += 1
            await self._fill_gap(tick.symbol, check.missing_from, check.missing_to)
        await self._emit([tick])

    async def _emit(self, ticks: Sequence[Tick]) -> None:
        fresh: list[Tick] = []
        for tick in ticks:
            if self._seq.check(tick.symbol, tick.trade_id).verdict is Verdict.DUPLICATE:
                continue
            self._seq.mark(tick.symbol, tick.trade_id)
            fresh.append(tick)
        if not fresh:
            return
        await self._publisher.publish(fresh)
        self.stats.published += len(fresh)
        if self._writer is not None:
            await self._writer.add(fresh)

    async def _fill_gap(self, symbol: str, first_missing: int, last_missing: int) -> None:
        missing = last_missing - first_missing + 1
        if missing > self._max_gap_pages * PAGE_SIZE:
            self.stats.gaps_skipped += 1
            log.warning(
                "gap too large to fill; skipping it",
                extra={"symbol": symbol, "missing": missing},
            )
            return
        next_id, filled = first_missing, 0
        for _ in range(self._max_gap_pages):
            try:
                batch = await self._source.fetch_since(symbol, next_id, PAGE_SIZE)
            except SourceBlocked:
                raise
            except Exception:
                log.exception("gap fill request failed", extra={"symbol": symbol})
                break
            batch = [t for t in batch if first_missing <= t.trade_id <= last_missing]
            if not batch:
                break
            await self._emit(batch)
            filled += len(batch)
            next_id = batch[-1].trade_id + 1
            if next_id > last_missing:
                break
        self.stats.gap_filled += filled
        log.info("gap filled", extra={"symbol": symbol, "missing": missing, "filled": filled})
