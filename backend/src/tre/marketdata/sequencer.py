"""Duplicate and gap detection with trade ids.

Binance aggregate trade ids rise by exactly 1 per symbol, so for each symbol:
  id <= last seen  -> duplicate (arrived twice, e.g. after a reconnect): drop it
  id == last + 1   -> next trade: keep it
  id >  last + 1   -> gap (trades were missed): fetch last+1 .. id-1 over REST first
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Verdict(Enum):
    NEW = "new"
    DUPLICATE = "duplicate"
    GAP = "gap"


@dataclass(frozen=True)
class Check:
    verdict: Verdict
    missing_from: int | None = None
    missing_to: int | None = None

    @property
    def missing_count(self) -> int:
        if self.missing_from is None or self.missing_to is None:
            return 0
        return self.missing_to - self.missing_from + 1


class Sequencer:
    def __init__(self) -> None:
        self._last: dict[str, int] = {}

    def last_id(self, symbol: str) -> int | None:
        return self._last.get(symbol)

    def seed(self, symbol: str, trade_id: int) -> None:
        """Start from a known id (e.g. the newest one saved in Postgres)."""
        self._last[symbol] = trade_id

    def check(self, symbol: str, trade_id: int) -> Check:
        last = self._last.get(symbol)
        if last is None or trade_id == last + 1:
            return Check(Verdict.NEW)
        if trade_id <= last:
            return Check(Verdict.DUPLICATE)
        return Check(Verdict.GAP, missing_from=last + 1, missing_to=trade_id - 1)

    def mark(self, symbol: str, trade_id: int) -> None:
        if trade_id > self._last.get(symbol, -1):
            self._last[symbol] = trade_id
