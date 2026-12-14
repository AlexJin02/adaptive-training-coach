"""Athlete heart-rate zone anchors (lactate threshold and max HR)

Revision ID: c2d4e6f8a1b3
Revises: 9b3e5c71d2a4
Create Date: 2026-11-27 11:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c2d4e6f8a1b3"
down_revision: str | None = "9b3e5c71d2a4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Additive and nullable: empty means "use the value the watch wrote into the FIT file".
    with op.batch_alter_table("athlete_profiles") as batch:
        batch.add_column(sa.Column("lactate_threshold_hr", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("max_hr", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("athlete_profiles") as batch:
        batch.drop_column("max_hr")
        batch.drop_column("lactate_threshold_hr")
