"""If Redis loses an account's state, rebuilding it from Postgres gives the same ledger."""

from __future__ import annotations

from decimal import Decimal

import pytest

from support import set_price
from tre.domain.enums import Side
from tre.domain.orders import OpenOrder
from tre.wiring import Services

pytestmark = pytest.mark.integration


async def test_rebuild_from_postgres_matches_live_state(
    services: Services, account_id: int
) -> None:
    await set_price(services, "BTCUSDT", "100000")
    opened = []
    for i, stop in enumerate(["99000", "99500", "98000"]):
        outcome = await services.orders.open_position(
            account_id,
            OpenOrder(
                symbol="BTCUSDT",
                side=Side.BUY,
                qty=Decimal("0.1"),
                stop_price=Decimal(stop),
                client_order_id=f"o-{i}",
            ),
        )
        assert outcome.position is not None
        opened.append(outcome.position.id)

    await set_price(services, "BTCUSDT", "100500")
    await services.orders.close_position(account_id, opened[0], client_order_id="c-0")

    live = await services.gate.snapshot(account_id)
    await services.gate.delete(account_id)  # simulate losing Redis
    assert await services.gate.snapshot(account_id) is None

    await services.reconciler.ensure(account_id)
    assert await services.gate.snapshot(account_id) == live
