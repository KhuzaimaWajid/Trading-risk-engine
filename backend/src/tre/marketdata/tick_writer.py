from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Sequence

from tre.db.repositories import ticks as ticks_repo
from tre.db.session import SessionFactory
from tre.domain.tick import Tick

log = logging.getLogger(__name__)


class TickWriter:
    """Buffers trades and writes them in batches (one INSERT per batch, not per trade).

    Writes happen in run(), its own task, when the buffer reaches batch_size or every
    flush_seconds, whichever comes first. add() never waits for Postgres, so a slow or
    down database cannot delay live prices. If Postgres is down, rows stay buffered (up
    to max_buffer) and are retried.
    """

    def __init__(
        self,
        sessions: SessionFactory,
        *,
        batch_size: int,
        flush_seconds: float,
        max_buffer: int = 50_000,
        retry_seconds: float = 2.0,
    ) -> None:
        self._sessions = sessions
        self._batch_size = batch_size
        self._flush_seconds = flush_seconds
        self._max_buffer = max_buffer
        self._retry_seconds = retry_seconds
        self._buffer: list[Tick] = []
        self._full = asyncio.Event()
        self.failing = False  # True while the last insert failed
        self.written = 0

    async def add(self, ticks: Sequence[Tick]) -> None:
        self._buffer.extend(ticks)
        if len(self._buffer) >= self._batch_size:
            self._full.set()  # wake run(); the caller does not wait for the insert

    async def flush(self) -> int:
        if not self._buffer:
            return 0
        rows, self._buffer = self._buffer, []  # swap first: no await between read and reset
        try:
            async with self._sessions.begin() as session:
                await ticks_repo.insert_many(session, rows)
        except Exception:
            self.failing = True
            log.exception("tick write failed; will retry", extra={"rows": len(rows)})
            if len(self._buffer) + len(rows) <= self._max_buffer:
                self._buffer[:0] = rows
            else:
                log.error("tick buffer full; dropping rows", extra={"dropped": len(rows)})
            return 0
        self.failing = False
        self.written += len(rows)
        return len(rows)

    async def run(self, stop: asyncio.Event) -> None:
        """Flush loop. The caller flushes once more after stop (see marketdata/__main__)."""
        while not stop.is_set():
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._full.wait(), timeout=self._flush_seconds)
            self._full.clear()
            await self.flush()
            if self.failing:  # database down: wait before retrying, do not spin
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), timeout=self._retry_seconds)
