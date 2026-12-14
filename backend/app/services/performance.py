"""Running performance views built from stored FIT analysis: heart-rate zones, best efforts,
per-run streams and comparison with similar runs.

Everything here is derived from the watch's own records. Nothing is estimated when a run
has no FIT file; such runs are counted as "without data" instead.
"""

from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app import models
from app.enums import Sport
from app.services import core, garmin, garmin_fit

# Joe Friel's running zones as a share of lactate-threshold heart rate (lower bounds).
ZONE_MODEL = "FRIEL_LTHR_RUN"
ZONES: tuple[tuple[int, str, float], ...] = (
    (1, "Recovery / easy", 0.0),
    (2, "Aerobic", 0.85),
    (3, "Tempo", 0.90),
    (4, "Sub-threshold", 0.95),
    (5, "Threshold and above", 1.00),
)


def _analysis(row: models.CompletedSession) -> dict[str, Any]:
    activity = row.garmin_activity
    if activity is None:
        return {}
    return (activity.laps_meta or {}).get("analysis") or {}


def _runs(db: Session) -> list[models.CompletedSession]:
    return [row for row in core.list_completed_sessions(db) if row.sport == Sport.RUNNING]


def _latest_watch_zones(runs: list[models.CompletedSession]) -> dict[str, Any] | None:
    for row in sorted(
        runs, key=lambda r: (r.session_date, r.start_time is None, r.start_time), reverse=True
    ):
        zones = _analysis(row).get("watch_hr_zones")
        if zones and (zones.get("threshold_hr") or zones.get("max_hr")):
            return {**zones, "date": row.session_date.isoformat()}
    return None


def zone_bounds(lthr: int) -> list[dict[str, Any]]:
    lows = [round(lthr * share) if share else 0 for _zone, _label, share in ZONES]
    result = []
    for index, (zone, label, _share) in enumerate(ZONES):
        high = lows[index + 1] - 1 if index + 1 < len(lows) else None
        result.append(
            {"zone": zone, "label": label, "min_bpm": lows[index] or None, "max_bpm": high}
        )
    return result


def zone_settings(db: Session, runs: list[models.CompletedSession] | None = None) -> dict[str, Any]:
    profile = core.get_profile(db)
    watch = _latest_watch_zones(runs if runs is not None else _runs(db))
    lthr = profile.lactate_threshold_hr
    lthr_source = "ATHLETE" if lthr else None
    if lthr is None and watch and watch.get("threshold_hr"):
        lthr = int(watch["threshold_hr"])
        lthr_source = "GARMIN_WATCH"
    max_hr = profile.max_hr
    max_source = "ATHLETE" if max_hr else None
    if max_hr is None and watch and watch.get("max_hr"):
        max_hr = int(watch["max_hr"])
        max_source = "GARMIN_WATCH"
    return {
        "model": ZONE_MODEL,
        "lactate_threshold_hr": lthr,
        "lactate_threshold_source": lthr_source,
        "max_hr": max_hr,
        "max_hr_source": max_source,
        "athlete_lactate_threshold_hr": profile.lactate_threshold_hr,
        "athlete_max_hr": profile.max_hr,
        "watch": watch,
        "zones": zone_bounds(lthr) if lthr else [],
    }


def update_zone_settings(db: Session, lthr: int | None, max_hr: int | None) -> dict[str, Any]:
    for name, value in (("lactate threshold", lthr), ("max heart rate", max_hr)):
        if value is not None and not 100 <= value <= 230:
            raise ValueError(f"Enter a {name} between 100 and 230 bpm, or leave it empty.")
    if lthr is not None and max_hr is not None and lthr >= max_hr:
        raise ValueError("Lactate threshold must be below max heart rate.")
    profile = core.get_profile(db)
    profile.lactate_threshold_hr = lthr
    profile.max_hr = max_hr
    db.commit()
    return zone_settings(db)


