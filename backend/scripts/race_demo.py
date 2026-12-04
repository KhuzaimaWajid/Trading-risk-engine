"""Reproduce the race condition, then show the fix. Run it yourself:

    uv run python scripts/race_demo.py            (needs Redis: docker compose up -d)

Fires N orders at the same moment against an account with room for exactly K of them,
first with a naive "read, check in Python, write back" check, then with the atomic Lua
script the engine uses. Prints the numbers for your README / results.md.
"""

from __future__ import annotations

import argparse
import asyncio
import time

from redis.asyncio import Redis

from tre.config import get_settings
from tre.redis_store.keys import Keys
from tre.risk.book import RiskBook
from tre.risk.gate import RedisRiskGate

DAY = "2026-12-03"


async def naive_reserve(redis: Redis, key: str, risk: int) -> bool:
    committed = int(await redis.hget(key, "committed_c") or 0)
    limit = int(await redis.hget(key, "daily_limit_c") or 0)
    if committed + risk <= limit:  # two orders can both pass this line...
        await redis.hset(key, "committed_c", committed + risk)  # ...and both write
        return True
    return False


async def run(orders: int, room_for: int, risk: int) -> None:
    settings = get_settings()
    redis = Redis.from_url(settings.redis_dsn, decode_responses=True, max_connections=64)
    keys = Keys(f"{settings.redis_prefix}-race-demo")
    gate = RedisRiskGate(redis, keys)
    limit = risk * room_for
    rows = []
    try:
        for mode, account in (("naive check", 1), ("atomic Lua", 2)):
            book = RiskBook(
                day=DAY,
                sod_balance_c=10_000_000,
                balance_c=10_000_000,
                peak_c=10_000_000,
                daily_limit_c=limit,
                dd_limit_c=10**12,
            )
            await gate.init_state(account, book, force=True)
            sem = asyncio.Semaphore(64)

            async def one(
                account: int = account, mode: str = mode, sem: asyncio.Semaphore = sem
            ) -> bool:
                async with sem:
                    if mode == "naive check":
                        return await naive_reserve(redis, keys.risk(account), risk)
                    return (await gate.reserve(account, risk, DAY)).ok

            started = time.perf_counter()
            accepted = sum(await asyncio.gather(*(one() for _ in range(orders))))
            elapsed = time.perf_counter() - started
            reserved = accepted * risk
            rows.append((mode, accepted, reserved, max(0, reserved - limit), elapsed))
        print(f"\n{orders} orders at once, each risking ${risk / 100:,.2f}; room for {room_for}")
        print(f"limit: ${limit / 100:,.2f}\n")
        print(
            f"{'check':<13} {'accepted':>8} {'risk reserved':>15} {'over the limit':>15} {'time':>7}"
        )
        for mode, accepted, reserved, over, elapsed in rows:
            print(
                f"{mode:<13} {accepted:>8} {f'${reserved / 100:,.2f}':>15} "
                f"{f'${over / 100:,.2f}':>15} {elapsed:>6.2f}s"
            )
    finally:
        await redis.delete(keys.risk(1), keys.risk(2))
        await redis.aclose()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--orders", type=int, default=1000)
    parser.add_argument("--room-for", type=int, default=100)
    parser.add_argument("--risk-cents", type=int, default=60_000)
    args = parser.parse_args()
    asyncio.run(run(args.orders, args.room_for, args.risk_cents))


if __name__ == "__main__":
    main()
