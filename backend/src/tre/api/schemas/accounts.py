from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class AccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    starting_balance: Decimal = Field(gt=0, le=10_000_000, decimal_places=2)
    daily_loss_limit_pct: Decimal = Field(gt=0, le=50, decimal_places=2)
    max_drawdown_pct: Decimal = Field(gt=0, le=90, decimal_places=2)


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    starting_balance: Decimal
    daily_loss_limit_pct: Decimal
    max_drawdown_pct: Decimal
    status: str
    lock_reason: str | None
    created_at: datetime


class RiskOut(BaseModel):
    """Live risk numbers. Room = how much more risk the account may reserve right now."""

    account_id: int
    status: str
    lock_reason: str | None
    day: str
    next_reset: datetime
    starting_balance: Decimal
    balance: Decimal
    start_of_day_balance: Decimal
    peak_balance: Decimal
    realized_today: Decimal
    daily_loss_limit: Decimal
    max_drawdown_limit: Decimal
    committed_risk: Decimal
    daily_room: Decimal
    drawdown_room: Decimal


class SnapshotOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    day: date
    start_equity: Decimal
    peak_equity: Decimal
    end_equity: Decimal | None
