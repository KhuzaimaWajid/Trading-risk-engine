"""Per-client WebSocket sending: throttled, latest-wins prices; ordered events; slow
clients disconnected instead of buffering forever."""

import asyncio
import contextlib
from typing import Any

from tre.api.ws.hub import ClientConnection


class FakeWebSocket:
    def __init__(self) -> None:
        self.sent: list[str] = []
        self.close_code: int | None = None

    async def send_text(self, text: str) -> None:
        self.sent.append(text)

    async def close(self, code: int = 1000) -> None:
        self.close_code = code


def client(**kwargs: Any) -> tuple[ClientConnection, FakeWebSocket]:
    ws = FakeWebSocket()
    options = {"max_rate": 5.0, "max_events": 10, **kwargs}
    return ClientConnection(ws, {1}, **options), ws  # type: ignore[arg-type]


async def stop(task: asyncio.Task[None]) -> None:
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


def test_prices_are_throttled_and_only_the_latest_is_sent() -> None:
    async def go() -> list[str]:
        conn, ws = client(max_rate=5.0)  # at most one price per 200 ms
        conn.symbols.add("BTCUSDT")
        task = asyncio.create_task(conn.run_sender())
        conn.offer_tick("BTCUSDT", "p1")
        await asyncio.sleep(0.02)
        for i in range(2, 10):
            conn.offer_tick("BTCUSDT", f"p{i}")
        await asyncio.sleep(0.3)
        await stop(task)
        return ws.sent

    assert asyncio.run(go()) == ["p1", "p9"]


def test_unsubscribed_symbols_are_not_sent() -> None:
    async def go() -> list[str]:
        conn, ws = client()
        conn.symbols.add("ETHUSDT")
        task = asyncio.create_task(conn.run_sender())
        conn.offer_tick("BTCUSDT", "p")
        await asyncio.sleep(0.02)
        await stop(task)
        return ws.sent

    assert asyncio.run(go()) == []


def test_account_events_are_all_sent_in_order() -> None:
    async def go() -> list[str]:
        conn, ws = client()
        task = asyncio.create_task(conn.run_sender())
        for name in ("fill-1", "fill-2", "locked"):
            conn.offer_event(name)
        await asyncio.sleep(0.02)
        await stop(task)
        return ws.sent

    assert asyncio.run(go()) == ["fill-1", "fill-2", "locked"]


def test_a_client_that_falls_behind_on_events_is_disconnected() -> None:
    async def go() -> tuple[list[str], int | None]:
        conn, ws = client(max_events=2)
        for name in ("e1", "e2", "e3"):  # third one overflows before the sender runs
            conn.offer_event(name)
        await conn.run_sender()
        return ws.sent, ws.close_code

    assert asyncio.run(go()) == ([], 1013)
