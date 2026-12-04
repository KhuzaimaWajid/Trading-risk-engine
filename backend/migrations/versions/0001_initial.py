"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Constraint and index names are wrapped in op.f(): env.py hands Alembic the models'
# naming convention, and op.f() marks a name as final so the convention is not applied
# a second time (otherwise "ck_accounts_status" would become "ck_accounts_ck_accounts_status").

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = sa.DateTime(timezone=True)
PRICE = sa.Numeric(24, 8)
MONEY = sa.Numeric(18, 2)


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
    )

    op.create_table(
        "accounts",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("starting_balance", MONEY, nullable=False),
        sa.Column("daily_loss_limit_pct", sa.Numeric(5, 2), nullable=False),
        sa.Column("max_drawdown_pct", sa.Numeric(5, 2), nullable=False),
        sa.Column("status", sa.String(16), server_default="ACTIVE", nullable=False),
        sa.Column("lock_reason", sa.String(16), nullable=True),
        sa.Column("locked_at", TS, nullable=True),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_accounts")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_accounts_user_id_users"), ondelete="CASCADE"
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'LOCKED', 'FAILED')", name=op.f("ck_accounts_status")
        ),
    )
    op.create_index(op.f("ix_accounts_user_id"), "accounts", ["user_id"])

    op.create_table(
        "positions",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("symbol", sa.String(20), nullable=False),
        sa.Column("side", sa.String(5), nullable=False),
        sa.Column("qty", PRICE, nullable=False),
        sa.Column("entry_price", PRICE, nullable=False),
        sa.Column("stop_price", PRICE, nullable=False),
        sa.Column("risk_cents", sa.BigInteger(), nullable=False),
        sa.Column("opened_at", TS, nullable=False),
        sa.Column("closed_at", TS, nullable=True),
        sa.Column("exit_price", PRICE, nullable=True),
        sa.Column("realized_pnl", MONEY, nullable=True),
        sa.Column("close_reason", sa.String(16), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_positions")),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name=op.f("fk_positions_account_id_accounts"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("side IN ('LONG', 'SHORT')", name=op.f("ck_positions_side")),
        sa.CheckConstraint("qty > 0", name=op.f("ck_positions_qty_positive")),
    )
    op.create_index(op.f("ix_positions_account_id"), "positions", ["account_id"])
    op.create_index(
        op.f("ix_positions_open"),
        "positions",
        ["account_id"],
        postgresql_where=sa.text("closed_at IS NULL"),
    )

    op.create_table(
        "orders",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("client_order_id", sa.String(64), nullable=False),
        sa.Column("symbol", sa.String(20), nullable=False),
        sa.Column("side", sa.String(4), nullable=False),
        sa.Column("intent", sa.String(5), nullable=False),
        sa.Column("qty", PRICE, nullable=False),
        sa.Column("stop_price", PRICE, nullable=True),
        sa.Column("position_id", sa.BigInteger(), nullable=True),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("reject_reason", sa.String(32), nullable=True),
        sa.Column("reason", sa.String(16), nullable=True),
        sa.Column("risk_cents", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_orders")),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name=op.f("fk_orders_account_id_accounts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["position_id"], ["positions.id"], name=op.f("fk_orders_position_id_positions")
        ),
        sa.UniqueConstraint(
            "account_id", "client_order_id", name=op.f("uq_orders_account_client_id")
        ),
        sa.CheckConstraint("side IN ('BUY', 'SELL')", name=op.f("ck_orders_side")),
        sa.CheckConstraint("intent IN ('OPEN', 'CLOSE')", name=op.f("ck_orders_intent")),
        sa.CheckConstraint("status IN ('FILLED', 'REJECTED')", name=op.f("ck_orders_status")),
    )
    op.create_index(op.f("ix_orders_account_id_created_at"), "orders", ["account_id", "created_at"])

    op.create_table(
        "fills",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("order_id", sa.BigInteger(), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("position_id", sa.BigInteger(), nullable=True),
        sa.Column("symbol", sa.String(20), nullable=False),
        sa.Column("side", sa.String(4), nullable=False),
        sa.Column("intent", sa.String(5), nullable=False),
        sa.Column("price", PRICE, nullable=False),
        sa.Column("qty", PRICE, nullable=False),
        sa.Column("realized_pnl", MONEY, server_default="0", nullable=False),
        sa.Column("filled_at", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fills")),
        sa.ForeignKeyConstraint(
            ["order_id"], ["orders.id"], name=op.f("fk_fills_order_id_orders"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name=op.f("fk_fills_account_id_accounts"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("order_id", name=op.f("uq_fills_order_id")),
    )
    op.create_index(op.f("ix_fills_account_id_filled_at"), "fills", ["account_id", "filled_at"])

    op.create_table(
        "equity_snapshots",
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("start_equity", MONEY, nullable=False),
        sa.Column("peak_equity", MONEY, nullable=False),
        sa.Column("end_equity", MONEY, nullable=True),
        sa.PrimaryKeyConstraint("account_id", "day", name=op.f("pk_equity_snapshots")),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name=op.f("fk_equity_snapshots_account_id_accounts"),
            ondelete="CASCADE",
        ),
    )

    op.create_table(
        "ticks",
        sa.Column("symbol", sa.String(20), nullable=False),
        sa.Column("trade_id", sa.BigInteger(), nullable=False),
        sa.Column("price", PRICE, nullable=False),
        sa.Column("qty", PRICE, nullable=False),
        sa.Column("ts", TS, nullable=False),
        sa.Column("is_buyer_maker", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("symbol", "trade_id", name=op.f("pk_ticks")),
    )
    op.create_index(op.f("ix_ticks_symbol_ts"), "ticks", ["symbol", "ts"])


def downgrade() -> None:
    op.drop_table("ticks")
    op.drop_table("equity_snapshots")
    op.drop_table("fills")
    op.drop_table("orders")
    op.drop_table("positions")
    op.drop_table("accounts")
    op.drop_table("users")
