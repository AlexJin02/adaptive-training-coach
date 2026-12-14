from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date

import pytest

from app import models
from app.services import core, garmin, garmin_fit, performance
from tests.test_garmin_fit_laps import sample_fit, summary, zipped

TODAY = date(2026, 9, 10)


def run(
    db,
    activity_id: int,
    day: date,
    laps: list[dict],
    analysis: dict,
    *,
    distance=10000.0,
    kind="EASY",
):
    """An imported Garmin run with given lap rows and FIT analysis."""
    payload = {
        **summary(activity_id),
        "startTimeLocal": f"{day.isoformat()} 07:15:00",
        "startTimeGMT": f"{day.isoformat()} 06:15:00",
        "distance": distance,
        "duration": distance / 3.2,
        "averageSpeed": 3.2,
        "averageHR": 150,
    }
    fit = {"parser_version": garmin_fit.PARSER_VERSION, "laps": laps, "analysis": analysis}
    item, _ = garmin.ingest_activity(db, payload, None, None, fit)
    item.laps = laps
    item.laps_meta = {key: value for key, value in fit.items() if key != "laps"}
    db.commit()
    session = core.get_completed_session(db, item.completed_session_id)
    session.workout_type = kind
    db.commit()
    return session


def lap_row(index, distance, seconds, *, intensity="active", trigger="manual", hr=150):
    return {
        "lap": index,
        "distance_m": distance,
        "timer_seconds": seconds,
        "average_pace_seconds_per_km": seconds / (distance / 1000),
        "average_hr": hr,
        "intensity": intensity,
        "lap_trigger": trigger,
    }


def intervals(reps: int, distance: float = 1000, rest_seconds: float = 90) -> list[dict]:
    rows = [lap_row(1, 2000, 700, intensity="warmup")]
    for _index in range(reps):
        rows.append(lap_row(len(rows) + 1, distance, distance / 1000 * 220, hr=172))
        rows.append(lap_row(len(rows) + 1, 250, rest_seconds, intensity="rest", hr=140))
    rows.append(lap_row(len(rows) + 1, 1500, 520, intensity="cooldown"))
    return rows


def test_parser_v4_adds_heart_rate_histogram_and_best_efforts():
    analysis = garmin_fit.parse_laps(zipped(sample_fit()))["analysis"]
    histogram = analysis["hr_histogram"]
    assert set(histogram) == {"150", "158"}
    assert histogram["150"] == 250 and histogram["158"] == 251
    efforts = {row["name"]: row for row in analysis["best_efforts"]}
    assert list(efforts) == ["400m", "1K", "1 mile"]  # the run is 2 km long
    assert efforts["1K"]["seconds"] == 250 and efforts["1K"]["pace_seconds_per_km"] == 250
    assert efforts["400m"]["seconds"] == 100
    assert analysis["watch_hr_zones"] is None  # this synthetic file has no zone message


def test_gps_jumps_are_not_best_efforts():
    samples = [
        garmin_fit.Sample(t=float(t), d=t * 3.0, v=3.0, hr=150, power=None) for t in range(700)
    ]
    # A 600 m jump in one second: impossible running speed.
    for sample in samples[300:]:
        sample.d += 600
    efforts = {row["name"]: row for row in garmin_fit.best_efforts(samples)}
    # Windows across the jump are skipped; the real 3 m/s efforts are still found.
    assert efforts["400m"]["seconds"] == pytest.approx(400 / 3, abs=0.1)
    assert efforts["1K"]["seconds"] == pytest.approx(1000 / 3, abs=0.1)


def test_friel_zones_from_lactate_threshold():
    zones = performance.zone_bounds(176)
    assert [(z["min_bpm"], z["max_bpm"]) for z in zones] == [
        (None, 149),
        (150, 157),
        (158, 166),
        (167, 175),
        (176, None),
    ]
    seconds = performance.zone_seconds(
        {"140": 60, "150": 30, "158": 20, "175": 10, "180": 5}, zones
    )
    assert seconds == [60, 30, 20, 10, 5]


