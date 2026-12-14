"""Athlete stride confirmation on completed sessions

Revision ID: d5e7f9a2b4c6
Revises: c2d4e6f8a1b3
Create Date: 2026-11-27 12:40:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d5e7f9a2b4c6"
down_revision: str | None = "c2d4e6f8a1b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Additive and nullable: existing runs stay "not confirmed" and keep FIT detection.
    with op.batch_alter_table("completed_sessions") as batch:
        batch.add_column(sa.Column("athlete_stride_check", sa.String(length=16), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("completed_sessions") as batch:
        batch.drop_column("athlete_stride_check")
