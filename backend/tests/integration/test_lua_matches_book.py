"""The Lua scripts must do exactly what RiskBook does. Thousands of random operations,
state compared after each one."""

from __future__ import annotations

import random

import pytest

from tre.risk.book import RiskBook
from tre.wiring import Services

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("seed", range(10))
async def test_lua_scripts_match_the_python_ledger(services: Services, seed: int) -> None:
    rng = random.Random(seed)
    gate, account = services.gate, 1000 + seed
    day = "2026-12-03"
    book = RiskBook(
        day=day,
        sod_balance_c=10_060_000,
        balance_c=9_680_000,
        peak_c=10_124_000,
        daily_limit_c=500_000,
        dd_limit_c=1_000_000,
    )
    await gate.init_state(account, book, force=True)

    for _ in range(300):
        op = rng.choice(["reserve", "reserve", "release", "close", "roll", "lock", "stale"])
        if op in ("reserve", "stale"):
            risk = rng.choice([0, 1, rng.randint(1, 80_000), rng.randint(50_000, 900_000)])
            on_day = day if op == "reserve" else "2026-12-01"
            assert await gate.reserve(account, risk, on_day) == book.reserve(risk, on_day)
        elif op == "release":
            risk = rng.randint(0, 120_000)
            assert await gate.release(account, risk) == book.release(risk)
        elif op == "close":
            risk = rng.randint(0, max(book.committed_c, 1))
            pnl = rng.randint(-400_000, 250_000)
            assert await gate.apply_close(account, risk, pnl) == book.apply_close(risk, pnl)
        elif op == "roll":
            new_day = rng.choice([day, "2026-12-02", "2026-12-04", "2026-12-05"])
            expected = book.roll_day(new_day)
            assert await gate.roll_day(account, new_day) == expected
            if expected.rolled:
                day = new_day
        else:
            reason = rng.choice(["DAILY", "MAX_DD"])
            assert await gate.lock(account, reason) == book.lock(reason)
        assert await gate.snapshot(account) == book
