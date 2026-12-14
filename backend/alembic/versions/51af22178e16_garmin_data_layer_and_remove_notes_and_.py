"""Garmin data layer and remove notes and progress

Revision ID: 51af22178e16
Revises: f45c8b3a2d10
Create Date: 2026-11-15 11:43:10.068102
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import sqlite

from alembic import op

revision: str = "51af22178e16"
down_revision: str | None = "f45c8b3a2d10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Retired feature data is intentionally removed; restore a backup to recover it.
    op.create_table(
        "garmin_daily_metrics",
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("sleep_seconds", sa.Float(), nullable=True),
        sa.Column("sleep_deep_seconds", sa.Float(), nullable=True),
        sa.Column("sleep_light_seconds", sa.Float(), nullable=True),
        sa.Column("sleep_rem_seconds", sa.Float(), nullable=True),
        sa.Column("sleep_awake_seconds", sa.Float(), nullable=True),
        sa.Column("sleep_score", sa.Float(), nullable=True),
        sa.Column("resting_hr", sa.Float(), nullable=True),
        sa.Column("hrv_last_night", sa.Float(), nullable=True),
        sa.Column("hrv_weekly_average", sa.Float(), nullable=True),
        sa.Column("hrv_baseline_low", sa.Float(), nullable=True),
        sa.Column("hrv_baseline_high", sa.Float(), nullable=True),
        sa.Column("hrv_status", sa.String(length=40), nullable=True),
        sa.Column("stress_average", sa.Float(), nullable=True),
        sa.Column("body_battery_min", sa.Float(), nullable=True),
        sa.Column("body_battery_max", sa.Float(), nullable=True),
        sa.Column("body_battery_charged", sa.Float(), nullable=True),
        sa.Column("body_battery_drained", sa.Float(), nullable=True),
        sa.Column("steps", sa.Integer(), nullable=True),
        sa.Column("sections", sa.JSON(), nullable=False),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("date"),
    )
    op.create_table(
        "garmin_sync_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("counts", sa.JSON(), nullable=False),
        sa.Column("errors", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "provider_payloads",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(length=24), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("external_key", sa.String(length=100), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("normalizer_version", sa.String(length=24), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "provider", "kind", "external_key", "payload_hash", name="uq_provider_payload_revision"
        ),
    )
    op.create_index(
        op.f("ix_provider_payloads_external_key"),
        "provider_payloads",
        ["external_key"],
        unique=False,
    )
    op.create_table(
        "garmin_activities",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("external_activity_id", sa.String(length=80), nullable=False),
        sa.Column("activity_date", sa.Date(), nullable=False),
        sa.Column("started_at_utc", sa.DateTime(timezone=True), nullable=True),
        sa.Column("start_time_local", sa.String(length=40), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("activity_type", sa.String(length=80), nullable=False),
        sa.Column("distance_m", sa.Float(), nullable=True),
        sa.Column("timer_seconds", sa.Float(), nullable=True),
        sa.Column("moving_seconds", sa.Float(), nullable=True),
        sa.Column("elapsed_seconds", sa.Float(), nullable=True),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column("split_summaries", sa.JSON(), nullable=False),
        sa.Column("workouts", sa.JSON(), nullable=False),
        sa.Column("completed_session_id", sa.Integer(), nullable=True),
        sa.Column("candidate_session_ids", sa.JSON(), nullable=False),
        sa.Column("link_status", sa.String(length=24), nullable=False),
        sa.Column("needs_review", sa.Boolean(), nullable=False),
        sa.Column("excluded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("detail_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["completed_session_id"], ["completed_sessions.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("completed_session_id"),
        sa.UniqueConstraint("external_activity_id"),
    )
    op.create_index(
        op.f("ix_garmin_activities_activity_date"),
        "garmin_activities",
        ["activity_date"],
        unique=False,
    )
    op.drop_table("coaching_principles")
    op.drop_index(op.f("ix_training_notes_primary_category"), table_name="training_notes")
    op.drop_table("training_notes")
    op.drop_table("running_fitness_estimates")
    op.drop_table("threshold_estimates")
    op.drop_index(op.f("ix_route_benchmarks_benchmark_date"), table_name="route_benchmarks")
    op.drop_table("route_benchmarks")
    op.drop_index(
        op.f("ix_gym_set_colour_progress_gym_set_id"), table_name="gym_set_colour_progress"
    )
    op.drop_table("gym_set_colour_progress")
    op.drop_index(
        op.f("uq_gym_sets_one_active_per_gym"),
        table_name="gym_sets",
        sqlite_where=sa.text("is_active IS 1"),
    )
    op.drop_table("gym_sets")
    op.drop_index(op.f("ix_tb2_benchmarks_benchmark_date"), table_name="tb2_benchmarks")
    op.drop_table("tb2_benchmarks")
    # ### end Alembic commands ###


def downgrade() -> None:
    # ### commands auto generated by Alembic - please adjust! ###
    op.create_table(
        "gym_set_colour_progress",
        sa.Column("id", sa.INTEGER(), nullable=False),
        sa.Column("gym_set_id", sa.INTEGER(), nullable=False),
        sa.Column("colour", sa.VARCHAR(length=32), nullable=False),
        sa.Column("ordinal", sa.INTEGER(), nullable=False),
        sa.Column("sent_count", sa.INTEGER(), nullable=False),
        sa.Column("available_problem_count", sa.INTEGER(), nullable=True),
        sa.Column("created_at", sa.DATETIME(), nullable=False),
        sa.Column("updated_at", sa.DATETIME(), nullable=False),
        sa.ForeignKeyConstraint(["gym_set_id"], ["gym_sets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("gym_set_id", "colour", name=op.f("uq_gym_set_colour")),
    )
    op.create_index(
        op.f("ix_gym_set_colour_progress_gym_set_id"),
        "gym_set_colour_progress",
        ["gym_set_id"],
        unique=False,
    )
    op.create_table(
        "tb2_benchmarks",
        sa.Column("id", sa.INTEGER(), nullable=False),
        sa.Column("athlete_id", sa.INTEGER(), nullable=False),
        sa.Column("benchmark_date", sa.DATE(), nullable=False),
        sa.Column("board", sa.VARCHAR(length=64), nullable=False),
        sa.Column("angle_degrees", sa.INTEGER(), nullable=False),
        sa.Column("verified_grade", sa.VARCHAR(length=16), nullable=False),
        sa.Column("estimated_grade", sa.VARCHAR(length=16), nullable=True),
        sa.Column("grade_scale", sa.VARCHAR(length=32), nullable=False),
        sa.Column("notes", sa.TEXT(), nullable=False),
        sa.Column("is_demo", sa.BOOLEAN(), nullable=False),
        sa.Column("created_at", sa.DATETIME(), nullable=False),
        sa.Column("updated_at", sa.DATETIME(), nullable=False),
        sa.ForeignKeyConstraint(
            ["athlete_id"],
            ["athlete_profiles.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_tb2_benchmarks_benchmark_date"), "tb2_benchmarks", ["benchmark_date"], unique=False
    )
    op.create_table(
        "gym_sets",
        sa.Column("id", sa.INTEGER(), nullable=False),
        sa.Column("athlete_id", sa.INTEGER(), nullable=False),
        sa.Column("gym", sa.VARCHAR(length=160), nullable=False),
        sa.Column("start_date", sa.DATE(), nullable=False),
        sa.Column("end_date", sa.DATE(), nullable=True),
        sa.Column("notes", sa.TEXT(), nullable=False),
        sa.Column("is_active", sa.BOOLEAN(), nullable=False),
        sa.Column("is_demo", sa.BOOLEAN(), nullable=False),
        sa.Column("created_at", sa.DATETIME(), nullable=False),
        sa.Column("updated_at", sa.DATETIME(), nullable=False),
        sa.ForeignKeyConstraint(
            ["athlete_id"],
            ["athlete_profiles.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("uq_gym_sets_one_active_per_gym"),
        "gym_sets",
        ["athlete_id", "gym"],
        unique=1,
        sqlite_where=sa.text("is_active IS 1"),
    )
    op.create_table(
        "route_benchmarks",
        sa.Column("id", sa.INTEGER(), nullable=False),
        sa.Column("athlete_id", sa.INTEGER(), nullable=False),
        sa.Column("benchmark_date", sa.DATE(), nullable=False),
        sa.Column("top_rope_verified_grade", sa.VARCHAR(length=16), nullable=True),
        sa.Column("lead_verified_grade", sa.VARCHAR(length=16), nullable=True),
        sa.Column("target_grade", sa.VARCHAR(length=16), nullable=True),
        sa.Column("notes", sa.TEXT(), nullable=False),
        sa.Column("created_at", sa.DATETIME(), nullable=False),
        sa.Column("updated_at", sa.DATETIME(), nullable=False),
        sa.ForeignKeyConstraint(
            ["athlete_id"],
            ["athlete_profiles.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_route_benchmarks_benchmark_date"),
        "route_benchmarks",
        ["benchmark_date"],
        unique=False,
    )
    op.create_table(
        "coaching_principles",
        sa.Column("id", sa.INTEGER(), nullable=False),
        sa.Column("source_note_id", sa.INTEGER(), nullable=True),
        sa.Column("category", sa.VARCHAR(length=17), nullable=False),
        sa.Column("principle", sa.TEXT(), nullable=False),
        sa.Column("is_active", sa.BOOLEAN(), nullable=False),
        sa.Column("athlete_approved", sa.BOOLEAN(), nullable=False),
        sa.Column("created_at", sa.DATETIME(), nullable=False),
        sa.Column("updated_at", sa.DATETIME(), nullable=False),
        sa.ForeignKeyConstraint(
            ["source_note_id"],
            ["training_notes.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "threshold_estimates",
        sa.Column("id", sa.INTEGER(), nullable=False),
        sa.Column("athlete_id", sa.INTEGER(), nullable=False),
        sa.Column("estimate_type", sa.VARCHAR(length=3), nullable=False),
        sa.Column("pace_low_seconds_per_km", sa.FLOAT(), nullable=True),
        sa.Column("pace_high_seconds_per_km", sa.FLOAT(), nullable=True),
        sa.Column("hr_low", sa.INTEGER(), nullable=True),
        sa.Column("hr_high", sa.INTEGER(), nullable=True),
        sa.Column("confidence", sa.VARCHAR(length=8), nullable=False),
        sa.Column("source", sa.VARCHAR(length=200), nullable=False),
        sa.Column("measured_at", sa.DATE(), nullable=False),
        sa.Column("is_demo", sa.BOOLEAN(), nullable=False),
        sa.Column("created_at", sa.DATETIME(), nullable=False),
        sa.Column("updated_at", sa.DATETIME(), nullable=False),
        sa.ForeignKeyConstraint(
            ["athlete_id"],
            ["athlete_profiles.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "running_fitness_estimates",
        sa.Column("id", sa.INTEGER(), nullable=False),
        sa.Column("athlete_id", sa.INTEGER(), nullable=False),
        sa.Column("estimated_10k_seconds", sa.FLOAT(), nullable=True),
        sa.Column("confidence", sa.VARCHAR(length=8), nullable=False),
        sa.Column("source_event", sa.VARCHAR(length=160), nullable=True),
        sa.Column("source_date", sa.DATE(), nullable=True),
        sa.Column("formula", sa.VARCHAR(length=200), nullable=True),
        sa.Column("evidence", sa.TEXT(), nullable=False),
        sa.Column("is_demo", sa.BOOLEAN(), nullable=False),
        sa.Column("created_at", sa.DATETIME(), nullable=False),
        sa.Column("updated_at", sa.DATETIME(), nullable=False),
        sa.ForeignKeyConstraint(
            ["athlete_id"],
            ["athlete_profiles.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "training_notes",
        sa.Column("id", sa.INTEGER(), nullable=False),
        sa.Column("primary_category", sa.VARCHAR(length=17), nullable=False),
        sa.Column("title", sa.VARCHAR(length=240), nullable=False),
        sa.Column("raw_input", sa.TEXT(), nullable=False),
        sa.Column("cleaned_note", sa.TEXT(), nullable=False),
        sa.Column("summary", sa.TEXT(), nullable=False),
        sa.Column("key_takeaways", sqlite.JSON(), nullable=False),
        sa.Column("actionable_ideas", sqlite.JSON(), nullable=False),
        sa.Column("tags", sqlite.JSON(), nullable=False),
        sa.Column("source_title", sa.VARCHAR(length=240), nullable=True),
        sa.Column("source_creator", sa.VARCHAR(length=200), nullable=True),
        sa.Column("source_url", sa.VARCHAR(length=1000), nullable=True),
        sa.Column("input_type", sa.VARCHAR(length=5), nullable=False),
        sa.Column("classification_confidence", sa.VARCHAR(length=8), nullable=False),
        sa.Column("use_for_coaching", sa.BOOLEAN(), nullable=False),
        sa.Column("favorite", sa.BOOLEAN(), nullable=False),
        sa.Column("is_demo", sa.BOOLEAN(), nullable=False),
        sa.Column("created_at", sa.DATETIME(), nullable=False),
        sa.Column("updated_at", sa.DATETIME(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_training_notes_primary_category"),
        "training_notes",
        ["primary_category"],
        unique=False,
    )
    op.drop_index(op.f("ix_garmin_activities_activity_date"), table_name="garmin_activities")
    op.drop_table("garmin_activities")
    op.drop_index(op.f("ix_provider_payloads_external_key"), table_name="provider_payloads")
    op.drop_table("provider_payloads")
    op.drop_table("garmin_sync_runs")
    op.drop_table("garmin_daily_metrics")
    # ### end Alembic commands ###
