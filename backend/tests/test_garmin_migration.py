from datetime import UTC, date, datetime

import sqlalchemy as sa
from alembic.config import Config

from alembic import command
from app import models
from app.config import get_settings
from app.db import build_engine
from app.enums import Sport
from app.services.data_portability import RETIRED_TABLES


def seed_legacy(engine, model, **values) -> None:
    """Insert into an older schema version using only the columns that exist there."""
    legacy = sa.Table(model.__tablename__, sa.MetaData(), autoload_with=engine)
    now = datetime.now(UTC)
    row = {}
    for column in model.__table__.columns:
        if column.name not in legacy.columns or column.name in values:
            continue
        if column.name in {"created_at", "updated_at"}:
            row[column.name] = now
        elif column.default is not None and column.default.is_callable:
            row[column.name] = column.default.arg(None)  # e.g. default=list
        elif column.default is not None and column.default.is_scalar:
            row[column.name] = getattr(column.default.arg, "value", column.default.arg)
    with engine.begin() as connection:
        connection.execute(legacy.insert().values(**row, **values))


def test_upgrade_removes_populated_features_and_preserves_workout_and_plan(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'upgrade.db'}"
    monkeypatch.setattr(get_settings(), "database_url", url)
    config = Config("alembic.ini")
    command.upgrade(config, "f45c8b3a2d10")
    engine = build_engine(url)
    # The ORM models have newer columns than this old schema, so rows are written through
    # the legacy tables with the ORM's own defaults, as the app would have written them.
    seed_legacy(engine, models.AthleteProfile, id=1)
    seed_legacy(
        engine,
        models.CompletedSession,
        athlete_id=1,
        session_date=date(2026, 9, 1),
        sport=Sport.RUNNING.value,
        workout_type="EASY",
        title="Keep run",
        duration_minutes=50,
        rpe=4,
        notes="Keep observation",
    )
    seed_legacy(
        engine,
        models.PlannedSession,
        athlete_id=1,
        session_date=date(2026, 9, 2),
        sport=Sport.CLIMBING.value,
        workout_type="BOARD",
        title="Keep plan",
    )
    metadata = sa.MetaData()
    metadata.reflect(engine)
    # Populate both FK children and parents, which catches unsafe drop ordering.
    with engine.begin() as connection:
        for name in [
            "training_notes",
            "coaching_principles",
            "gym_sets",
            "gym_set_colour_progress",
            "tb2_benchmarks",
            "route_benchmarks",
            "running_fitness_estimates",
            "threshold_estimates",
        ]:
            table = metadata.tables[name]
            values = {}
            for column in table.columns:
                if column.name in {"id", "athlete_id", "source_note_id", "gym_set_id"}:
                    values[column.name] = 1
                elif column.nullable:
                    values[column.name] = None
                elif isinstance(column.type, sa.Boolean):
                    values[column.name] = False
                elif isinstance(column.type, sa.DateTime):
                    values[column.name] = datetime.now(UTC)
                elif isinstance(column.type, sa.Date):
                    values[column.name] = date(2026, 9, 1)
                elif isinstance(column.type, (sa.Integer, sa.Float)):
                    values[column.name] = 1
                elif isinstance(column.type, sa.JSON):
                    values[column.name] = []
                else:
                    values[column.name] = "test"
            connection.execute(table.insert().values(**values))
    command.upgrade(config, "head")
    tables = set(sa.inspect(engine).get_table_names())
    assert RETIRED_TABLES.isdisjoint(tables)
    assert {
        "garmin_activities",
        "garmin_daily_metrics",
        "provider_payloads",
        "garmin_sync_runs",
    } <= tables
    with engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
        assert connection.exec_driver_sql(
            "SELECT title, rpe, notes FROM completed_sessions"
        ).one() == ("Keep run", 4, "Keep observation")
        assert (
            connection.exec_driver_sql("SELECT title FROM planned_sessions").scalar() == "Keep plan"
        )
    command.check(config)
