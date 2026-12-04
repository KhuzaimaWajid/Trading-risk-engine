"""The ingest loop with a fake exchange: duplicates dropped, gaps filled over REST,
reconnects after the stream ends."""

import asyncio
import contextlib
from collections.abc import AsyncGenerator, Sequence

from support import make_tick
from tre.domain.tick import Tick
from tre.marketdata.backoff import Backoff
from tre.marketdata.sequencer import Sequencer
from tre.marketdata.service import IngestorService


class FakeSource:
    name = "fake"

    def __init__(self, connections: list[list[Tick]], history: list[Tick]) -> None:
        self._connections = connections
        self._history = {t.trade_id: t for t in history}
        self.connects = 0

    async def stream(self, symbols: Sequence[str]) -> AsyncGenerator[Tick]:
        self.connects += 1
        if not self._connections:
            await asyncio.sleep(3600)  # quiet connection; the test cancels us
        for tick in self._connections.pop(0):
            yield tick

    async def fetch_since(self, symbol: str, from_id: int, limit: int = 1000) -> list[Tick]:
        return [self._history[i] for i in sorted(self._history) if i >= from_id][:limit]

    async def aclose(self) -> None:
        return None


class Recorder:
    def __init__(self) -> None:
        self.ticks: list[Tick] = []

    async def publish(self, ticks: Sequence[Tick]) -> None:
        self.ticks.extend(ticks)

    async def add(self, ticks: Sequence[Tick]) -> None:
        self.ticks.extend(ticks)


def run_until(service: IngestorService, sink: Recorder, count: int) -> None:
    async def go() -> None:
        stop = asyncio.Event()
        task = asyncio.create_task(service.run(stop))
        for _ in range(400):
            await asyncio.sleep(0.005)
            if len(sink.ticks) >= count:
                break
        stop.set()
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    asyncio.run(go())


def test_duplicates_dropped_and_gap_filled_across_a_reconnect() -> None:
    history = [make_tick(i, 100 + i) for i in range(1, 21)]
    connections = [
        [history[0], history[1], history[2], history[2]],  # 1, 2, 3, 3 (duplicate)
        [history[1], history[7], history[8]],  # reconnect: 2 (duplicate), 8 (gap 4-7), 9
    ]
    source, published, stored = FakeSource(connections, history), Recorder(), Recorder()
    service = IngestorService(
        source=source,
        symbols=["BTCUSDT"],
        publisher=published,
        writer=stored,
        sequencer=Sequencer(),
        backoff=Backoff(base=0.001, cap=0.001),
        max_gap_pages=2,
    )
    run_until(service, published, 9)

    assert [t.trade_id for t in published.ticks] == list(range(1, 10))
    assert [t.trade_id for t in stored.ticks] == list(range(1, 10))
    assert service.stats.duplicates == 2
    assert service.stats.gaps == 1
    assert service.stats.gap_filled == 4
    assert service.stats.reconnects >= 1


def test_gaps_bigger_than_the_backfill_cap_are_skipped() -> None:
    first, far = make_tick(1, 100), make_tick(5000, 101)
    published = Recorder()
    service = IngestorService(
        source=FakeSource([[first, far]], [first, far]),
        symbols=["BTCUSDT"],
        publisher=published,
        writer=None,
        sequencer=Sequencer(),
        backoff=Backoff(base=0.001, cap=0.001),
        max_gap_pages=1,  # at most 1,000 trades backfilled
    )
    run_until(service, published, 2)

    assert [t.trade_id for t in published.ticks] == [1, 5000]
    assert service.stats.gaps_skipped == 1