def test_zone_settings_use_watch_value_until_the_athlete_sets_one(db):
    run(
        db,
        1,
        TODAY,
        [],
        {"watch_hr_zones": {"threshold_hr": 176, "max_hr": 197, "zone_high_bpm": []}},
    )
    settings = performance.zone_settings(db)
    assert (
        settings["lactate_threshold_hr"] == 176
        and settings["lactate_threshold_source"] == "GARMIN_WATCH"
    )
    assert settings["max_hr"] == 197
    updated = performance.update_zone_settings(db, 180, 198)
    assert (
        updated["lactate_threshold_hr"] == 180 and updated["lactate_threshold_source"] == "ATHLETE"
    )
    assert updated["zones"][4]["min_bpm"] == 180
    with pytest.raises(ValueError):
        performance.update_zone_settings(db, 200, 190)
    cleared = performance.update_zone_settings(db, None, None)
    assert cleared["lactate_threshold_hr"] == 176


def test_weekly_zones_use_rolling_seven_day_blocks_and_report_coverage(db):
    watch = {"threshold_hr": 176, "max_hr": 197}
    run(db, 1, TODAY, [], {"watch_hr_zones": watch, "hr_histogram": {"140": 1800, "160": 600}})
    run(db, 2, TODAY - date.resolution * 3, [], {"hr_histogram": {"180": 300}})
    run(db, 3, TODAY - date.resolution * 8, [], {})  # no FIT analysis
    result = performance.weekly_zones(db, TODAY, 2)
    last, first = result["buckets"][1], result["buckets"][0]
    assert last["start"] == "2026-09-04" and last["end"] == "2026-09-10"
    assert last["zone_seconds"] == [1800, 0, 600, 0, 300]
    assert last["runs"] == 2 and last["runs_with_hr"] == 2
    assert first["runs"] == 1 and first["runs_with_hr"] == 0
    assert result["total_zone_seconds"] == [1800, 0, 600, 0, 300]


def test_records_rank_best_efforts_by_window(db):
    def efforts(seconds):
        return {
            "best_efforts": [
                {
                    "name": "5K",
                    "distance_m": 5000,
                    "seconds": seconds,
                    "pace_seconds_per_km": seconds / 5,
                }
            ]
        }

    run(db, 1, date(2025, 3, 1), [], efforts(1200))
    run(db, 2, date(2026, 8, 1), [], efforts(1300))
    run(db, 3, date(2026, 9, 5), [], efforts(1350))
    result = performance.records(db, TODAY)
    five = result["distances"][0]
    assert five["name"] == "5K" and five["all_time"]["seconds"] == 1200
    assert five["last_365_days"]["seconds"] == 1300
    assert five["last_90_days"]["seconds"] == 1300
    assert [row["seconds"] for row in five["top"]] == [1200, 1300, 1350]
    assert [row["date"] for row in five["history"]] == ["2025-03-01", "2026-08-01", "2026-09-05"]


def test_rep_detection_from_workout_steps_lap_pace_and_auto_laps():
    method, work = performance.reps(intervals(6))
    assert method == "WORKOUT_STEPS" and len(work) == 6
    manual = []
    for _index in range(4):
        manual.append(lap_row(len(manual) + 1, 2000, 440, intensity="active"))
        manual.append(lap_row(len(manual) + 1, 400, 150, intensity="active"))
    method, work = performance.reps(manual)
    assert method == "LAP_PACE" and len(work) == 4
    auto = [lap_row(i, 1000, 300 - i * 5, trigger="distance") for i in range(1, 11)]
    assert performance.reps(auto) == (None, [])


