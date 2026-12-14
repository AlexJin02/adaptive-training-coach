"""Garmin FIT laps and recovery detail

Revision ID: 9b3e5c71d2a4
Revises: 51af22178e16
Create Date: 2026-11-26 20:45:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "9b3e5c71d2a4"
down_revision: str | None = "51af22178e16"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DAILY_FLOAT_COLUMNS = (
    "sleep_average_hr",
    "sleep_average_respiration",
    "sleep_average_spo2",
    "sleep_lowest_spo2",
    "sleep_average_stress",
    "sleep_awake_count",
    "sleep_need_minutes",
    "hrv_5min_high",
    "body_battery_sleep_charge",
)
DAILY_STRING_COLUMNS = (
    ("sleep_score_qualifier", 40),
    ("sleep_start_local", 40),
    ("sleep_end_local", 40),
    ("sleep_feedback", 80),
)


def upgrade() -> None:
    # Additive only: existing Garmin evidence is untouched; the next sync fills new fields.
    with op.batch_alter_table("garmin_activities") as batch:
        batch.add_column(sa.Column("laps", sa.JSON(), nullable=False, server_default="[]"))
        batch.add_column(sa.Column("laps_meta", sa.JSON(), nullable=False, server_default="{}"))
        batch.add_column(sa.Column("laps_synced_at", sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table("garmin_daily_metrics") as batch:
        for name, length in DAILY_STRING_COLUMNS:
            batch.add_column(sa.Column(name, sa.String(length=length), nullable=True))
        for name in DAILY_FLOAT_COLUMNS:
            batch.add_column(sa.Column(name, sa.Float(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("garmin_daily_metrics") as batch:
        for name in reversed(DAILY_FLOAT_COLUMNS):
            batch.drop_column(name)
        for name, _length in reversed(DAILY_STRING_COLUMNS):
            batch.drop_column(name)
    with op.batch_alter_table("garmin_activities") as batch:
        batch.drop_column("laps_synced_at")
        batch.drop_column("laps_meta")
        batch.drop_column("laps")
