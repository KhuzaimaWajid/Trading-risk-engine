from __future__ import annotations

import logging
from collections.abc import AsyncGenerator, Sequence

import httpx
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

from tre.clock import now_ms
from tre.domain.tick import Tick
from tre.marketdata.binance.messages import StreamControl, parse_rest_trades, parse_stream_message
from tre.marketdata.source import PAGE_SIZE, SourceBlocked

log = logging.getLogger(__name__)

BLOCKED_STATUSES = {403, 451}
BLOCKED_HINT = (
    "Binance refused the connection (HTTP {status}). Your network or server location is "
    "probably restricted. Try MARKET_SOURCE=synthetic for development, or add another "
    "exchange source."
)


class BinanceSource:
    name = "binance"

    def __init__(self, ws_url: str, rest_url: str, *, http: httpx.AsyncClient | None = None):
        self._ws_url = ws_url.rstrip("/")
        self._http = http or httpx.AsyncClient(base_url=rest_url, timeout=10.0)

    def stream_url(self, symbols: Sequence[str]) -> str:
        streams = "/".join(f"{s.lower()}@aggTrade" for s in symbols)
        return f"{self._ws_url}/stream?streams={streams}"

    async def stream(self, symbols: Sequence[str]) -> AsyncGenerator[Tick]:
        url = self.stream_url(symbols)
        try:
            async with connect(
                url, ping_interval=20, ping_timeout=20, close_timeout=5, max_queue=4096
            ) as ws:
                log.info("connected to Binance", extra={"url": url})
                async for raw in ws:
                    parsed = parse_stream_message(raw, now_ms())
                    if parsed is StreamControl.SHUTDOWN:
                        log.info("Binance announced a server shutdown; reconnecting")
                        return
                    if isinstance(parsed, Tick):
                        yield parsed
        except InvalidStatus as exc:
            status = exc.response.status_code
            if status in BLOCKED_STATUSES:
                raise SourceBlocked(BLOCKED_HINT.format(status=status)) from exc
            raise

    async def fetch_since(self, symbol: str, from_id: int, limit: int = PAGE_SIZE) -> list[Tick]:
        resp = await self._http.get(
            "/api/v3/aggTrades",
            params={"symbol": symbol.upper(), "fromId": from_id, "limit": limit},
        )
        if resp.status_code in BLOCKED_STATUSES:
            raise SourceBlocked(BLOCKED_HINT.format(status=resp.status_code))
        resp.raise_for_status()
        return parse_rest_trades(resp.content, symbol, now_ms())

    async def aclose(self) -> None:
        await self._http.aclose()
