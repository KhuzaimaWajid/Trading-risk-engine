"""All tables. Importing this module registers them on Base.metadata (Alembic needs that).

Import Base from here (not from tre.db.base) when you need the full metadata.
"""

from tre.db.base import Base
from tre.db.models.account import Account
from tre.db.models.equity_snapshot import EquitySnapshot
from tre.db.models.order import Fill, Order
from tre.db.models.position import Position
from tre.db.models.tick import TickRow
from tre.db.models.user import User

__all__ = ["Account", "Base", "EquitySnapshot", "Fill", "Order", "Position", "TickRow", "User"]
