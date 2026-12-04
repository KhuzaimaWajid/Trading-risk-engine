from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from tre.money import from_cents, money
from tre.strategy.sim import SimExecutor


@dataclass(frozen=True)
class BacktestReport:
    strategy: str
    symbol: str
    start: datetime
    end: datetime
    ticks: int
    trades: int
    wins: int
    losses: int
    rejected_orders: int
    breaches: int
    starting_balance: Decimal
    final_balance: Decimal
    net_pnl: Decimal
    return_pct: Decimal
    max_drawdown: Decimal
    fingerprint: str  # identical inputs must give an identical fingerprint (replay test)

    def to_dict(self) -> dict[str, Any]:
        return {
            k: (str(v) if isinstance(v, Decimal | datetime) else v) for k, v in asdict(self).items()
        }


def fingerprint(sim: SimExecutor) -> str:
    """SHA-256 over every trade and rejection, in order."""
    digest = hashlib.sha256()
    for t in sim.trades:
        digest.update(
            f"T|{t.position_id}|{t.symbol}|{t.side}|{t.qty}|{t.entry_price}|{t.exit_price}|"
            f"{t.stop_price}|{t.opened_at.isoformat()}|{t.closed_at.isoformat()}|"
            f"{t.realized_pnl}|{t.reason}\n".encode()
        )
    for r in sim.rejections:
        digest.update(f"R|{r.ts.isoformat()}|{r.side}|{r.qty}|{r.stop_price}|{r.reason}\n".encode())
    for ts, reason in sim.breaches:
        digest.update(f"B|{ts.isoformat()}|{reason}\n".encode())
    return digest.hexdigest()


def build_report(
    sim: SimExecutor, *, strategy: str, symbol: str, start: datetime, end: datetime, ticks: int
) -> BacktestReport:
    final = money(sim.balance)
    net = final - money(sim.starting_balance)
    return BacktestReport(
        strategy=strategy,
        symbol=symbol,
        start=start,
        end=end,
        ticks=ticks,
        trades=len(sim.trades),
        wins=sum(1 for t in sim.trades if t.realized_pnl > 0),
        losses=sum(1 for t in sim.trades if t.realized_pnl < 0),
        rejected_orders=len(sim.rejections),
        breaches=len(sim.breaches),
        starting_balance=money(sim.starting_balance),
        final_balance=final,
        net_pnl=net,
        return_pct=money(net / sim.starting_balance * 100),
        max_drawdown=from_cents(sim.max_drawdown_c),
        fingerprint=fingerprint(sim),
    )