def zone_seconds(histogram: dict[str, float] | None, zones: list[dict[str, Any]]) -> list[float]:
    result = [0.0] * len(zones)
    if not histogram or not zones:
        return result
    for bpm_text, seconds in histogram.items():
        bpm = int(bpm_text)
        index = 0
        for position, zone in enumerate(zones):
            if zone["min_bpm"] is None or bpm >= zone["min_bpm"]:
                index = position
        result[index] += float(seconds)
    return [round(value, 1) for value in result]


def weekly_zones(db: Session, end: date, weeks: int) -> dict[str, Any]:
    """Time in each zone per rolling 7-day block ending on ``end`` (not Mon–Sun weeks)."""
    if not 1 <= weeks <= 104:
        raise ValueError("Choose between 1 and 104 weeks.")
    runs = _runs(db)
    settings = zone_settings(db, runs)
    zones = settings["zones"]
    first = end - timedelta(days=weeks * 7 - 1)
    buckets = []
    for index in range(weeks):
        start = first + timedelta(days=index * 7)
        stop = start + timedelta(days=6)
        chosen = [row for row in runs if start <= row.session_date <= stop]
        seconds = [0.0] * len(zones)
        with_data = 0
        for row in chosen:
            histogram = _analysis(row).get("hr_histogram")
            if histogram:
                with_data += 1
                for position, value in enumerate(zone_seconds(histogram, zones)):
                    seconds[position] += value
        buckets.append(
            {
                "start": start.isoformat(),
                "end": stop.isoformat(),
                "runs": len(chosen),
                "runs_with_hr": with_data,
                "zone_seconds": [round(value) for value in seconds],
            }
        )
    totals = [sum(bucket["zone_seconds"][i] for bucket in buckets) for i in range(len(zones))]
    return {
        "end": end.isoformat(),
        "weeks": weeks,
        "settings": settings,
        "buckets": buckets,
        "total_zone_seconds": totals,
        "runs": sum(bucket["runs"] for bucket in buckets),
        "runs_with_hr": sum(bucket["runs_with_hr"] for bucket in buckets),
    }


def records(db: Session, today: date) -> dict[str, Any]:
    """Best efforts per standard distance: all time, last 12 months, last 90 days, top 5."""
    runs = _runs(db)
    efforts: dict[str, list[dict[str, Any]]] = {}
    with_data = 0
    for row in runs:
        found = _analysis(row).get("best_efforts")
        if found is None:
            continue
        with_data += 1
        for effort in found:
            efforts.setdefault(effort["name"], []).append(
                {
                    **effort,
                    "session_id": row.id,
                    "date": row.session_date.isoformat(),
                    "title": row.title or row.workout_type,
                    "session_type": row.workout_type,
                }
            )
    result = []
    for name, distance in garmin_fit.BEST_EFFORT_DISTANCES:
        rows = sorted(efforts.get(name, []), key=lambda item: item["seconds"])
        if not rows:
            continue

        def best_since(days: int, rows: list[dict[str, Any]] = rows) -> dict[str, Any] | None:
            cutoff = (today - timedelta(days=days - 1)).isoformat()
            return next((item for item in rows if item["date"] >= cutoff), None)

        result.append(
            {
                "name": name,
                "distance_m": distance,
                "all_time": rows[0],
                "last_365_days": best_since(365),
                "last_90_days": best_since(90),
                "top": rows[:5],
                "efforts": len(rows),
                "history": sorted(
                    (
                        {
                            "date": item["date"],
                            "seconds": item["seconds"],
                            "session_id": item["session_id"],
                        }
                        for item in rows
                    ),
                    key=lambda item: item["date"],
                ),
            }
        )
    return {"runs": len(runs), "runs_with_data": with_data, "distances": result}


@lru_cache(maxsize=16)
def _cached_streams(path: str, mtime_ns: int) -> dict[str, Any]:
    return garmin_fit.streams(Path(path).read_bytes())


