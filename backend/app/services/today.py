"""Today's Training read model: completed work and last night's Garmin recovery facts.

No plan, readiness score or coaching judgement is produced here. Averages are plain
arithmetic context over the athlete's own Garmin observations.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from statistics import fmean
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.enums import Sport
from app.services import core, garmin, serializers

BASELINE_DAYS = 7


def _value(row: models.GarminDailyMetric | None, key: str) -> Any:
    return getattr(row, key) if row is not None else None


def _mean(rows: list[models.GarminDailyMetric], key: str) -> float | None:
    values = [getattr(row, key) for row in rows if getattr(row, key) is not None]
    return round(fmean(values), 1) if values else None


def recovery(db: Session, day: date) -> dict[str, Any]:
    """Garmin files a night's sleep under the date you wake up, so ``day`` is last night."""
    row = db.get(models.GarminDailyMetric, day)
    history = list(
        db.scalars(
            select(models.GarminDailyMetric).where(
                models.GarminDailyMetric.date.between(
                    day - timedelta(days=BASELINE_DAYS), day - timedelta(days=1)
                )
            )
        )
    )
    sections = (row.sections or {}) if row else {}
    return {
        "date": day.isoformat(),
        "night_of": (day - timedelta(days=1)).isoformat(),
        "available": row is not None
        and any(
            _value(row, key) is not None
            for key in ("sleep_seconds", "hrv_last_night", "resting_hr", "body_battery_max")
        ),
        "synced_at": row.synced_at.isoformat() if row and row.synced_at else None,
        "sections": sections,
        "sleep": {
            "start_local": _value(row, "sleep_start_local"),
            "end_local": _value(row, "sleep_end_local"),
            "total_seconds": _value(row, "sleep_seconds"),
            "deep_seconds": _value(row, "sleep_deep_seconds"),
            "light_seconds": _value(row, "sleep_light_seconds"),
            "rem_seconds": _value(row, "sleep_rem_seconds"),
            "awake_seconds": _value(row, "sleep_awake_seconds"),
            "score": _value(row, "sleep_score"),
            "score_qualifier": _value(row, "sleep_score_qualifier"),
            "feedback": _value(row, "sleep_feedback"),
            "need_minutes": _value(row, "sleep_need_minutes"),
            "average_hr": _value(row, "sleep_average_hr"),
            "average_respiration": _value(row, "sleep_average_respiration"),
            "average_spo2": _value(row, "sleep_average_spo2"),
            "lowest_spo2": _value(row, "sleep_lowest_spo2"),
            "average_stress": _value(row, "sleep_average_stress"),
            "awake_count": _value(row, "sleep_awake_count"),
        },
        "hrv": {
            "last_night_average": _value(row, "hrv_last_night"),
            "last_night_5min_high": _value(row, "hrv_5min_high"),
            "weekly_average": _value(row, "hrv_weekly_average"),
            "baseline_low": _value(row, "hrv_baseline_low"),
            "baseline_high": _value(row, "hrv_baseline_high"),
            "status": _value(row, "hrv_status"),
        },
        "resting_hr": _value(row, "resting_hr"),
        "body_battery": {
            "sleep_charge": _value(row, "body_battery_sleep_charge"),
            "max": _value(row, "body_battery_max"),
            "min": _value(row, "body_battery_min"),
        },
        "previous_7_days": {
            "days_with_data": len(history),
            "resting_hr_average": _mean(history, "resting_hr"),
            "sleep_seconds_average": _mean(history, "sleep_seconds"),
            "sleep_score_average": _mean(history, "sleep_score"),
            "hrv_last_night_average": _mean(history, "hrv_last_night"),
        },
    }


def dashboard(db: Session, day: date) -> dict[str, Any]:
    sessions = [
        row
        for row in core.list_completed_sessions(db)
        if row.session_date == day and row.sport == Sport.RUNNING
    ]
    sessions.sort(key=lambda row: (row.start_time is None, row.start_time, row.id))
    last_run = db.scalar(
        select(models.GarminSyncRun).order_by(models.GarminSyncRun.id.desc()).limit(1)
    )
    waiting = [item for item in garmin.inbox(db) if item["date"] == day.isoformat()]
    reviews = {
        item["completed_session"]["id"]: item for item in waiting if item.get("completed_session")
    }
    unlinked = [item for item in waiting if not item.get("completed_session")]
    return {
        "date": day.isoformat(),
        "sessions": [
            {
                **serializers.completed_session(row),
                "garmin_review": reviews.get(row.id),
            }
            for row in sessions
        ],
        "unlinked_garmin_runs": unlinked,
        "recovery": recovery(db, day),
        "garmin": {
            "available": garmin.available(),
            "last_sync": garmin.sync_public(last_run) if last_run else None,
            "generated_at": datetime.now().isoformat(timespec="seconds"),
        },
    }
