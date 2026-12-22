"""create received_results and dispatches

Revision ID: 0002_doctor_tables
Revises: 0001_processed_messages
Create Date: 2026-12-22
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_doctor_tables"
down_revision = "0001_processed_messages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "received_results",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("patient_id", sa.String(length=32), nullable=False),
        sa.Column("wa_message_id", sa.String(length=255), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("path", sa.String(length=1024), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("patient_id", "sha256", name="uq_received_patient_sha256"),
    )
    op.create_index("ix_received_results_patient_id", "received_results", ["patient_id"])

    op.create_table(
        "dispatches",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("patient_id", sa.String(length=32), nullable=False),
        sa.Column("prescription_sha256", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("wa_message_id", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "patient_id", "prescription_sha256", name="uq_dispatch_patient_prescription"
        ),
    )
    op.create_index("ix_dispatches_patient_id", "dispatches", ["patient_id"])


def downgrade() -> None:
    op.drop_index("ix_dispatches_patient_id", table_name="dispatches")
    op.drop_table("dispatches")
    op.drop_index("ix_received_results_patient_id", table_name="received_results")
    op.drop_table("received_results")