def run_streams(db: Session, session_id: int) -> dict[str, Any]:
    row = core.get_completed_session(db, session_id)
    activity = row.garmin_activity
    if activity is None:
        raise LookupError("This run has no Garmin activity, so there is no FIT file to chart.")
    path = garmin.fit_path(activity.external_activity_id)
    if not path.is_file():
        raise LookupError(
            "The FIT file for this run is not downloaded yet. Use Sync with Garmin FIT."
        )
    data = _cached_streams(str(path), path.stat().st_mtime_ns)
    settings = zone_settings(db)
    laps = []
    distance = 0.0
    for lap in activity.laps or []:
        start = distance
        distance += (lap.get("distance_m") or 0) / 1000
        laps.append(
            {"lap": lap.get("lap"), "start_km": round(start, 3), "end_km": round(distance, 3)}
        )
    return {
        "session_id": row.id,
        **data,
        "laps": laps,
        "zones": settings["zones"],
        "zone_seconds": zone_seconds(_analysis(row).get("hr_histogram"), settings["zones"]),
        "lactate_threshold_hr": settings["lactate_threshold_hr"],
    }


# --- similar runs -------------------------------------------------------------------------

_WORK = {"active", "interval"}
_EASY = {"rest", "recovery"}


def reps(laps: list[dict[str, Any]] | None) -> tuple[str | None, list[dict[str, Any]]]:
    """Work repetitions of an interval session, or (None, []) for a continuous run.

    Watch workouts mark recoveries as rest/recovery laps. Manually lapped sessions are
    accepted when laps clearly alternate between fast and slow.
    """
    laps = [lap for lap in laps or [] if (lap.get("timer_seconds") or 0) >= 20]
    if len(laps) < 3:
        return None, []
    intensities = {lap.get("intensity") for lap in laps}
    if intensities & _EASY:
        work = [lap for lap in laps if lap.get("intensity") in _WORK]
        if len(work) >= 2:
            return "WORKOUT_STEPS", work
    if all(lap.get("lap_trigger") == "distance" for lap in laps[:-1]):
        return None, []  # auto laps: a steady run, even when it speeds up
    paces = [lap.get("average_pace_seconds_per_km") for lap in laps]
    if any(p is None for p in paces):
        return None, []
    fast, slow = min(paces), max(paces)
    if slow - fast < 30:
        return None, []
    cut = (fast + slow) / 2
    kinds = ["W" if p < cut else "E" for p in paces]
    work = [lap for lap, kind in zip(laps, kinds, strict=True) if kind == "W"]
    alternations = sum(1 for a, b in zip(kinds, kinds[1:], strict=False) if a != b)
    if len(work) >= 2 and alternations >= 2 * (len(work) - 1):
        return "LAP_PACE", work
    return None, []


def _rep_view(lap: dict[str, Any]) -> dict[str, Any]:
    return {
        "distance_m": lap.get("distance_m"),
        "timer_seconds": lap.get("timer_seconds"),
        "pace_seconds_per_km": lap.get("average_pace_seconds_per_km"),
        "grade_adjusted_pace_seconds_per_km": lap.get("grade_adjusted_pace_seconds_per_km"),
        "average_hr": lap.get("average_hr"),
        "max_hr": lap.get("max_hr"),
        "average_power_w": lap.get("average_power_w"),
        "average_cadence_spm": lap.get("average_cadence_spm"),
    }


def _close(a: float | None, b: float | None, tolerance: float) -> bool:
    return bool(a and b) and abs(a - b) <= tolerance * b


def _same_reps(a: list[dict[str, Any]], b: list[dict[str, Any]]) -> bool:
    if len(a) != len(b):
        return False
    return all(
        _close(x.get("distance_m"), y.get("distance_m"), 0.12)
        or _close(x.get("timer_seconds"), y.get("timer_seconds"), 0.12)
        for x, y in zip(a, b, strict=True)
    )


