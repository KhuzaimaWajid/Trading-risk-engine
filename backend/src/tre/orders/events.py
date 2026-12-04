"""Account events on Redis pub/sub: the API pushes them to browsers, the risk monitor
uses them to track open positions."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from redis.asyncio import Redis

from tre.db.models import Fill, Position
from tre.redis_store.keys import Keys


class EventBus:
    def __init__(self, redis: Redis, keys: Keys) -> None:
        self._redis = redis
        self._keys = keys

    async def publish(self, account_id: int, event: Mapping[str, Any]) -> None:
        payload = json.dumps(
            {**event, "account_id": account_id}, default=str, separators=(",", ":")
        )
        await self._redis.publish(self._keys.account_events(account_id), payload)


def fill_event(fill: Fill, position: Position) -> dict[str, Any]:
    return {
        "type": "fill",
        "fill_id": fill.id,
        "order_id": fill.order_id,
        "position_id": position.id,
        "symbol": fill.symbol,
        "side": fill.side,
        "intent": fill.intent,
        "qty": str(fill.qty),
        "price": str(fill.price),
        "realized_pnl": str(fill.realized_pnl),
        "reason": position.close_reason,
        "position": {
            "side": position.side,
            "qty": str(position.qty),
            "entry_price": str(position.entry_price),
            "stop_price": str(position.stop_price),
            "closed": position.closed_at is not None,
        },
    }


def account_event(status: str, lock_reason: str | None) -> dict[str, Any]:
    return {"type": "account", "status": status, "lock_reason": lock_reason}
