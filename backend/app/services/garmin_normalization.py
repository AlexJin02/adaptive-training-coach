"""Pure source-to-storage conversions; no coaching judgments or missing-value imputation."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any


def number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)
        return result if math.isfinite(result) and result >= 0 else None
    except (TypeError, ValueError):
        return None


def nested(row: dict[str, Any], *path: str) -> Any:
    value: Any = row
    for key in path:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def text(value: Any, limit: int) -> str | None:
    return str(value)[:limit] if isinstance(value, str) and value.strip() else None


def local_timestamp(value: Any) -> str | None:
    """Garmin "local" epoch milliseconds encode wall-clock time; keep them naive."""
    millis = number(value)
    if millis is None or millis == 0:
        return None
    try:
        return (
            datetime.fromtimestamp(millis / 1000, UTC)
            .replace(tzinfo=None)
            .isoformat(timespec="minutes")
        )
    except (OverflowError, OSError, ValueError):
        return None


def sleep_body_battery_charge(row: dict[str, Any]) -> float | None:
    events = nested(row, "bodyBattery", "activityEvents")
    if not isinstance(events, list):
        return None
    impacts = [
        number(event.get("bodyBatteryImpact"))
        for event in events
        if isinstance(event, dict) and event.get("eventType") == "SLEEP"
    ]
    impacts = [value for value in impacts if value is not None]
    return max(impacts) if impacts else None


def daily_values(section: str, row: dict[str, Any]) -> dict[str, Any]:
    if section == "summary":
        return {
            "resting_hr": number(nested(row, "heartRate", "restingValue")),
            "stress_average": number(nested(row, "stress", "avgLevel")),
            "steps": number(nested(row, "movement", "steps", "value")),
            "body_battery_min": number(nested(row, "bodyBattery", "minValue")),
            "body_battery_max": number(nested(row, "bodyBattery", "maxValue")),
            "body_battery_charged": number(nested(row, "bodyBattery", "chargedValue")),
            "body_battery_drained": number(nested(row, "bodyBattery", "drainedValue")),
            "body_battery_sleep_charge": sleep_body_battery_charge(row),
        }
    if section == "sleep":
        return {
            "sleep_seconds": number(row.get("sleepTimeSeconds")),
            "sleep_deep_seconds": number(row.get("deepSleepSeconds")),
            "sleep_light_seconds": number(row.get("lightSleepSeconds")),
            "sleep_rem_seconds": number(row.get("remSleepSeconds")),
            "sleep_awake_seconds": number(row.get("awakeSleepSeconds")),
            "sleep_score": number(nested(row, "sleepScores", "overall", "value")),
            "sleep_score_qualifier": text(
                nested(row, "sleepScores", "overall", "qualifierKey"), 40
            ),
            "sleep_start_local": local_timestamp(row.get("sleepStartTimestampLocal")),
            "sleep_end_local": local_timestamp(row.get("sleepEndTimestampLocal")),
            "sleep_average_hr": number(row.get("avgHeartRate")),
            "sleep_average_respiration": number(row.get("averageRespirationValue")),
            "sleep_average_spo2": number(row.get("averageSpO2Value")),
            "sleep_lowest_spo2": number(row.get("lowestSpO2Value")),
            "sleep_average_stress": number(row.get("avgSleepStress")),
            "sleep_awake_count": number(row.get("awakeCount")),
            "sleep_need_minutes": number(nested(row, "sleepNeed", "actual")),
            "sleep_feedback": text(row.get("sleepScoreFeedback"), 80),
        }
    if section == "hrv":
        return {
            "hrv_last_night": number(row.get("lastNightAvg")),
            "hrv_weekly_average": number(row.get("weeklyAvg")),
            "hrv_baseline_low": number(nested(row, "baseline", "balancedLow")),
            "hrv_baseline_high": number(nested(row, "baseline", "balancedUpper")),
            "hrv_status": str(row["status"])[:40] if row.get("status") else None,
            "hrv_5min_high": number(row.get("lastNight5MinHigh")),
        }
    raise ValueError("Unknown wellness section")


def activity_values(
    summary: dict[str, Any], detail: dict[str, Any] | None = None
) -> dict[str, Any]:
    detail = detail or {}
    values = {**summary, **(detail.get("summaryDTO") or {})}
    local = values.get("startTimeLocal")
    if not local or not summary.get("activityId"):
        raise ValueError("Activity requires its Garmin ID and local start time")
    local_dt = datetime.fromisoformat(local)
    utc_dt = (
        datetime.fromisoformat(values["startTimeGMT"]).replace(tzinfo=UTC)
        if values.get("startTimeGMT")
        else None
    )
    speed = number(values.get("averageSpeed"))
    gap_speed = number(values.get("avgGradeAdjustedSpeed"))
    # Garmin run cadence is already total steps per minute (unlike Strava).
    cadence = number(values.get("averageRunCadence"))
    if cadence is None:
        cadence = number(values.get("averageRunningCadenceInStepsPerMinute"))
    metrics = {
        "average_pace_seconds_per_km": 1000 / speed if speed else None,
        "average_hr": number(values.get("averageHR")),
        "max_hr": number(values.get("maxHR")),
        "elevation_m": number(values.get("elevationGain")),
        "cadence": cadence,
        "power_w": number(values.get("averagePower", values.get("avgPower"))),
        "max_power_w": number(values.get("maxPower")),
        "normalized_power_w": number(values.get("normalizedPower", values.get("normPower"))),
        "grade_adjusted_pace_seconds_per_km": 1000 / gap_speed if gap_speed else None,
        "max_cadence": number(
            values.get("maxRunCadence", values.get("maxRunningCadenceInStepsPerMinute"))
        ),
        "elevation_loss_m": number(values.get("elevationLoss")),
        "calories": number(values.get("calories")),
        "average_respiration": number(values.get("avgRespirationRate")),
        "average_temperature_c": number(values.get("averageTemperature")),
        "lap_count": number(values.get("lapCount")),
        **{
            f"hr_time_in_zone_{zone}_seconds": number(values.get(f"hrTimeInZone_{zone}"))
            for zone in range(1, 6)
        },
        "aerobic_training_effect": number(
            values.get("trainingEffect", values.get("aerobicTrainingEffect"))
        ),
        "anaerobic_training_effect": number(values.get("anaerobicTrainingEffect")),
        "garmin_training_load": number(values.get("activityTrainingLoad")),
        "training_effect_label": values.get("trainingEffectLabel"),
        "ground_contact_time_ms": number(
            values.get("groundContactTime", values.get("avgGroundContactTime"))
        ),
        "stride_length_cm": number(values.get("strideLength", values.get("avgStrideLength"))),
        "vertical_oscillation_cm": number(
            values.get("verticalOscillation", values.get("avgVerticalOscillation"))
        ),
        "vertical_ratio_percent": number(
            values.get("verticalRatio", values.get("avgVerticalRatio"))
        ),
    }
    return {
        "external_activity_id": str(summary["activityId"]),
        "activity_date": local_dt.date(),
        "started_at_utc": utc_dt,
        "start_time_local": local_dt.isoformat(),
        "title": str(summary.get("activityName") or "Garmin run")[:200],
        "activity_type": str(nested(summary, "activityType", "typeKey") or "running"),
        "distance_m": number(values.get("distance")),
        "timer_seconds": number(values.get("duration")),
        "moving_seconds": number(values.get("movingDuration")),
        "elapsed_seconds": number(values.get("elapsedDuration")),
        "metrics": metrics,
        "split_summaries": detail.get("splitSummaries") or summary.get("splitSummaries") or [],
    }
