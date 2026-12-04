"""In-memory executor for backtests. Same rules as live: RiskBook is the same ledger the
Lua scripts implement, stops fill at the first trade at or through them, a breach locks
the account and flattens it, and the daily reset happens at the same UTC hour."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from tre.clock import trading_day
from tre.domain.enums import CloseReason, PositionSide, position_side_for
from tre.domain.errors import InvalidOrder
from tre.domain.tick import Tick
from tre.money import to_cents
from tre.orders.pnl import realized_pnl, unrealized_pnl
from tre.risk.book import LOCK_DAILY, LOCK_MAX_DD, RiskBook
from tre.risk.rules import limit_cents, order_risk_cents, stop_triggered, validate_stop
from tre.strategy.base import CloseSignal, Context, OpenSignal, PositionView, Signal


@dataclass
class SimPosition:
    id: int
    symbol: str
    side: PositionSide
    qty: Decimal
    entry_price: Decimal
    stop_price: Decimal
    risk_c: int
    opened_at: datetime


@dataclass(frozen=True)
class TradeRecord:
    position_id: int
    symbol: str
    side: PositionSide
    qty: Decimal
    entry_price: Decimal
    exit_price: Decimal
    stop_price: Decimal
    opened_at: datetime
    closed_at: datetime
    realized_pnl: Decimal
    reason: str


@dataclass(frozen=True)
class RejectRecord:
    ts: datetime
    side: str
    qty: Decimal
    stop_price: Decimal
    reason: str
    risk_c: int


class SimExecutor:
    def __init__(
        self,
        *,
        starting_balance: Decimal,
        daily_loss_pct: Decimal,
        max_drawdown_pct: Decimal,
        reset_hour_utc: int = 0,
    ) -> None:
        self.starting_balance = starting_balance
        self._balance_c = to_cents(starting_balance)
        self._daily_limit_c = limit_cents(starting_balance, daily_loss_pct)
        self._dd_limit_c = limit_cents(starting_balance, max_drawdown_pct)
        self._reset_hour = reset_hour_utc
        self.book: RiskBook | None = None
        self.positions: dict[int, SimPosition] = {}
        self.trades: list[TradeRecord] = []
        self.rejections: list[RejectRecord] = []
        self.breaches: list[tuple[datetime, str]] = []
        self.equity_peak_c = self._balance_c
        self.max_drawdown_c = 0
        self._last: dict[str, Decimal] = {}
        self._next_id = 1

    # ------------------------------------------------------------ executor API
    async def on_tick(self, tick: Tick) -> None:
        book = self._book_for(tick.ts)
        self._last[tick.symbol] = tick.price
        for pos in [p for p in self.positions.values() if p.symbol == tick.symbol]:
            if pos.id not in self.positions:
                continue  # already closed by a flatten in this loop
            if book.locked:
                self._close(pos, tick.price, tick.ts, CloseReason.FLATTEN)
            elif stop_triggered(pos.side, pos.stop_price, tick.price):
                self._close(pos, tick.price, tick.ts, CloseReason.STOP)
        self._check_equity(tick)

    def context(self, tick: Tick) -> Context:
        book = self._book_for(tick.ts)
        views = tuple(
            PositionView(
                id=p.id,
                symbol=p.symbol,
                side=p.side,
                qty=p.qty,
                entry_price=p.entry_price,
                stop_price=p.stop_price,
            )
            for p in self.positions.values()
        )
        return Context(now=tick.ts, positions=views, locked=bool(book.locked))

    async def execute(self, signal: Signal, tick: Tick) -> None:
        if isinstance(signal, CloseSignal):
            pos = self.positions.get(signal.position_id)
            if pos is not None:
                self._close(pos, tick.price, tick.ts, CloseReason.STRATEGY)
            return
        self._open(signal, tick)

    # ------------------------------------------------------------------ inner
    def _book_for(self, ts: datetime) -> RiskBook:
        day = trading_day(ts, self._reset_hour).isoformat()
        if self.book is None:
            self.book = RiskBook(
                day=day,
                sod_balance_c=self._balance_c,
                balance_c=self._balance_c,
                peak_c=self._balance_c,
                daily_limit_c=self._daily_limit_c,
                dd_limit_c=self._dd_limit_c,
            )
        elif day > self.book.day:
            self.book.roll_day(day)
        return self.book

    def _open(self, signal: OpenSignal, tick: Tick) -> None:
        book = self._book_for(tick.ts)
        side = position_side_for(signal.side)
        try:
            validate_stop(side, tick.price, signal.stop_price)
        except InvalidOrder:
            self._reject(tick, signal, "INVALID_STOP", 0)
            return
        risk_c = order_risk_cents(signal.qty, tick.price, signal.stop_price)
        decision = book.reserve(risk_c, book.day)
        if not decision.ok:
            self._reject(tick, signal, decision.reason, risk_c)
            return
        pid = self._next_id
        self._next_id += 1
        self.positions[pid] = SimPosition(
            id=pid,
            symbol=tick.symbol,
            side=side,
            qty=signal.qty,
            entry_price=tick.price,
            stop_price=signal.stop_price,
            risk_c=risk_c,
            opened_at=tick.ts,
        )

    def _reject(self, tick: Tick, signal: OpenSignal, reason: str, risk_c: int) -> None:
        self.rejections.append(
            RejectRecord(
                ts=tick.ts,
                side=signal.side.value,
                qty=signal.qty,
                stop_price=signal.stop_price,
                reason=reason,
                risk_c=risk_c,
            )
        )

    def _close(self, pos: SimPosition, price: Decimal, ts: datetime, reason: CloseReason) -> None:
        if self.positions.pop(pos.id, None) is None:
            return
        book = self._book_for(ts)
        pnl = realized_pnl(pos.side, pos.qty, pos.entry_price, price)
        result = book.apply_close(pos.risk_c, to_cents(pnl))
        self.trades.append(
            TradeRecord(
                position_id=pos.id,
                symbol=pos.symbol,
                side=pos.side,
                qty=pos.qty,
                entry_price=pos.entry_price,
                exit_price=price,
                stop_price=pos.stop_price,
                opened_at=pos.opened_at,
                closed_at=ts,
                realized_pnl=pnl,
                reason=reason.value,
            )
        )
        if result.newly_locked:
            self.breaches.append((ts, result.breach))
            self._flatten(ts)

    def _flatten(self, ts: datetime) -> None:
        for other in list(self.positions.values()):
            self._close(
                other, self._last.get(other.symbol, other.entry_price), ts, CloseReason.FLATTEN
            )

    def _check_equity(self, tick: Tick) -> None:
        book = self._book_for(tick.ts)
        floating = sum(
            (
                unrealized_pnl(p.side, p.qty, p.entry_price, self._last[p.symbol])
                for p in self.positions.values()
                if p.symbol in self._last
            ),
            Decimal(0),
        )
        equity_c = book.balance_c + to_cents(floating)
        self.equity_peak_c = max(self.equity_peak_c, equity_c)
        self.max_drawdown_c = max(self.max_drawdown_c, self.equity_peak_c - equity_c)
        if book.locked or not self.positions:
            return
        if book.peak_c - equity_c > book.dd_limit_c:
            reason = LOCK_MAX_DD
        elif book.sod_balance_c - equity_c > book.daily_limit_c:
            reason = LOCK_DAILY
        else:
            return
        if book.lock(reason):
            self.breaches.append((tick.ts, reason))
            self._flatten(tick.ts)

    @property
    def balance(self) -> Decimal:
        book = self.book
        return Decimal(book.balance_c if book else self._balance_c) / 100
