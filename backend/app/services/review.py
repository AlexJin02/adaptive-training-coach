"""Read models for the Calendar review page: training volume and recovery trends.

Plain sums and averages of recorded sessions and Garmin observations; no scores.
"""

from __future__ import annotations

from datetime import date, timedelta
from statistics import fmean
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.enums import Sport
from app.services import core, today
from app.services import strides as stride_rules


def _runs(db: Session, start: date, end: date) -> list[models.CompletedSession]:
    return [
        row
        for row in core.list_completed_sessions(db)
        if row.sport == Sport.RUNNING and start <= row.session_date <= end
    ]


def _totals(runs: list[models.CompletedSession], start: date, end: date) -> dict[str, Any]:
    chosen = [row for row in runs if start <= row.session_date <= end]
    distances = [row.running.distance_km or 0 for row in chosen if row.running]
    km = sum(distances)
    seconds = sum(row.duration_minutes * 60 for row in chosen)
    days = (end - start).days + 1
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "days": days,
        "runs": len(chosen),
        "km": round(km, 2),
        "seconds": round(seconds),
        "elevation_m": round(
            sum((row.running.elevation_m or 0) for row in chosen if row.running), 1
        ),
        "average_pace_seconds_per_km": round(seconds / km, 1) if km else None,
        "longest_km": round(max(distances), 2) if distances else None,
        "km_per_week": round(km / days * 7, 1) if days else None,
        "quality_runs": sum(1 for row in chosen if row.workout_type in {"QUALITY", "RACE"}),
        "long_runs": sum(1 for row in chosen if row.workout_type == "LONG_RUN"),
    }


def _run_card(row: models.CompletedSession) -> dict[str, Any]:
    activity = row.garmin_activity
    running = row.running
    return {
        "id": row.id,
        "date": row.session_date.isoformat(),
        "start_time": row.start_time.isoformat(timespec="minutes") if row.start_time else None,
        "duration_minutes": row.duration_minutes,
        "session_type": row.workout_type,
        "title": row.title or row.workout_type,
        "distance_km": running.distance_km if running else None,
        "average_pace_seconds_per_km": running.average_pace_seconds_per_km if running else None,
        "average_hr": running.average_hr if running else None,
        "elevation_m": running.elevation_m if running else None,
        "rpe": row.rpe,
        "garmin": activity is not None,
        "laps": len(activity.laps or []) if activity else 0,
        "strides": stride_rules.count(row),
    }


def calendar_range(db: Session, start: date, end: date) -> dict[str, Any]:
    """Runs between two dates (a week or a month view) with totals and the period before."""
    if end < start or (end - start).days > 62:
        raise ValueError("Choose a calendar range of at most 63 days.")
    length = (end - start).days + 1
    previous_start = start - timedelta(days=length)
    runs = _runs(db, previous_start, end)
    current = sorted(
        (row for row in runs if row.session_date >= start),
        key=lambda row: (row.session_date, row.start_time is None, row.start_time, row.id),
    )
    days: dict[str, dict[str, Any]] = {}
    for row in current:
        entry = days.setdefault(row.session_date.isoformat(), {"km": 0.0, "seconds": 0, "runs": []})
        entry["km"] = round(entry["km"] + ((row.running.distance_km or 0) if row.running else 0), 2)
        entry["seconds"] += round(row.duration_minutes * 60)
        entry["runs"].append(_run_card(row))
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "days": days,
        "totals": _totals(current, start, end),
        "previous": _totals(runs, previous_start, start - timedelta(days=1)),
    }


TREND_RANGES = {
    # key: (number of buckets, days per bucket, rolling window in buckets)
    "7d": (7, 1, 7),
    "1m": (30, 1, 7),
    "3m": (13, 7, 4),
    "1y": (52, 7, 4),
}


def trend(db: Session, anchor: date, range_key: str) -> dict[str, Any]:
    """Rolling-window training volume ending today, not tied to calendar weeks or months.

    Daily ranges carry a rolling 7-day total; weekly ranges carry a rolling 4-week average.
    """
    if range_key not in TREND_RANGES:
        raise ValueError("Range must be one of 7d, 1m, 3m, 1y.")
    buckets, size, window = TREND_RANGES[range_key]
    span = buckets * size
    start = anchor - timedelta(days=span - 1)
    history_start = start - timedelta(days=max(span, (window - 1) * size))
    runs = _runs(db, history_start, anchor)
    series = []
    total_buckets = buckets + window - 1
    first = anchor - timedelta(days=total_buckets * size - 1)
    for index in range(total_buckets):
        bucket_start = first + timedelta(days=index * size)
        bucket_end = bucket_start + timedelta(days=size - 1)
        totals = _totals(runs, bucket_start, bucket_end)
        series.append(
            {
                "start": bucket_start.isoformat(),
                "end": bucket_end.isoformat(),
                "km": totals["km"],
                "seconds": totals["seconds"],
                "elevation_m": totals["elevation_m"],
                "runs": totals["runs"],
            }
        )
    for index, row in enumerate(series):
        chunk = series[max(0, index - window + 1) : index + 1]
        divisor = 1 if size == 1 else len(chunk)
        for key in ("km", "seconds", "elevation_m", "runs"):
            row[f"rolling_{key}"] = round(sum(item[key] for item in chunk) / divisor, 1)
    return {
        "range": range_key,
        "bucket_days": size,
        "rolling_label": "Rolling 7-day total" if size == 1 else "Rolling 4-week average",
        "series": series[window - 1 :],
        "current": _totals(runs, start, anchor),
        "previous": _totals(runs, start - timedelta(days=span), start - timedelta(days=1)),
    }


