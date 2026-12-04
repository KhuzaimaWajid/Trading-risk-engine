"""The race test from the spec: 1,000 orders at the same moment against an account that
only has room for 100 of them. Zero breaches allowed."""

from __future__ import annotations

import asyncio
from decimal import Decimal

import pytest

from support import set_price
from tre.db.repositories import positions as positions_repo
from tre.domain.enums import Side
from tre.domain.errors import RiskRejected
from tre.domain.orders import OpenOrder
from tre.risk.book import RiskBook
from tre.wiring import Services

pytestmark = pytest.mark.integration

ORDERS = 1000


async def test_atomic_reserve_accepts_exactly_the_room(services: Services) -> None:
    risk, room_for = 60_000, 100  # $600 each, room for exactly 100
    await services.gate.init_state(
        7,
        RiskBook(
            day="2026-12-03",
            sod_balance_c=10_000_000,
            balance_c=10_000_000,
            peak_c=10_000_000,
            daily_limit_c=risk * room_for,
            dd_limit_c=10**12,
        ),
        force=True,
    )
    decisions = await asyncio.gather(
        *(services.gate.reserve(7, risk, "2026-12-03") for _ in range(ORDERS))
    )
    assert sum(d.ok for d in decisions) == room_for
    book = await services.gate.snapshot(7)
    assert book is not None
    assert book.committed_c == risk * room_for  # never above the limit


async def test_1000_concurrent_orders_never_break_the_daily_limit(
    services: Services, account_id: int
) -> None:
    # $5,000 daily limit; each order risks 0.05 * (100,000 - 99,000) = $50 -> room for 100
    await set_price(services, "BTCUSDT", "100000")

    async def place(i: int) -> bool:
        order = OpenOrder(
            symbol="BTCUSDT",
            side=Side.BUY,
            qty=Decimal("0.05"),
            stop_price=Decimal("99000"),
            client_order_id=f"race-{i}",
        )
        try:
            await services.orders.open_position(account_id, order)
        except RiskRejected:
            return False
        return True

    results = await asyncio.gather(*(place(i) for i in range(ORDERS)))
    assert sum(results) == 100

    book = await services.gate.snapshot(account_id)
    assert book is not None
    assert book.committed_c == 100 * 5_000
    async with services.sessions() as session:
        open_positions = await positions_repo.open_for_account(session, account_id)
    assert len(open_positions) == 100
    assert sum(p.risk_cents for p in open_positions) == book.committed_c  # Redis == Postgres
