"""create processed_messages

Revision ID: 0001_processed_messages
Revises:
Create Date: 2026-12-21
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_processed_messages"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "processed_messages",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("wa_message_id", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_processed_messages_wa_message_id",
        "processed_messages",
        ["wa_message_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_processed_messages_wa_message_id", table_name="processed_messages")
    op.drop_table("processed_messages")
