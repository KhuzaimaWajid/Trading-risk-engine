"""End-to-end through HTTP: register, trade, get rejected, close, get locked."""

from __future__ import annotations

from decimal import Decimal

import httpx
import pytest

from support import set_price
from tre.wiring import Services

pytestmark = pytest.mark.integration


async def signed_in(client: httpx.AsyncClient) -> tuple[dict[str, str], int]:
    r = await client.post(
        "/api/auth/register", json={"email": "t@example.com", "password": "password123"}
    )
    assert r.status_code == 201, r.text
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    accounts = (await client.get("/api/accounts", headers=headers)).json()
    return headers, accounts[0]["id"]


def order(qty: str, stop: str, client_id: str, side: str = "BUY") -> dict[str, str]:
    return {
        "symbol": "BTCUSDT",
        "side": side,
        "qty": qty,
        "stop_price": stop,
        "client_order_id": client_id,
    }


async def test_order_flow(client: httpx.AsyncClient, services: Services) -> None:
    headers, acc = await signed_in(client)
    await set_price(services, "BTCUSDT", "97412.50")

    # open: risk = 1 * (97,412.50 - 96,812.50) = $600
    r = await client.post(
        f"/api/accounts/{acc}/orders", headers=headers, json=order("1", "96812.50", "o-1")
    )
    assert r.status_code == 201, r.text
    first = r.json()
    assert first["position"]["risk"] == "600.00"
    assert Decimal(first["fill"]["price"]) == Decimal("97412.50")

    # the same client_order_id again: the original result, no second position
    r = await client.post(
        f"/api/accounts/{acc}/orders", headers=headers, json=order("1", "96812.50", "o-1")
    )
    assert r.status_code == 200
    assert r.json()["duplicate"] is True
    assert r.json()["order"]["id"] == first["order"]["id"]

    # too big: room is $5,000 - $600 = $4,400, this order risks 5 * $1,000 = $5,000
    r = await client.post(
        f"/api/accounts/{acc}/orders", headers=headers, json=order("5", "96412.50", "o-2")
    )
    assert r.status_code == 422
    assert r.json()["error"] == "RISK_REJECTED"
    assert r.json()["reason"] == "DAILY_LIMIT"

    risk = (await client.get(f"/api/accounts/{acc}/risk", headers=headers)).json()
    assert (risk["committed_risk"], risk["daily_room"]) == ("600.00", "4400.00")

    # close lower: realized (97,000 - 97,412.50) * 1 = -$412.50
    await set_price(services, "BTCUSDT", "97000.00")
    position_id = first["position"]["id"]
    r = await client.post(
        f"/api/accounts/{acc}/positions/{position_id}/close",
        headers=headers,
        json={"client_order_id": "c-1"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["fill"]["realized_pnl"] == "-412.50"

    risk = (await client.get(f"/api/accounts/{acc}/risk", headers=headers)).json()
    assert risk["committed_risk"] == "0.00"
    assert risk["realized_today"] == "-412.50"
    assert risk["daily_room"] == "4587.50"


async def test_slippage_breach_locks_the_account(
    client: httpx.AsyncClient, services: Services
) -> None:
    headers, acc = await signed_in(client)
    await set_price(services, "BTCUSDT", "100000")

    # risk $4,000 of the $5,000 room
    r = await client.post(
        f"/api/accounts/{acc}/orders", headers=headers, json=order("1", "96000", "o-1")
    )
    assert r.status_code == 201, r.text
    position_id = r.json()["position"]["id"]

    # the stop at 96,000 fills at 94,000: -$6,000 > $5,000 daily limit
    await services.orders.close_position(
        acc, position_id, client_order_id="stop-1", price=Decimal("94000")
    )

    risk = (await client.get(f"/api/accounts/{acc}/risk", headers=headers)).json()
    assert risk["status"] == "LOCKED"
    assert risk["lock_reason"] == "DAILY"

    r = await client.post(
        f"/api/accounts/{acc}/orders", headers=headers, json=order("0.01", "99000", "o-2")
    )
    assert r.status_code == 409
    assert r.json()["error"] == "ACCOUNT_LOCKED"


async def test_other_users_accounts_are_invisible(client: httpx.AsyncClient) -> None:
    headers, acc = await signed_in(client)
    r = await client.post(
        "/api/auth/register", json={"email": "other@example.com", "password": "password123"}
    )
    other = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert (await client.get(f"/api/accounts/{acc}", headers=other)).status_code == 404
    assert (await client.get(f"/api/accounts/{acc}", headers=headers)).status_code == 200