def _rolling(rows: list[dict[str, Any]], key: str, index: int) -> float | None:
    window = [row[key] for row in rows[max(0, index - 6) : index + 1] if row[key] is not None]
    return round(fmean(window), 1) if window else None


def recovery_trend(db: Session, end: date, days: int) -> dict[str, Any]:
    start = end - timedelta(days=days - 1)
    # Six extra days so the first rows have a full 7-day average.
    stored = {
        row.date: row
        for row in db.scalars(
            select(models.GarminDailyMetric).where(
                models.GarminDailyMetric.date.between(start - timedelta(days=6), end)
            )
        )
    }
    rows = []
    day = start - timedelta(days=6)
    while day <= end:
        row = stored.get(day)
        rows.append(
            {
                "date": day.isoformat(),
                "resting_hr": row.resting_hr if row else None,
                "hrv_last_night": row.hrv_last_night if row else None,
                "hrv_weekly_average": row.hrv_weekly_average if row else None,
                "hrv_baseline_low": row.hrv_baseline_low if row else None,
                "hrv_baseline_high": row.hrv_baseline_high if row else None,
                "hrv_status": row.hrv_status if row else None,
                "sleep_seconds": row.sleep_seconds if row else None,
                "sleep_score": row.sleep_score if row else None,
                "body_battery_sleep_charge": row.body_battery_sleep_charge if row else None,
                "stress_average": row.stress_average if row else None,
            }
        )
        day += timedelta(days=1)
    for index, row in enumerate(rows):
        row["resting_hr_7d"] = _rolling(rows, "resting_hr", index)
        row["hrv_7d"] = _rolling(rows, "hrv_last_night", index)
    rows = rows[6:]

    def stats(key: str) -> dict[str, Any]:
        values = [row[key] for row in rows if row[key] is not None]
        latest = next((row for row in reversed(rows) if row[key] is not None), None)
        return {
            "average": round(fmean(values), 1) if values else None,
            "min": min(values) if values else None,
            "max": max(values) if values else None,
            "latest": latest[key] if latest else None,
            "latest_date": latest["date"] if latest else None,
            "days": len(values),
        }

    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "days": rows,
        "summary": {
            "resting_hr": stats("resting_hr"),
            "hrv_last_night": stats("hrv_last_night"),
            "sleep_seconds": stats("sleep_seconds"),
            "sleep_score": stats("sleep_score"),
        },
    }


def _latest_payload(db: Session, kind: str, key: str) -> dict[str, Any] | None:
    row = db.scalar(
        select(models.ProviderPayload)
        .where(
            models.ProviderPayload.provider == "GARMIN_MCP",
            models.ProviderPayload.kind == kind,
            models.ProviderPayload.external_key == key,
        )
        .order_by(models.ProviderPayload.id.desc())
        .limit(1)
    )
    return row.payload if row else None


SCORE_LABELS = {
    "totalDuration": "Duration",
    "stress": "Stress",
    "awakeCount": "Awake count",
    "remPercentage": "REM",
    "restlessness": "Restlessness",
    "lightPercentage": "Light",
    "deepPercentage": "Deep",
}


def night(db: Session, day: date) -> dict[str, Any]:
    """Last night's full Garmin sleep record plus overnight HRV readings when synced."""
    snapshot = today.recovery(db, day)
    sleep = _latest_payload(db, "sleep", day.isoformat()) or {}
    scores = sleep.get("sleepScores") if isinstance(sleep.get("sleepScores"), dict) else {}
    components = []
    for key, label in SCORE_LABELS.items():
        part = scores.get(key)
        if not isinstance(part, dict):
            continue
        components.append(
            {
                "key": key,
                "label": label,
                "qualifier": part.get("qualifierKey"),
                "value": part.get("value"),
                "optimal_start": part.get("optimalStart"),
                "optimal_end": part.get("optimalEnd"),
            }
        )
    need = sleep.get("sleepNeed") if isinstance(sleep.get("sleepNeed"), dict) else {}
    hrv_night = _latest_payload(db, "hrv_night", day.isoformat()) or {}
    readings = []
    for reading in hrv_night.get("hrvReadings") or []:
        if not isinstance(reading, dict):
            continue
        value = reading.get("hrvValue")
        stamp = reading.get("readingTimeLocal") or reading.get("readingTimeGMT")
        if isinstance(value, (int, float)) and isinstance(stamp, str):
            readings.append({"time_local": stamp[:19], "hrv": value})
    trend = recovery_trend(db, day, 14)
    return {
        **snapshot,
        "score_components": components,
        "sleep_need": {
            "baseline_minutes": need.get("baseline"),
            "actual_minutes": need.get("actual"),
            "feedback": need.get("feedback"),
            "training_feedback": need.get("trainingFeedback"),
            "hrv_adjustment": need.get("hrvAdjustment"),
            "sleep_history_adjustment": need.get("sleepHistoryAdjustment"),
        }
        if need
        else None,
        "nap_seconds": sleep.get("napTimeSeconds"),
        "insight": sleep.get("sleepScoreInsight"),
        "personalized_insight": sleep.get("sleepScorePersonalizedInsight"),
        "breathing_disruption": sleep.get("breathingDisruptionSeverity"),
        "hrv_feedback": (_latest_payload(db, "hrv", day.isoformat()) or {}).get("feedbackPhrase"),
        "hrv_readings": readings,
        "previous_nights": list(reversed(trend["days"])),
    }
