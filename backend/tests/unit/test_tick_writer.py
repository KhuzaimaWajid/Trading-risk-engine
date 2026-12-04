"""TickWriter: live prices never wait for Postgres, retries are paced while the database
is down, and no trade is lost or reordered once it comes back."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from typing import Any

import pytest

from support import make_tick
from tre.domain.tick import Tick
from tre.marketdata import tick_writer
from tre.marketdata.tick_writer import TickWriter


class _Begin:
    async def __aenter__(self) -> object:
        return object()

    async def __aexit__(self, *exc: object) -> bool:
        return False


class _Sessions:
    """Stands in for the SQLAlchemy session factory: only begin() is used."""

    def begin(self) -> _Begin:
        return _Begin()


def test_buffers_while_the_database_is_down_then_writes_everything(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = {"down": True, "attempts": 0}
    written: list[Tick] = []

    async def insert_many(session: Any, rows: Sequence[Tick]) -> None:
        state["attempts"] += 1
        if state["down"]:
            raise ConnectionRefusedError("database down")
        written.extend(rows)

    monkeypatch.setattr(tick_writer.ticks_repo, "insert_many", insert_many)

    async def scenario() -> int:
        writer = TickWriter(_Sessions(), batch_size=10, flush_seconds=0.05, retry_seconds=0.1)  # type: ignore[arg-type]
        stop = asyncio.Event()
        task = asyncio.create_task(writer.run(stop))
        for i in range(1, 201):
            # add() must return at once even though every insert is failing
            await asyncio.wait_for(writer.add([make_tick(i, "100")]), timeout=0.05)
            await asyncio.sleep(0.003)
        attempts_while_down = state["attempts"]
        state["down"] = False
        await asyncio.sleep(0.4)
        stop.set()
        await task
        await writer.flush()
        assert not writer.failing
        return attempts_while_down

    attempts_while_down = asyncio.run(scenario())
    assert attempts_while_down < 40  # paced retries, not one attempt per trade (200)
    assert [t.trade_id for t in written] == list(range(1, 201))
