"""Garmin MCP -> durable local evidence. Synchronisation never runs the coach."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import threading
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app import models
from app.config import get_settings
from app.enums import PlanStatus, Sport
from app.services import core, garmin_fit, garmin_mcp, serializers
from app.services import strides as stride_rules
from app.services.garmin_normalization import activity_values, daily_values

_sync_lock = threading.Lock()
SECTIONS = {
    "summary": ("garmin_get_daily_summaries", "data"),
    "sleep": ("garmin_get_sleep_summaries", "results"),
    "hrv": ("garmin_get_hrv_summaries", "hrvSummaries"),
}


def available() -> bool:
    return garmin_mcp.command_path() is not None


def _today(db: Session) -> date:
    return datetime.now(ZoneInfo(core.get_profile(db).timezone)).date()


def _snapshot(db: Session, kind: str, key: str, payload: dict[str, Any]) -> None:
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    ).hexdigest()
    exists = db.scalar(
        select(models.ProviderPayload.id).where(
            models.ProviderPayload.provider == "GARMIN_MCP",
            models.ProviderPayload.kind == kind,
            models.ProviderPayload.external_key == key,
            models.ProviderPayload.payload_hash == digest,
        )
    )
    if exists is None:
        db.add(
            models.ProviderPayload(
                provider="GARMIN_MCP",
                kind=kind,
                external_key=key,
                payload_hash=digest,
                payload=payload,
            )
        )
        db.flush()


def _read_download(saved: dict[str, Any], activity_id: int) -> bytes:
    """Read the MCP-saved original file, accepting only the expected file in our folder."""
    base = get_settings().garmin_fit_dir.resolve()
    raw_path = saved.get("path")
    if not isinstance(raw_path, str):
        raise ValueError("Garmin did not report where the activity file was saved")
    path = Path(raw_path).resolve()
    if not path.is_relative_to(base) or path.name != f"activity-{activity_id}.zip":
        raise ValueError("Garmin saved the activity file outside the app's FIT folder")
    if path.stat().st_size > 64 * 1024 * 1024:
        raise ValueError("Garmin activity file is unexpectedly large")
    return path.read_bytes()


def fit_path(external_activity_id: str) -> Path:
    return get_settings().garmin_fit_dir / f"activity-{external_activity_id}.zip"


def _apply_laps(db: Session, item: models.GarminActivity, laps: dict[str, Any]) -> None:
    _snapshot(db, "fit_laps", item.external_activity_id, laps)
    item.laps = laps["laps"]
    item.laps_meta = {key: value for key, value in laps.items() if key != "laps"}
    item.laps_synced_at = datetime.now(UTC)


def reparse_saved_fit_files(db: Session, items: list[models.GarminActivity] | None = None) -> int:
    """Re-read already-downloaded FIT files after the parser improves; no network needed."""
    if items is None:
        items = list(
            db.scalars(
                select(models.GarminActivity).where(
                    models.GarminActivity.laps_synced_at.is_not(None)
                )
            )
        )
    updated = 0
    for item in items:
        if (item.laps_meta or {}).get("parser_version") == garmin_fit.PARSER_VERSION:
            continue
        path = fit_path(item.external_activity_id)
        if not path.is_file():
            continue
        try:
            parsed = garmin_fit.parse_laps(path.read_bytes())
        except (garmin_fit.FitParseError, OSError):
            continue
        if parsed.get("laps"):
            with db.begin_nested():
                _apply_laps(db, item, parsed)
            updated += 1
    if updated:
        db.commit()
    return updated


async def _fetch(
    start: date,
    end: date,
    detailed_ids: set[str],
    lapped_ids: set[str] | None = None,
    hrv_nights_done: set[str] | None = None,
) -> dict[str, Any]:
    settings = get_settings()
    lapped_ids = set(detailed_ids if lapped_ids is None else lapped_ids)
    result: dict[str, Any] = {
        "activities": [],
        "details": {},
        "workouts": {},
        "laps": {},
        "hrv_nights": {},
        "daily": {},
        "errors": [],
    }
    async with garmin_mcp.connect() as client:
        for section, (tool, key) in SECTIONS.items():
            try:
                payload = await client.call(
                    tool, {"start": start.isoformat(), "end": end.isoformat()}
                )
                rows = payload.get(key)
                if payload.get("no_data"):
                    rows = []
                if not isinstance(rows, list):
                    raise ValueError("Invalid daily response")
                result["daily"][section] = {
                    row["calendarDate"]: row
                    for row in rows
                    if isinstance(row, dict) and row.get("calendarDate")
                }
            except (garmin_mcp.GarminUnavailableError, ValueError):
                result["daily"][section] = None
                result["errors"].append(
                    f"Garmin {section} was unavailable; existing observations were retained."
                )
        try:
            for page in range(settings.garmin_activity_max_pages):
                payload = await client.call(
                    "garmin_search_activities",
                    {
                        "activity_type": "running",
                        "start": start.isoformat(),
                        "end": end.isoformat(),
                        "limit": settings.garmin_activity_page_size,
                        "offset": page * settings.garmin_activity_page_size,
                    },
                )
                rows = payload.get("results", [] if payload.get("no_data") else None)
                if not isinstance(rows, list):
                    raise ValueError("Invalid activity response")
                result["activities"].extend(row for row in rows if isinstance(row, dict))
                if len(rows) < settings.garmin_activity_page_size:
                    break
            else:
                result["errors"].append(
                    "Activity pagination limit reached; sync a shorter date range to finish."
                )
        except (garmin_mcp.GarminUnavailableError, ValueError):
            result["errors"].append("Garmin activity search was incomplete; retry this date range.")
        candidates = [
            row for row in result["activities"] if str(row.get("activityId")) not in detailed_ids
        ]
        result["details_deferred"] = max(0, len(candidates) - settings.garmin_detail_limit)
        for row in candidates[: settings.garmin_detail_limit]:
            activity_id = row.get("activityId")
            if not isinstance(activity_id, int):
                continue
            try:
                detail = await client.call("garmin_get_activity", {"activity_id": activity_id})
                if detail.get("activityId") != activity_id:
                    raise ValueError("Mismatched activity detail")
                result["details"][str(activity_id)] = detail
            except (garmin_mcp.GarminUnavailableError, ValueError):
                result["errors"].append(f"Details for Garmin activity {activity_id} are pending.")
                continue
            try:
                workout = await client.call(
                    "garmin_get_activity_workouts", {"activity_id": activity_id}
                )
                result["workouts"][str(activity_id)] = workout
            except garmin_mcp.GarminUnavailableError:
                # A workout prescription is optional; do not fabricate one from splits.
                result["errors"].append(
                    f"Workout steps for Garmin activity {activity_id} are unavailable."
                )
        lap_candidates = [
            row for row in result["activities"] if str(row.get("activityId")) not in lapped_ids
        ]
        result["laps_deferred"] = max(0, len(lap_candidates) - settings.garmin_fit_limit)
        for row in lap_candidates[: settings.garmin_fit_limit]:
            activity_id = row.get("activityId")
            if not isinstance(activity_id, int):
                continue
            try:
                saved = await client.call("garmin_download_activity", {"activity_id": activity_id})
                result["laps"][str(activity_id)] = garmin_fit.parse_laps(
                    _read_download(saved, activity_id)
                )
            except garmin_mcp.GarminToolMissingError:
                result["errors"].append(
                    "Lap data needs garmin_download_activity; update garmin-personal-mcp."
                )
                break
            except (
                garmin_mcp.GarminUnavailableError,
                garmin_fit.FitParseError,
                OSError,
                ValueError,
            ):
                result["errors"].append(
                    f"Lap data for Garmin activity {activity_id} is pending; sync again."
                )
        if hrv_nights_done is not None:
            nights = []
            day = end
            while day >= start and len(nights) < settings.garmin_hrv_night_limit:
                if day.isoformat() not in hrv_nights_done:
                    nights.append(day)
                day -= timedelta(days=1)
            for night in nights:
                try:
                    payload = await client.call("garmin_get_hrv", {"date": night.isoformat()})
                except (garmin_mcp.GarminUnavailableError, ValueError):
                    continue  # optional detail; the nightly summary is already stored
                if isinstance(payload.get("hrvReadings"), list) and payload["hrvReadings"]:
                    result["hrv_nights"][night.isoformat()] = payload
        if getattr(client, "rate_limited", False):
            result["errors"].append(
                "Garmin rate limit persists; wait at least one minute before retrying this range."
            )
    return result


def _candidates(db: Session, activity: models.GarminActivity) -> list[models.CompletedSession]:
    settings = get_settings()
    if not activity.start_time_local or activity.distance_m is None:
        return []
    start = datetime.fromisoformat(activity.start_time_local)
    rows = core.list_completed_sessions(db)
    linked = set(
        db.scalars(
            select(models.GarminActivity.completed_session_id).where(
                models.GarminActivity.completed_session_id.is_not(None)
            )
        )
    )
    matches = []
    for row in rows:
        if (
            row.id in linked
            or row.sport != Sport.RUNNING
            or row.session_date != activity.activity_date
            or not row.running
            or row.running.distance_km is None
        ):
            continue
        tolerance = max(100, activity.distance_m * settings.garmin_match_distance_fraction)
        if abs(row.running.distance_km * 1000 - activity.distance_m) > tolerance:
            continue
        if row.start_time is not None:
            if (
                abs((datetime.combine(row.session_date, row.start_time) - start).total_seconds())
                > settings.garmin_match_seconds
            ):
                continue
        elif (
            activity.timer_seconds is None
            or abs(row.duration_minutes * 60 - activity.timer_seconds)
            > settings.garmin_match_seconds
        ):
            continue
        matches.append(row)
    return matches


def _apply_objective(activity: models.GarminActivity, completed: models.CompletedSession) -> None:
    if activity.timer_seconds and activity.timer_seconds > 0:
        completed.duration_minutes = activity.timer_seconds / 60
    if completed.running is None:
        completed.running = models.RunningSessionDetail()
    detail = completed.running
    if activity.distance_m is not None:
        detail.distance_km = activity.distance_m / 1000
    fields = {
        "average_pace_seconds_per_km": "average_pace_seconds_per_km",
        "average_hr": "average_hr",
        "max_hr": "maximum_hr",
        "elevation_m": "elevation_m",
        "cadence": "cadence",
        "power_w": "power_watts",
    }
    for source, target in fields.items():
        value = activity.metrics.get(source)
        if value is not None:
            setattr(
                detail, target, round(value) if target in {"average_hr", "maximum_hr"} else value
            )
    # Provider summaries are NOT laps. Historical laps remain explicitly historical
    # evidence; this importer never relabels them as Garmin lap measurements.
    activity.needs_review = completed.rpe is None or completed.workout_type == "UNCLASSIFIED"


def ingest_activity(
    db: Session,
    summary: dict[str, Any],
    detail: dict[str, Any] | None,
    workout: dict[str, Any] | None,
    laps: dict[str, Any] | None = None,
    link_to: models.CompletedSession | None = None,
) -> tuple[models.GarminActivity, bool]:
    values = activity_values(summary, detail)
    external_id = values["external_activity_id"]
    item = db.scalar(
        select(models.GarminActivity).where(
            models.GarminActivity.external_activity_id == external_id
        )
    )
    new = item is None
    if item is None:
        item = models.GarminActivity(**values)
        db.add(item)
    else:
        values["metrics"] = {
            **item.metrics,
            **{k: v for k, v in values["metrics"].items() if v is not None},
        }
        for key, value in values.items():
            if value is not None and (key != "split_summaries" or value):
                setattr(item, key, value)
    item.synced_at = datetime.now(UTC)
    _snapshot(db, "activity_summary", external_id, summary)
    if detail:
        _snapshot(db, "activity_detail", external_id, detail)
        item.detail_synced_at = datetime.now(UTC)
    if workout:
        _snapshot(db, "activity_workouts", external_id, workout)
        rows = workout.get("results")
        if isinstance(rows, list):
            item.workouts = rows
    if laps and laps.get("laps"):
        _apply_laps(db, item, laps)
    db.flush()
    completed = (
        db.get(models.CompletedSession, item.completed_session_id)
        if item.completed_session_id
        else None
    )
    if item.excluded_at is not None:
        item.link_status = "EXCLUDED"
        return item, new
    if completed is None and link_to is not None:
        # The athlete chose this workout explicitly (Workout Log -> Sync with Garmin FIT).
        completed = link_to
        item.completed_session = completed
        item.link_status = "MATCHED"
        item.candidate_session_ids = []
    if completed is None:
        matches = _candidates(db, item)
        if len(matches) == 1:
            completed = matches[0]
            item.completed_session = completed
            item.link_status = "MATCHED"
        elif len(matches) > 1:
            item.candidate_session_ids = [row.id for row in matches]
            item.link_status = "NEEDS_MATCH"
            item.needs_review = True
            return item, new
        elif item.timer_seconds and item.timer_seconds > 0:
            completed = core.create_completed_session(
                db,
                {
                    "date": item.activity_date,
                    "start_time": datetime.fromisoformat(item.start_time_local).time()
                    if item.start_time_local
                    else None,
                    "workout_kind": "RUNNING",
                    "session_type": "UNCLASSIFIED",
                    "title": item.title,
                    "duration_minutes": item.timer_seconds / 60,
                    "distance_km": item.distance_m / 1000 if item.distance_m is not None else None,
                    "rpe": None,
                },
                commit=False,
            )
            item.completed_session = completed
            item.link_status = "CREATED"
        else:
            item.link_status = "INCOMPLETE"
    if completed:
        _apply_objective(item, completed)
    db.flush()
    return item, new


def ingest_daily(db: Session, day: date, sections: dict[str, Any]) -> bool:
    item = db.get(models.GarminDailyMetric, day)
    rows = {key: (mapping or {}).get(day.isoformat()) for key, mapping in sections.items()}
    if item is None and not any(rows.values()):
        return False
    if item is None:
        item = models.GarminDailyMetric(date=day)
        db.add(item)
    statuses = dict(item.sections or {})
    now = datetime.now(UTC)
    any_available = False
    for section in SECTIONS:
        row = rows.get(section)
        previous = statuses.get(section, {})
        status = "ERROR" if sections.get(section) is None else "MISSING"
        if isinstance(row, dict) and not row.get("error"):
            converted = daily_values(section, row)
            if any(value is not None for value in converted.values()):
                for key, value in converted.items():
                    if value is not None:
                        setattr(item, key, int(value) if key == "steps" else value)
                _snapshot(db, section, day.isoformat(), row)
                status = "AVAILABLE"
                any_available = True
        missing_fields = [
            key for key, value in daily_values(section, row or {}).items() if value is None
        ]
        statuses[section] = {
            "missing_fields": missing_fields,
            "status": status,
            "attempted_at": now.isoformat(),
            "observed_at": now.isoformat()
            if status == "AVAILABLE"
            else previous.get("observed_at"),
        }
    item.sections = statuses
    if any_available:
        item.synced_at = now
    db.flush()
    return any_available


def sync(db: Session, start: date | None = None, end: date | None = None) -> dict[str, Any]:
    settings = get_settings()
    today = _today(db)
    end = end or today
    start = start or end - timedelta(days=settings.garmin_sync_default_days - 1)
    if start > end or (end - start).days >= settings.garmin_sync_max_days or end > today:
        raise ValueError(
            f"Choose a past/present date range of at most {settings.garmin_sync_max_days} days."
        )
    if not _sync_lock.acquire(blocking=False):
        raise ValueError("A Garmin sync is already running. Wait for it to finish.")
    run = models.GarminSyncRun(start_date=start, end_date=end, status="RUNNING")
    run_id = None
    try:
        db.add(run)
        db.commit()
        run_id = run.id
        detailed = set(
            db.scalars(
                select(models.GarminActivity.external_activity_id).where(
                    models.GarminActivity.detail_synced_at.is_not(None),
                    models.GarminActivity.activity_date < today,
                )
            )
        )
        reparse_saved_fit_files(db)
        lapped = {
            item.external_activity_id
            for item in db.scalars(
                select(models.GarminActivity).where(
                    models.GarminActivity.laps_synced_at.is_not(None)
                )
            )
            if (item.laps_meta or {}).get("parser_version") == garmin_fit.PARSER_VERSION
        }
        hrv_done = set(
            db.scalars(
                select(models.ProviderPayload.external_key).where(
                    models.ProviderPayload.kind == "hrv_night",
                    models.ProviderPayload.external_key.between(start.isoformat(), end.isoformat()),
                )
            )
        )
        payload = asyncio.run(_fetch(start, end, detailed, lapped, hrv_done))
        counts = {
            "activities": 0,
            "new_activities": 0,
            "matched_existing": 0,
            "days": 0,
            "days_missing": 0,
            "details_deferred": payload.get("details_deferred", 0),
            "laps": len(payload.get("laps", {})),
            "laps_deferred": payload.get("laps_deferred", 0),
        }
        errors = list(payload["errors"])
        for summary in payload["activities"]:
            try:
                # Reject malformed input before any record for that activity is changed.
                parsed = activity_values(summary)
                if not start <= parsed["activity_date"] <= end:
                    raise ValueError("Activity outside requested range")
                key = str(summary["activityId"])
                with db.begin_nested():
                    item, new = ingest_activity(
                        db,
                        summary,
                        payload["details"].get(key),
                        payload["workouts"].get(key),
                        payload.get("laps", {}).get(key),
                    )
                counts["activities"] += 1
                counts["new_activities"] += int(new)
                counts["matched_existing"] += int(new and item.link_status == "MATCHED")
            except (ValueError, TypeError, KeyError):
                errors.append(
                    "An invalid Garmin activity was skipped; source date/ID/metrics need review."
                )
        for night, readings in payload.get("hrv_nights", {}).items():
            _snapshot(db, "hrv_night", night, readings)
        day = start
        while day <= end:
            populated = ingest_daily(db, day, payload["daily"])
            counts["days"] += int(populated)
            counts["days_missing"] += int(not populated)
            day += timedelta(days=1)
        run.counts = counts
        run.errors = errors
        run.status = (
            "PARTIAL"
            if errors
            or counts["days_missing"]
            or counts["details_deferred"]
            or counts["laps_deferred"]
            else "SUCCESS"
        )
        if not counts["activities"] and not counts["days"] and errors:
            run.status = "FAILED"
        run.completed_at = datetime.now(UTC)
        db.commit()
        return sync_public(run)
    except Exception as exc:
        logging.getLogger(__name__).exception("Garmin sync failed")
        db.rollback()
        failed = db.get(models.GarminSyncRun, run_id) if run_id else None
        if failed is None:
            if isinstance(exc, (OperationalError, PermissionError)):
                raise
            raise garmin_mcp.GarminUnavailableError("Unable to save Garmin sync history.") from exc
        failed.status = "FAILED"
        failed.completed_at = datetime.now(UTC)
        if isinstance(exc, (OperationalError, OSError)):
            failed.errors = ["Local storage unavailable. Check disk space and file permissions."]
        elif isinstance(exc, garmin_mcp.GarminUnavailableError):
            failed.errors = [str(exc)]
        else:
            failed.errors = ["Garmin data could not be processed. Check the local server log."]
        db.commit()
        if isinstance(exc, garmin_mcp.GarminUnavailableError):
            raise
        raise garmin_mcp.GarminUnavailableError(failed.errors[0]) from exc
    finally:
        _sync_lock.release()


def _pick_activity(
    session: models.CompletedSession, rows: list[dict[str, Any]], taken: set[str]
) -> dict[str, Any]:
    """Choose the Garmin run for an unlinked workout; refuse rather than guess."""
    free = [row for row in rows if str(row.get("activityId")) not in taken]
    if not free:
        raise LookupError(
            "Garmin has no unlinked running activity on this date. If the run is already "
            "imported as another workout, delete the duplicate first."
        )
    distance = session.running.distance_km if session.running else None
    if session.start_time is not None:

        def start_gap(row: dict[str, Any]) -> float:
            try:
                local = datetime.fromisoformat(str(row.get("startTimeLocal")))
            except ValueError:
                return float("inf")
            return abs(
                (local - datetime.combine(session.session_date, session.start_time)).total_seconds()
            )

        best = min(free, key=start_gap)
        if start_gap(best) <= 45 * 60:
            return best
    if distance:
        best = min(free, key=lambda row: abs((row.get("distance") or 0) / 1000 - distance))
        if abs((best.get("distance") or 0) / 1000 - distance) <= max(0.5, distance * 0.15):
            return best
    if len(free) == 1:
        return free[0]
    raise LookupError(
        f"Garmin has {len(free)} runs on this date and none clearly matches this workout's "
        "start time or distance."
    )


async def _fetch_one(day: date, activity_id: int | None) -> dict[str, Any]:
    result: dict[str, Any] = {"rows": [], "detail": None, "workout": None, "laps": None}
    result["errors"] = []
    async with garmin_mcp.connect() as client:
        payload = await client.call(
            "garmin_search_activities",
            {
                "activity_type": "running",
                "start": day.isoformat(),
                "end": day.isoformat(),
                "limit": 20,
                "offset": 0,
            },
        )
        rows = payload.get("results", [] if payload.get("no_data") else None)
        if not isinstance(rows, list):
            raise garmin_mcp.GarminUnavailableError("Garmin activity search returned no list.")
        result["rows"] = [row for row in rows if isinstance(row, dict)]
        if activity_id is None:
            return result
        result["detail"] = await client.call("garmin_get_activity", {"activity_id": activity_id})
        try:
            result["workout"] = await client.call(
                "garmin_get_activity_workouts", {"activity_id": activity_id}
            )
        except garmin_mcp.GarminUnavailableError:
            result["errors"].append("Garmin workout steps were unavailable.")
        try:
            saved = await client.call("garmin_download_activity", {"activity_id": activity_id})
            result["laps"] = garmin_fit.parse_laps(_read_download(saved, activity_id))
        except garmin_mcp.GarminToolMissingError:
            result["errors"].append(
                "Lap data needs garmin_download_activity; update garmin-personal-mcp."
            )
        except (garmin_mcp.GarminUnavailableError, garmin_fit.FitParseError, OSError, ValueError):
            result["errors"].append("The FIT file could not be downloaded or read; try again.")
    return result


def sync_session(db: Session, session_id: int) -> dict[str, Any]:
    """Re-import one workout's Garmin activity: summary, detail and FIT laps.

    A workout that is not linked yet is matched to that day's Garmin run by start time,
    then distance; ambiguous days are refused instead of guessed.
    """
    session = core.get_completed_session(db, session_id)
    if session.sport != Sport.RUNNING:
        raise ValueError("Only running workouts come from Garmin.")
    if not _sync_lock.acquire(blocking=False):
        raise ValueError("A Garmin sync is already running. Wait for it to finish.")
    try:
        linked = session.garmin_activity
        day = linked.activity_date if linked else session.session_date
        first = asyncio.run(_fetch_one(day, int(linked.external_activity_id) if linked else None))
        if linked:
            fetched = first
            summary = next(
                (
                    row
                    for row in first["rows"]
                    if str(row.get("activityId")) == linked.external_activity_id
                ),
                None,
            )
        else:
            taken = set(
                db.scalars(
                    select(models.GarminActivity.external_activity_id).where(
                        models.GarminActivity.completed_session_id.is_not(None)
                    )
                )
            )
            summary = _pick_activity(session, first["rows"], taken)
            fetched = asyncio.run(_fetch_one(day, int(summary["activityId"])))
        detail = fetched["detail"]
        if not isinstance(detail, dict) or not detail.get("activityId"):
            raise garmin_mcp.GarminUnavailableError("Garmin did not return this activity.")
        if summary is None:
            dto = detail.get("activityTypeDTO") or {}
            summary = {
                "activityId": detail["activityId"],
                "activityName": detail.get("activityName"),
                "activityType": {"typeKey": dto.get("typeKey", "running")},
            }
        existing = db.scalar(
            select(models.GarminActivity).where(
                models.GarminActivity.external_activity_id == str(summary["activityId"])
            )
        )
        if existing and existing.completed_session_id not in (None, session.id):
            raise LookupError(
                f"This Garmin run is already linked to workout #{existing.completed_session_id}."
            )
        with db.begin_nested():
            item, _new = ingest_activity(
                db, summary, detail, fetched["workout"], fetched["laps"], link_to=session
            )
        db.commit()
        db.refresh(session)
        return {
            "session": serializers.completed_session(core.get_completed_session(db, session.id)),
            "garmin_activity_id": item.external_activity_id,
            "laps": len(item.laps or []),
            "strides": stride_rules.count(session),
            "errors": fetched["errors"],
        }
    finally:
        _sync_lock.release()


def _missing_fit(db: Session) -> list[models.GarminActivity]:
    """Imported runs that still need their FIT file downloaded, newest first."""
    rows = db.scalars(
        select(models.GarminActivity)
        .where(models.GarminActivity.excluded_at.is_(None))
        .order_by(models.GarminActivity.activity_date.desc(), models.GarminActivity.id.desc())
    )
    # A file already on disk is re-read locally (see reparse_saved_fit_files), not downloaded.
    return [
        item
        for item in rows
        if (item.laps_meta or {}).get("parser_version") != garmin_fit.PARSER_VERSION
        and not fit_path(item.external_activity_id).is_file()
    ]


async def _download_fits(activity_ids: list[int]) -> dict[str, Any]:
    result: dict[str, Any] = {"laps": {}, "failed": [], "errors": []}
    async with garmin_mcp.connect() as client:
        for activity_id in activity_ids:
            try:
                saved = await client.call("garmin_download_activity", {"activity_id": activity_id})
                result["laps"][str(activity_id)] = garmin_fit.parse_laps(
                    _read_download(saved, activity_id)
                )
            except garmin_mcp.GarminToolMissingError:
                result["errors"].append(
                    "Lap data needs garmin_download_activity; update garmin-personal-mcp."
                )
                result["failed"].extend(
                    str(a) for a in activity_ids if str(a) not in result["laps"]
                )
                break
            except (
                garmin_mcp.GarminUnavailableError,
                garmin_fit.FitParseError,
                OSError,
                ValueError,
            ):
                result["failed"].append(str(activity_id))
        if getattr(client, "rate_limited", False):
            result["errors"].append("Garmin is rate limiting; wait a minute and continue.")
    return result


def fit_backfill_status(db: Session) -> dict[str, Any]:
    missing = _missing_fit(db)
    total = db.scalar(
        select(func.count())
        .select_from(models.GarminActivity)
        .where(models.GarminActivity.excluded_at.is_(None))
    )
    return {
        "total": total or 0,
        "missing": len(missing),
        "parser_version": garmin_fit.PARSER_VERSION,
    }


def backfill_fit(db: Session, limit: int = 6, skip: list[str] | None = None) -> dict[str, Any]:
    """Download original FIT files for runs that do not have one yet, a few at a time.

    Read-only on Garmin. Already-downloaded files are re-read locally first, so only truly
    missing files cost a Garmin request.
    """
    if not 1 <= limit <= 20:
        raise ValueError("Download between 1 and 20 files per request.")
    skipped = set(skip or [])
    reparsed = reparse_saved_fit_files(db)
    pending = [item for item in _missing_fit(db) if item.external_activity_id not in skipped]
    batch = pending[:limit]
    if not batch:
        return {
            "downloaded": 0,
            "reparsed": reparsed,
            "failed": [],
            "errors": [],
            **fit_backfill_status(db),
        }
    if not _sync_lock.acquire(blocking=False):
        raise ValueError("A Garmin sync is already running. Wait for it to finish.")
    try:
        fetched = asyncio.run(_download_fits([int(item.external_activity_id) for item in batch]))
        downloaded = 0
        for item in batch:
            laps = fetched["laps"].get(item.external_activity_id)
            if not laps or not laps.get("laps"):
                continue
            with db.begin_nested():
                _apply_laps(db, item, laps)
            downloaded += 1
        db.commit()
    finally:
        _sync_lock.release()
    return {
        "downloaded": downloaded,
        "reparsed": reparsed,
        "failed": fetched["failed"],
        "errors": fetched["errors"],
        **fit_backfill_status(db),
    }


def sync_public(run: models.GarminSyncRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "status": run.status,
        "start_date": run.start_date.isoformat(),
        "end_date": run.end_date.isoformat(),
        "started_at": run.started_at.isoformat(),
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        "counts": run.counts,
        "errors": run.errors,
    }


def activity_public(db: Session, item: models.GarminActivity) -> dict[str, Any]:
    completed = (
        core.get_completed_session(db, item.completed_session_id)
        if item.completed_session_id
        else None
    )
    plans = list(
        db.scalars(
            select(models.PlannedSession).where(
                models.PlannedSession.session_date == item.activity_date,
                models.PlannedSession.sport == Sport.RUNNING,
                models.PlannedSession.status.in_([PlanStatus.PLANNED, PlanStatus.MODIFIED]),
            )
        )
    )
    return {
        "id": item.id,
        "external_activity_id": item.external_activity_id,
        "date": item.activity_date.isoformat(),
        "title": item.title,
        "distance_km": item.distance_m / 1000 if item.distance_m is not None else None,
        "timer_seconds": item.timer_seconds,
        "elapsed_seconds": item.elapsed_seconds,
        "moving_seconds": item.moving_seconds,
        "metrics": item.metrics,
        "split_summaries": item.split_summaries,
        "laps": item.laps or [],
        "laps_meta": item.laps_meta or {},
        "workouts": item.workouts,
        "completed_session": serializers.completed_session(completed) if completed else None,
        "link_status": item.link_status,
        "candidate_session_ids": item.candidate_session_ids,
        "needs_review": item.needs_review,
        "suggested_plans": [serializers.planned_session(plan) for plan in plans],
        "detail_synced_at": item.detail_synced_at.isoformat() if item.detail_synced_at else None,
    }


def inbox(db: Session) -> list[dict[str, Any]]:
    return [
        activity_public(db, item)
        for item in db.scalars(
            select(models.GarminActivity)
            .where(
                models.GarminActivity.needs_review.is_(True),
                models.GarminActivity.excluded_at.is_(None),
            )
            .order_by(models.GarminActivity.activity_date.desc())
        )
    ]


def review(db: Session, activity_id: int, values: dict[str, Any]) -> dict[str, Any]:
    item = db.get(models.GarminActivity, activity_id)
    if item is None or item.excluded_at:
        raise LookupError("Garmin run not found")
    requested = values.get("completed_session_id")
    if item.link_status == "NEEDS_MATCH":
        if requested not in item.candidate_session_ids:
            raise ValueError("Choose the existing workout that matches this Garmin activity.")
        if db.scalar(
            select(models.GarminActivity.id).where(
                models.GarminActivity.completed_session_id == requested,
                models.GarminActivity.id != item.id,
            )
        ):
            raise ValueError("That workout is already linked to another Garmin activity.")
        item.completed_session = core.get_completed_session(db, requested)
        db.flush()
        item.link_status = "MATCHED"
    if not item.completed_session_id:
        raise ValueError("Garmin has not provided enough objective data to create this workout.")
    completed = core.get_completed_session(db, item.completed_session_id)
    plan_id = values.get("planned_session_id")
    if plan_id is not None:
        plan = db.get(models.PlannedSession, plan_id)
        if not plan or plan.sport != Sport.RUNNING or plan.session_date != item.activity_date:
            raise ValueError("Choose a running plan on this activity's date.")
        if db.scalar(
            select(models.CompletedSession.id).where(
                models.CompletedSession.planned_session_id == plan_id,
                models.CompletedSession.id != completed.id,
            )
        ):
            raise ValueError("This plan already has a completed workout.")
        if completed.planned_session_id not in (None, plan.id):
            raise ValueError(
                "This workout is already linked to a different plan; edit it in Workout Log."
            )
        completed.planned_session_id = plan.id
        if plan.status != PlanStatus.COMPLETED:
            core.update_planned_session(
                db,
                plan,
                {"status": "COMPLETED"},
                "Athlete confirmed Garmin activity link",
                commit=False,
            )
    if values.get("session_type") is not None:
        completed.workout_type = values["session_type"]
    if values.get("title"):
        completed.title = values["title"].strip()[:200] or completed.title
    if "notes" in values:
        completed.notes = values["notes"] or ""
    if "rpe" in values:
        completed.rpe = values["rpe"]
    if "stride_check" in values:
        if values["stride_check"] not in (None, *stride_rules.CHECKS):
            raise ValueError("Stride check must be NONE, PRESENT or empty.")
        completed.athlete_stride_check = values["stride_check"]
    if "subjective_feedback_text" in values:
        completed.subjective_feedback_text = values["subjective_feedback_text"]
        completed.subjective_feedback_source = values.get("subjective_feedback_source") or "NONE"
        completed.subjective_feedback_created_at = (
            datetime.now(UTC) if completed.subjective_feedback_text else None
        )
    _apply_objective(item, completed)
    db.commit()
    return serializers.completed_session(completed)


def data_status(db: Session) -> dict[str, Any]:
    today = _today(db)
    daily = list(
        db.scalars(
            select(models.GarminDailyMetric)
            .order_by(models.GarminDailyMetric.date.desc())
            .limit(31)
        )
    )
    runs = list(
        db.scalars(select(models.GarminSyncRun).order_by(models.GarminSyncRun.id.desc()).limit(8))
    )
    measurement_columns = [
        getattr(models.GarminDailyMetric, key)
        for section in SECTIONS
        for key in daily_values(section, {})
    ]
    return {
        "available": available(),
        "timezone": core.get_profile(db).timezone,
        "today": today.isoformat(),
        "activity_count": db.scalar(select(func.count()).select_from(models.GarminActivity)),
        "daily_count": db.scalar(
            select(func.count())
            .select_from(models.GarminDailyMetric)
            .where(or_(*(column.is_not(None) for column in measurement_columns)))
        ),
        "first_activity_date": db.scalar(select(func.min(models.GarminActivity.activity_date))),
        "last_activity_date": db.scalar(select(func.max(models.GarminActivity.activity_date))),
        "runs": [sync_public(run) for run in runs],
        "days": [
            {
                column.name: (
                    getattr(row, column.name).isoformat()
                    if isinstance(getattr(row, column.name), (date, datetime))
                    else getattr(row, column.name)
                )
                for column in models.GarminDailyMetric.__table__.columns
            }
            for row in daily
        ],
    }
