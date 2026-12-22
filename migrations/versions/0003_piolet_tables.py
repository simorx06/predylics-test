"""create products, quotes, orders and messages

Revision ID: 0003_piolet_tables
Revises: 0002_doctor_tables
Create Date: 2026-12-22
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_piolet_tables"
down_revision = "0002_doctor_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "products",
        sa.Column("ref", sa.String(length=16), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("surface_m2", sa.Float(), nullable=False),
        sa.Column("price_cents", sa.Integer(), nullable=False),
        sa.Column("stock", sa.Integer(), nullable=False),
    )

    op.create_table(
        "quotes",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("wa_id", sa.String(length=32), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("lines_json", sa.Text(), nullable=False),
        sa.Column("total_cents", sa.Integer(), nullable=False),
        sa.Column("replaces_quote_id", sa.Integer(), sa.ForeignKey("quotes.id"), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("wa_id", "number", name="uq_quote_wa_number"),
    )
    op.create_index("ix_quotes_wa_id", "quotes", ["wa_id"])

    op.create_table(
        "orders",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("reference", sa.String(length=32), nullable=False),
        sa.Column("quote_id", sa.Integer(), sa.ForeignKey("quotes.id"), nullable=False),
        sa.Column("wa_id", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("reference", name="uq_order_reference"),
    )
    op.create_index("ix_orders_wa_id", "orders", ["wa_id"])

    op.create_table(
        "messages",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("wa_id", sa.String(length=32), nullable=False),
        sa.Column("direction", sa.String(length=8), nullable=False),
        sa.Column("type", sa.String(length=16), nullable=False),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("transcript", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_messages_wa_id", "messages", ["wa_id"])


def downgrade() -> None:
    op.drop_index("ix_messages_wa_id", table_name="messages")
    op.drop_table("messages")
    op.drop_index("ix_orders_wa_id", table_name="orders")
    op.drop_table("orders")
    op.drop_index("ix_quotes_wa_id", table_name="quotes")
    op.drop_table("quotes")
    op.drop_table("products")
