"""Fan-out from Redis to browsers.

Each API process subscribes to Redis once (all symbol channels + account events) and
copies messages to its connected clients. Redis never sees one subscription per browser.

Slow clients cannot slow anyone else down:
  * price ticks are "latest wins" per symbol: a client that falls behind skips stale
    prices instead of queueing them, and gets at most max_rate updates/s per symbol
  * account events (fills, locks) are never dropped silently; if a client's event queue
    overflows, it is disconnected and reloads its state when it reconnects
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections import deque
from collections.abc import Sequence
from typing import TYPE_CHECKING

from tre.marketdata.backoff import Backoff
from tre.redis_store.keys import Keys

if TYPE_CHECKING:
    from fastapi import WebSocket
    from redis.asyncio import Redis

log = logging.getLogger(__name__)


class ClientConnection:
    def __init__(
        self, ws: WebSocket, account_ids: set[int], *, max_rate: float, max_events: int
    ) -> None:
        self.ws = ws
        self.account_ids = account_ids
        self.symbols: set[str] = set()
        self._min_interval = 1.0 / max_rate if max_rate > 0 else 0.0
        self._max_events = max_events
        self._pending: dict[str, str] = {}  # symbol -> newest tick payload
        self._last_sent: dict[str, float] = {}
        self._events: deque[str] = deque()
        self._wake = asyncio.Event()
        self._timer: asyncio.TimerHandle | None = None
        self._overflow = False
        self.closed = False

    def offer_tick(self, symbol: str, payload: str) -> None:
        if symbol in self.symbols:
            self._pending[symbol] = payload
            self._wake.set()

    def offer_event(self, payload: str) -> None:
        if len(self._events) >= self._max_events:
            self._overflow = True
        else:
            self._events.append(payload)
        self._wake.set()

    def _fire(self) -> None:
        self._timer = None
        self._wake.set()

    async def run_sender(self) -> None:
        loop = asyncio.get_running_loop()
        try:
            while not self.closed:
                await self._wake.wait()
                self._wake.clear()
                if self._overflow:
                    log.warning("client too slow for account events; disconnecting it")
                    await self.ws.close(code=1013)  # "try again later"
                    return
                while self._events:
                    await self.ws.send_text(self._events.popleft())
                next_due: float | None = None
                for symbol in list(self._pending):
                    due = self._last_sent.get(symbol, 0.0) + self._min_interval
                    now = loop.time()
                    if now >= due:
                        await self.ws.send_text(self._pending.pop(symbol))
                        self._last_sent[symbol] = loop.time()
                    else:
                        next_due = due if next_due is None else min(next_due, due)
                if next_due is not None and self._timer is None:
                    self._timer = loop.call_at(next_due, self._fire)
        finally:
            self.closed = True
            if self._timer is not None:
                self._timer.cancel()


class PriceHub:
    def __init__(
        self,
        redis: Redis,
        keys: Keys,
        symbols: Sequence[str],
        *,
        max_rate: float,
        max_events: int,
    ) -> None:
        self._redis = redis
        self._keys = keys
        self.symbols = [s.upper() for s in symbols]
        self._max_rate = max_rate
        self._max_events = max_events
        self._clients: set[ClientConnection] = set()
        self._task: asyncio.Task[None] | None = None

    @property
    def client_count(self) -> int:
        return len(self._clients)

    def register(self, ws: WebSocket, account_ids: set[int]) -> ClientConnection:
        client = ClientConnection(
            ws, account_ids, max_rate=self._max_rate, max_events=self._max_events
        )
        self._clients.add(client)
        return client

    def unregister(self, client: ClientConnection) -> None:
        client.closed = True
        self._clients.discard(client)

    async def start(self) -> None:
        self._task = asyncio.create_task(self._pump(), name="price-hub")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    async def _pump(self) -> None:
        backoff = Backoff(base=0.5, cap=10.0)
        while True:
            pubsub = self._redis.pubsub()
            try:
                await pubsub.subscribe(*[self._keys.tick_channel(s) for s in self.symbols])
                await pubsub.psubscribe(self._keys.account_events_pattern())
                backoff.reset()
                async for msg in pubsub.listen():
                    if msg["type"] == "message":
                        self._fan_tick(str(msg["channel"]), str(msg["data"]))
                    elif msg["type"] == "pmessage":
                        self._fan_event(str(msg["channel"]), str(msg["data"]))
            except asyncio.CancelledError:
                raise
            except Exception:
                delay = backoff.next_delay()
                log.exception(
                    "hub lost Redis; resubscribing", extra={"in_seconds": round(delay, 2)}
                )
                await asyncio.sleep(delay)
            finally:
                with contextlib.suppress(Exception):
                    await pubsub.aclose()

    def _fan_tick(self, channel: str, payload: str) -> None:
        symbol = self._keys.symbol_from_channel(channel)
        for client in self._clients:
            client.offer_tick(symbol, payload)

    def _fan_event(self, channel: str, payload: str) -> None:
        account_id = self._keys.account_from_channel(channel)
        if account_id is None:
            return
        for client in self._clients:
            if account_id in client.account_ids:
                client.offer_event(payload)
