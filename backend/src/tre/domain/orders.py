from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from tre.domain.enums import Side


@dataclass(frozen=True)
class OpenOrder:
    """A market order that opens a new position. The stop-loss is required: it defines
    the order's worst-case loss, which is what the risk engine reserves."""

    symbol: str
    side: Side
    qty: Decimal
    stop_price: Decimal
    client_order_id: str