def _summary(row: models.CompletedSession, rep_laps: list[dict[str, Any]]) -> dict[str, Any]:
    activity = row.garmin_activity
    running = row.running
    metrics = (activity.metrics or {}) if activity else {}
    analysis = _analysis(row)
    distance = running.distance_km if running else None
    seconds = (
        activity.timer_seconds if activity and activity.timer_seconds else row.duration_minutes * 60
    )
    pace = seconds / distance if distance else None
    hr = running.average_hr if running and running.average_hr else metrics.get("average_hr")
    halves = analysis.get("halves") or []
    decoupling = None
    if len(halves) == 2 and all(
        h.get("pace_seconds_per_km") and h.get("average_hr") for h in halves
    ):
        # Pace:HR decoupling — how much efficiency (speed per beat) fell from first to second half.
        first, second = ((1000 / h["pace_seconds_per_km"]) / h["average_hr"] for h in halves)
        decoupling = round((first - second) / first * 100, 1)
    gap = metrics.get("grade_adjusted_pace_seconds_per_km")
    return {
        "session_id": row.id,
        "date": row.session_date.isoformat(),
        "title": row.title or row.workout_type,
        "session_type": row.workout_type,
        "distance_km": round(distance, 2) if distance else None,
        "timer_seconds": round(seconds) if seconds else None,
        "pace_seconds_per_km": round(pace, 1) if pace else None,
        "grade_adjusted_pace_seconds_per_km": round(gap, 1) if gap else None,
        "average_hr": hr,
        # Metres covered per heartbeat at grade-adjusted pace: higher means fitter at the same effort.
        "metres_per_beat": round((1000 / (gap or pace)) * 60 / hr, 2)
        if hr and (gap or pace)
        else None,
        "decoupling_percent": decoupling,
        "cadence_spm": metrics.get("cadence") or (running.cadence if running else None),
        "power_w": metrics.get("power_w"),
        "temperature_c": metrics.get("average_temperature_c"),
        "rpe": row.rpe,
        "reps": [_rep_view(lap) for lap in rep_laps],
    }


def similar(
    db: Session, session_id: int, with_id: int | None = None, limit: int = 10
) -> dict[str, Any]:
    """Runs comparable to this one: same rep structure for intervals, else same type and distance."""
    reference = core.get_completed_session(db, session_id)
    if reference.sport != Sport.RUNNING:
        raise ValueError("Only runs can be compared.")
    ref_activity = reference.garmin_activity
    method, ref_reps = reps(ref_activity.laps if ref_activity else None)
    ref_distance = reference.running.distance_km if reference.running else None
    matches = []
    for row in _runs(db):
        if row.id == reference.id:
            continue
        row_method, row_reps = reps(row.garmin_activity.laps if row.garmin_activity else None)
        if method:
            if not row_method or not _same_reps(row_reps, ref_reps):
                continue
            score = 0.0
        else:
            if row_method:
                continue
            distance = row.running.distance_km if row.running else None
            if (
                not ref_distance
                or not distance
                or abs(distance - ref_distance) > 0.2 * ref_distance
            ):
                continue
            if reference.workout_type != "UNCLASSIFIED" and row.workout_type not in {
                reference.workout_type,
                "UNCLASSIFIED",
            }:
                continue
            score = abs(distance - ref_distance) / ref_distance
        matches.append((score, row, row_reps))
    matches.sort(key=lambda item: (round(item[0], 2), -item[1].session_date.toordinal()))
    chosen = matches[:limit]
    chosen.sort(key=lambda item: item[1].session_date, reverse=True)
    extra = None
    if with_id is not None and with_id != reference.id:
        other = core.get_completed_session(db, with_id)
        if other.sport != Sport.RUNNING:
            raise ValueError("Only runs can be compared.")
        _m, other_reps = reps(other.garmin_activity.laps if other.garmin_activity else None)
        extra = _summary(other, other_reps if method else [])
    return {
        "mode": "INTERVALS" if method else "CONTINUOUS",
        "rep_detection": method,
        "rule": (
            f"Same number of work reps ({len(ref_reps)}) with each rep within 12% of this run's "
            "distance or duration."
            if method
            else "Steady runs of the same run type within ±20% of this run's distance."
        ),
        "reference": _summary(reference, ref_reps),
        "matches": [_summary(row, row_reps) for _score, row, row_reps in chosen],
        "extra": extra,
        "total_matches": len(matches),
    }