def test_similar_runs_match_rep_structure_or_steady_distance(db):
    ref = run(db, 1, TODAY, intervals(6), {}, kind="QUALITY")
    same = run(db, 2, TODAY - date.resolution * 7, intervals(6), {}, kind="QUALITY")
    run(db, 3, TODAY - date.resolution * 14, intervals(4), {}, kind="QUALITY")
    run(db, 4, TODAY - date.resolution * 2, [], {}, kind="QUALITY")
    result = performance.similar(db, ref.id)
    assert result["mode"] == "INTERVALS" and result["rep_detection"] == "WORKOUT_STEPS"
    assert [row["session_id"] for row in result["matches"]] == [same.id]
    assert (
        len(result["reference"]["reps"]) == 6
        and result["reference"]["reps"][0]["average_hr"] == 172
    )

    easy = run(
        db,
        5,
        TODAY,
        [],
        {
            "halves": [
                {"pace_seconds_per_km": 300, "average_hr": 150},
                {"pace_seconds_per_km": 300, "average_hr": 156},
            ]
        },
        distance=8000,
    )
    near = run(db, 6, TODAY - date.resolution, [], {}, distance=8500)
    run(db, 7, TODAY - date.resolution * 4, [], {}, distance=12000)
    steady = performance.similar(db, easy.id)
    assert steady["mode"] == "CONTINUOUS"
    assert [row["session_id"] for row in steady["matches"]] == [near.id]
    assert steady["reference"]["decoupling_percent"] == pytest.approx(3.8, abs=0.1)
    manual = performance.similar(db, easy.id, ref.id)
    assert manual["extra"]["session_id"] == ref.id and manual["extra"]["reps"] == []


def fake_downloads(tmp_path, calls, failing: set[int] = frozenset()):
    class FakeClient:
        rate_limited = False

        async def call(self, name, args):
            assert name == "garmin_download_activity"
            calls.append(args["activity_id"])
            if args["activity_id"] in failing:
                raise garmin.garmin_mcp.GarminUnavailableError("busy")
            path = tmp_path / f"activity-{args['activity_id']}.zip"
            path.write_bytes(zipped(sample_fit(), args["activity_id"]))
            return {"path": str(path)}

    @asynccontextmanager
    async def connect():
        yield FakeClient()

    return connect


def test_fit_backfill_downloads_missing_files_in_batches(db, tmp_path, monkeypatch):
    monkeypatch.setattr(garmin.get_settings(), "garmin_fit_dir", tmp_path)
    calls: list[int] = []
    monkeypatch.setattr(garmin.garmin_mcp, "connect", fake_downloads(tmp_path, calls, {12}))
    for activity_id in (11, 12, 13):
        garmin.ingest_activity(
            db,
            {**summary(activity_id), "startTimeLocal": f"2026-09-0{activity_id - 10} 07:15:00"},
            None,
            None,
        )
    db.commit()
    assert garmin.fit_backfill_status(db)["missing"] == 3

    first = garmin.backfill_fit(db, limit=2)
    assert calls == [13, 12]  # newest first
    assert first["downloaded"] == 1 and first["failed"] == ["12"] and first["missing"] == 2
    second = garmin.backfill_fit(db, limit=2, skip=first["failed"])
    assert calls[-1] == 11 and second["downloaded"] == 1 and second["missing"] == 1
    item = db.query(models.GarminActivity).filter_by(external_activity_id="11").one()
    assert item.laps_meta["parser_version"] == garmin_fit.PARSER_VERSION
    assert item.laps_meta["analysis"]["hr_histogram"]
    done = garmin.backfill_fit(db, limit=2, skip=["12"])
    assert done["downloaded"] == 0 and calls[-1] == 11  # nothing left to try


def test_performance_endpoints(client, tmp_path, monkeypatch):
    monkeypatch.setattr(garmin.get_settings(), "garmin_fit_dir", tmp_path)
    assert (
        client.get("/api/v1/review/zones?weeks=4&end=2026-09-10").json()["buckets"][0]["start"]
        == "2026-08-14"
    )
    assert client.get("/api/v1/review/records").json()["distances"] == []
    assert (
        client.put(
            "/api/v1/settings/heart-rate-zones", json={"lactate_threshold_hr": 300}
        ).status_code
        == 422
    )
    saved = client.put(
        "/api/v1/settings/heart-rate-zones", json={"lactate_threshold_hr": 172, "max_hr": None}
    )
    assert saved.status_code == 200 and saved.json()["zones"][1]["min_bpm"] == 146
    assert client.get("/api/v1/completed-sessions/999/similar").status_code == 404
    assert client.get("/api/v1/integrations/garmin/fit-backfill").json()["missing"] == 0
