from __future__ import annotations

import json
from datetime import timedelta
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Query, status

from tre.api.deps import ServicesDep, SessionDep
from tre.api.schemas.market import SymbolOut, TickOut
from tre.clock import from_ms
from tre.db.repositories import ticks as ticks_repo

router = APIRouter(prefix="/market", tags=["market"])


@router.get("/symbols", response_model=list[SymbolOut])
async def list_symbols(services: ServicesDep) -> list[SymbolOut]:
    out: list[SymbolOut] = []
    for symbol in services.settings.symbols:
        raw: str | None = await services.redis.get(services.keys.last_price(symbol))
        if raw is None:
            out.append(SymbolOut(symbol=symbol, price=None, ts=None))
            continue
        data = json.loads(raw)
        out.append(
            SymbolOut(symbol=symbol, price=Decimal(str(data["p"])), ts=from_ms(int(data["t"])))
        )
    return out


@router.get("/{symbol}/ticks", response_model=list[TickOut])
async def recent_ticks(
    symbol: str,
    services: ServicesDep,
    session: SessionDep,
    seconds: int = Query(120, ge=1, le=3600),
    limit: int = Query(3000, ge=1, le=20_000),
) -> list[TickOut]:
    """Recent saved trades, to draw the chart before the live stream fills it."""
    symbol = symbol.upper()
    if symbol not in services.settings.symbols:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"unknown symbol {symbol}")
    since = services.clock.now() - timedelta(seconds=seconds)
    rows = await ticks_repo.recent(session, symbol, since, limit)
    return [TickOut.model_validate(r) for r in rows]
