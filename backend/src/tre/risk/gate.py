"""The risk ledger in Redis. Every method is one Lua script, so each step is atomic."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from redis.asyncio import Redis

from tre.redis_store.keys import Keys
from tre.risk.book import CloseResult, Decision, RiskBook, RollResult

LUA_DIR = Path(__file__).parent / "lua"


def _text(value: bytes | str) -> str:
    """The client decodes replies to str; the type stubs also allow bytes."""
    return value.decode() if isinstance(value, bytes) else value


def _lua(name: str) -> str:
    return (LUA_DIR / f"{name}.lua").read_text(encoding="utf-8")


class RedisRiskGate:
    def __init__(self, redis: Redis, keys: Keys) -> None:
        self._redis = redis
        self._keys = keys
        self._reserve = redis.register_script(_lua("reserve"))
        self._release = redis.register_script(_lua("release"))
        self._apply_close = redis.register_script(_lua("apply_close"))
        self._roll_day = redis.register_script(_lua("roll_day"))
        self._init_state = redis.register_script(_lua("init_state"))
        self._lock = redis.register_script(_lua("lock"))

    def _key(self, account_id: int) -> str:
        return self._keys.risk(account_id)

    async def reserve(self, account_id: int, risk_c: int, day: str) -> Decision:
        if risk_c < 0:
            raise ValueError("risk must be >= 0")
        res: list[Any] = await self._reserve(keys=[self._key(account_id)], args=[risk_c, day])
        return Decision(
            ok=int(res[0]) == 1, reason=str(res[1]), committed_c=int(res[2]), room_c=int(res[3])
        )

    async def release(self, account_id: int, risk_c: int) -> int:
        res = await self._release(keys=[self._key(account_id)], args=[risk_c])
        return int(res)

    async def apply_close(
        self, account_id: int, risk_c: int, realized_c: int
    ) -> CloseResult | None:
        """Returns None if the account has no state in Redis (rebuild it from Postgres)."""
        res: list[Any] = await self._apply_close(
            keys=[self._key(account_id)], args=[risk_c, realized_c]
        )
        if str(res[3]) == "NO_STATE":
            return None
        return CloseResult(
            balance_c=int(res[0]),
            committed_c=int(res[1]),
            peak_c=int(res[2]),
            breach=str(res[3]),
            newly_locked=int(res[4]) == 1,
        )

    async def roll_day(self, account_id: int, day: str) -> RollResult:
        res: list[Any] = await self._roll_day(keys=[self._key(account_id)], args=[day])
        return RollResult(
            rolled=int(res[0]) == 1,
            old_day=str(res[1]),
            sod_c=int(res[2]),
            balance_c=int(res[3]),
            peak_c=int(res[4]),
            unlocked=int(res[5]) == 1,
        )

    async def init_state(self, account_id: int, book: RiskBook, *, force: bool) -> bool:
        args: list[str | int] = [
            book.day,
            book.sod_balance_c,
            book.balance_c,
            book.peak_c,
            book.daily_limit_c,
            book.dd_limit_c,
            book.committed_c,
            book.locked,
            "1" if force else "0",
        ]
        res = await self._init_state(keys=[self._key(account_id)], args=args)
        return int(res) == 1

    async def lock(self, account_id: int, reason: str) -> bool:
        res = await self._lock(keys=[self._key(account_id)], args=[reason])
        return int(res) == 1

    async def snapshot(self, account_id: int) -> RiskBook | None:
        raw = await self._redis.hgetall(self._key(account_id))
        fields = {_text(k): _text(v) for k, v in raw.items()}
        return RiskBook.from_fields(fields) if fields else None

    async def delete(self, account_id: int) -> None:
        await self._redis.delete(self._key(account_id))
