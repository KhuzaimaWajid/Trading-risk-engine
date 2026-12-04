"""Import historical Binance aggregate trades for backtests, instead of recording 24/7.

    uv run python scripts/import_history.py --symbol BTCUSDT --start 2026-11-01 --end 2026-11-02

Downloads the free daily files from data.binance.vision (one zip per day), and inserts
them into the ticks table (duplicates are skipped). One BTCUSDT day can be 1-3 million
rows, so start with one day.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import io
import zipfile
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx

from tre.config import get_settings
from tre.db.repositories import ticks as ticks_repo
from tre.db.session import make_engine, make_sessionmaker
from tre.domain.tick import Tick

URL = "https://data.binance.vision/data/spot/daily/aggTrades/{s}/{s}-aggTrades-{d}.zip"
BATCH = 5000


def _timestamp(raw: str) -> datetime:
    value = int(raw)
    # Spot files switched from milliseconds to microseconds in 2025.
    seconds = value / 1_000_000 if value > 10**14 else value / 1000
    return datetime.fromtimestamp(seconds, tz=UTC)


def parse_rows(symbol: str, text: str) -> list[Tick]:
    ticks = []
    for row in csv.reader(io.StringIO(text)):
        if not row or not row[0].isdigit():  # skip a header line if present
            continue
        agg_id, price, qty, _first, _last, ts, is_buyer_maker = row[:7]
        ticks.append(
            Tick(
                symbol=symbol,
                trade_id=int(agg_id),
                price=Decimal(price),
                qty=Decimal(qty),
                ts=_timestamp(ts),
                is_buyer_maker=is_buyer_maker.strip().lower() == "true",
            )
        )
    return ticks


async def import_day(symbol: str, day: date, http: httpx.AsyncClient) -> int:
    url = URL.format(s=symbol, d=day.isoformat())
    resp = await http.get(url)
    if resp.status_code == 404:
        print(f"{day}: no file yet (Binance publishes each day after it ends)")
        return 0
    resp.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(resp.content)) as archive:
        name = archive.namelist()[0]
        ticks = parse_rows(symbol, archive.read(name).decode())

    settings = get_settings()
    engine = make_engine(settings, pool_size=1)
    sessions = make_sessionmaker(engine)
    try:
        for start in range(0, len(ticks), BATCH):
            async with sessions.begin() as session:
                await ticks_repo.insert_many(session, ticks[start : start + BATCH])
    finally:
        await engine.dispose()
    print(f"{day}: {len(ticks):,} trades")
    return len(ticks)


async def run(symbol: str, start: date, end: date) -> None:
    total = 0
    async with httpx.AsyncClient(timeout=120.0, follow_redirects=True) as http:
        day = start
        while day < end:
            total += await import_day(symbol, day, http)
            day += timedelta(days=1)
    print(f"done: {total:,} trades for {symbol}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True, help="exclusive")
    args = parser.parse_args()
    asyncio.run(run(args.symbol.upper(), args.start, args.end))


if __name__ == "__main__":
    main()
