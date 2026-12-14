from __future__ import annotations

import asyncio
import io
import struct
import zipfile
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime

import pytest

from app import models
from app.services import core, garmin, garmin_fit, review, serializers
from app.services.garmin_mcp import GarminToolMissingError

DAY = date(2026, 9, 1)
FIT_EPOCH = datetime(1989, 12, 31, tzinfo=UTC)
START = datetime(2026, 9, 1, 6, 15, tzinfo=UTC)

# (field number, size, base type, scale, offset)
LAP_FIELDS = {
    "timestamp": (253, 4, 0x86, 1, 0),
    "start_time": (2, 4, 0x86, 1, 0),
    "total_elapsed_time": (7, 4, 0x86, 1000, 0),
    "total_timer_time": (8, 4, 0x86, 1000, 0),
    "total_distance": (9, 4, 0x86, 100, 0),
    "enhanced_avg_speed": (110, 4, 0x86, 1000, 0),
    "avg_heart_rate": (15, 1, 0x02, 1, 0),
    "max_heart_rate": (16, 1, 0x02, 1, 0),
    "avg_cadence": (17, 1, 0x02, 1, 0),
    "avg_power": (19, 2, 0x84, 1, 0),
    "max_power": (20, 2, 0x84, 1, 0),
    "sport": (25, 1, 0x00, 1, 0),
    "avg_vertical_oscillation": (77, 2, 0x84, 10, 0),
    "avg_stance_time": (79, 2, 0x84, 10, 0),
    "avg_fractional_cadence": (80, 1, 0x02, 128, 0),
    "avg_vertical_ratio": (118, 2, 0x84, 100, 0),
    "avg_step_length": (120, 2, 0x84, 10, 0),
}
RECORD_FIELDS = {
    "timestamp": (253, 4, 0x86, 1, 0),
    "distance": (5, 4, 0x86, 100, 0),
    "enhanced_altitude": (78, 4, 0x86, 5, 500),
    "heart_rate": (3, 1, 0x02, 1, 0),
    "power": (7, 2, 0x84, 1, 0),
}
FORMATS = {1: "B", 2: "H", 4: "I"}


def _crc(data: bytes) -> int:
    table = [
        0x0000, 0xCC01, 0xD801, 0x1400, 0xF001, 0x3C00, 0x2800, 0xE401,
        0xA001, 0x6C00, 0x7800, 0xB401, 0x5000, 0x9C01, 0x8801, 0x4400,
    ]  # fmt: skip
    crc = 0
    for byte in data:
        for nibble in (byte & 0xF, byte >> 4):
            tmp = table[crc & 0xF]
            crc = (crc >> 4) & 0x0FFF
            crc = crc ^ tmp ^ table[nibble]
    return crc


def _definition(local: int, global_number: int, fields: dict) -> bytes:
    body = struct.pack("<BBBHB", 0x40 | local, 0, 0, global_number, len(fields))
    for number, size, base, _scale, _offset in fields.values():
        body += struct.pack("<BBB", number, size, base)
    return body


def _data(local: int, fields: dict, values: dict) -> bytes:
    body = struct.pack("<B", local)
    for name, (_number, size, _base, scale, offset) in fields.items():
        value = values[name]
        if isinstance(value, datetime):
            value = int((value - FIT_EPOCH).total_seconds())
        else:
            value = round((value + offset) * scale)
        body += struct.pack("<" + FORMATS[size], value)
    return body


def fit_file(laps: list[dict], records: list[dict]) -> bytes:
    messages = _definition(0, 19, LAP_FIELDS) + _definition(1, 20, RECORD_FIELDS)
    for record in records:
        messages += _data(1, RECORD_FIELDS, record)
    for lap in laps:
        messages += _data(0, LAP_FIELDS, lap)
    header = struct.pack("<BBHI4s", 14, 0x20, 2132, len(messages), b".FIT")
    header += struct.pack("<H", _crc(header))
    content = header + messages
    return content + struct.pack("<H", _crc(content))


def lap(index: int, *, distance: float, seconds: float, hr: int) -> dict:
    start = START.timestamp() + index * 1000
    return {
        "timestamp": datetime.fromtimestamp(start + seconds, UTC),
        "start_time": datetime.fromtimestamp(start, UTC),
        "total_elapsed_time": seconds + 5,
        "total_timer_time": seconds,
        "total_distance": distance,
        "enhanced_avg_speed": distance / seconds,
        "avg_heart_rate": hr,
        "max_heart_rate": hr + 8,
        "avg_cadence": 88,
        "avg_power": 300,
        "max_power": 410,
        "sport": 1,
        "avg_vertical_oscillation": 81,
        "avg_stance_time": 241.5,
        "avg_fractional_cadence": 0.5,
        "avg_vertical_ratio": 8.12,
        "avg_step_length": 1105,
    }


def sample_fit(*, hill: bool = False) -> bytes:
    records = [
        {
            "timestamp": datetime.fromtimestamp(START.timestamp() + step, UTC),
            "distance": step * 4.0,
            # A steady 5% climb through the second kilometre when ``hill`` is set.
            "enhanced_altitude": 10 + (max(0, min(step * 4.0, 2000) - 1000) * 0.05 if hill else 0),
            "heart_rate": 150 if step < 250 else 158,
            "power": 300,
        }
        for step in range(0, 501)
    ]
    laps = [
        lap(0, distance=1000, seconds=250, hr=150),
        lap(1, distance=1000, seconds=240, hr=158),
    ]
    return fit_file(laps, records)


def zipped(content: bytes, activity_id: int = 123) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(f"{activity_id}_ACTIVITY.fit", content)
    return buffer.getvalue()


def test_parse_laps_converts_garmin_connect_units():
    parsed = garmin_fit.parse_laps(zipped(sample_fit()))
    assert parsed["sport"] == "running"
    assert parsed["gap_method"] == garmin_fit.GAP_METHOD
    first, second = parsed["laps"]
    assert first["lap"] == 1 and second["lap"] == 2
    assert first["timer_seconds"] == 250
    assert first["elapsed_seconds"] == 255
    assert second["cumulative_timer_seconds"] == 490
    assert first["distance_m"] == 1000
    assert first["average_pace_seconds_per_km"] == 250
    assert first["grade_adjusted_pace_seconds_per_km"] == pytest.approx(250, abs=0.5)
    assert first["average_hr"] == 150 and first["max_hr"] == 158
    assert first["average_power_w"] == 300 and first["max_power_w"] == 410
    assert first["average_cadence_spm"] == 177  # (88 strides + 0.5) x 2 steps
    assert first["average_ground_contact_time_ms"] == 241.5
    assert first["average_stride_length_m"] == 1.105
    assert first["average_vertical_oscillation_cm"] == 8.1
    assert first["average_vertical_ratio_percent"] == 8.12


def test_uphill_lap_has_faster_estimated_gap_and_flat_lap_does_not():
    flat, climb = garmin_fit.parse_laps(sample_fit(hill=True))["laps"]
    assert flat["grade_adjusted_pace_seconds_per_km"] == pytest.approx(250, abs=0.5)
    assert climb["grade_adjusted_pace_seconds_per_km"] < climb["average_pace_seconds_per_km"] - 20


def test_invalid_activity_file_is_rejected_without_partial_data():
    with pytest.raises(garmin_fit.FitParseError):
        garmin_fit.parse_laps(zipped(b"not a fit file"))
    with pytest.raises(garmin_fit.FitParseError):
        garmin_fit.parse_laps(b"PK-broken-zip")


def summary(activity_id: int = 123) -> dict:
    return {
        "activityId": activity_id,
        "activityName": "Track session",
        "activityType": {"typeKey": "running"},
        "startTimeLocal": "2026-09-01 07:15:00",
        "startTimeGMT": "2026-09-01 06:15:00",
        "distance": 2000,
        "duration": 490,
        "elapsedDuration": 500,
        "averageSpeed": 2000 / 490,
        "avgGradeAdjustedSpeed": 4.0,
        "averageHR": 154,
        "maxHR": 166,
    }


def fake_client(tmp_path, calls, *, missing_tool=False):
    class FakeClient:
        rate_limited = False

        async def call(self, name, args):
            calls.append(name)
            if name == "garmin_search_activities":
                return {"results": [summary()] if args["offset"] == 0 else []}
            if name == "garmin_get_daily_summaries":
                return {"data": []}
            if name == "garmin_get_sleep_summaries":
                return {"results": []}
            if name == "garmin_get_hrv_summaries":
                return {"hrvSummaries": []}
            if name == "garmin_get_activity":
                return {"activityId": args["activity_id"], "summaryDTO": {}}
            if name == "garmin_get_activity_workouts":
                return {"results": []}
            if name == "garmin_get_hrv":
                return {
                    "hrvReadings": [
                        {"hrvValue": 48, "readingTimeLocal": f"{args['date']}T02:00:00.0"}
                    ]
                }
            if name == "garmin_download_activity":
                if missing_tool:
                    raise GarminToolMissingError("missing")
                path = tmp_path / f"activity-{args['activity_id']}.zip"
                path.write_bytes(zipped(sample_fit(), args["activity_id"]))
                return {"path": str(path), "bytes": path.stat().st_size, "files": []}
            raise AssertionError(name)

    @asynccontextmanager
    async def connect():
        yield FakeClient()

    return connect


def test_sync_stores_fit_laps_once_and_exposes_them_on_the_workout(db, tmp_path, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(garmin.get_settings(), "garmin_fit_dir", tmp_path)
    monkeypatch.setattr(garmin.garmin_mcp, "connect", fake_client(tmp_path, calls))
    monkeypatch.setattr(garmin, "_today", lambda _db: date(2026, 9, 2))

    first = garmin.sync(db, DAY, DAY)
    assert first["errors"] == [] and first["counts"]["laps_deferred"] == 0
    assert first["counts"]["laps"] == 1
    item = db.query(models.GarminActivity).one()
    assert len(item.laps) == 2 and item.laps_synced_at is not None
    assert item.laps_meta["fit_sha256"] and "laps" not in item.laps_meta
    assert item.metrics["grade_adjusted_pace_seconds_per_km"] == 250
    session = serializers.completed_session(core.list_completed_sessions(db)[0])
    assert session["garmin_laps"][1]["cumulative_timer_seconds"] == 490
    assert session["garmin_laps_meta"]["gap_method"] == garmin_fit.GAP_METHOD

    night = review.night(db, DAY)
    assert night["hrv_readings"] == [{"time_local": f"{DAY.isoformat()}T02:00:00", "hrv": 48}]

    calls.clear()
    garmin.sync(db, DAY, DAY)
    assert "garmin_download_activity" not in calls
    assert "garmin_get_hrv" not in calls
    assert db.query(models.ProviderPayload).filter_by(kind="fit_laps").count() == 1


def test_downloads_outside_the_fit_folder_are_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(garmin.get_settings(), "garmin_fit_dir", tmp_path / "fit")
    outside = tmp_path / "activity-123.zip"
    outside.write_bytes(b"x")
    with pytest.raises(ValueError):
        garmin._read_download({"path": str(outside)}, 123)


def test_old_mcp_without_download_tool_keeps_summary_and_reports_partial(db, tmp_path, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(garmin.get_settings(), "garmin_fit_dir", tmp_path)
    monkeypatch.setattr(
        garmin.garmin_mcp, "connect", fake_client(tmp_path, calls, missing_tool=True)
    )
    result = asyncio.run(garmin._fetch(DAY, DAY, set(), set()))
    assert result["laps"] == {}
    assert any("update garmin-personal-mcp" in error for error in result["errors"])
    assert len(result["activities"]) == 1 and "123" in result["details"]


def stride_run(strides: int = 5) -> list[garmin_fit.Sample]:
    samples: list[garmin_fit.Sample] = []
    clock = 0.0
    distance = 0.0

    def hold(seconds: int, speed: float, hr: float = 148) -> None:
        nonlocal clock, distance
        for _ in range(seconds):
            samples.append(garmin_fit.Sample(t=clock, d=distance, v=speed, hr=hr, power=300))
            clock += 1
            distance += speed

    def ramp(start: float, end: float) -> None:
        for step in range(3):
            hold(1, start + (end - start) * (step + 1) / 4)

    easy, fast, jog = 1000 / 330, 1000 / 185, 1000 / 350
    hold(2700, easy)
    for _ in range(strides):
        ramp(easy, fast)
        hold(15, fast, hr=165)
        ramp(fast, jog)
        hold(85, jog)
    return samples


def test_strides_are_detected_with_fast_part_best_6s_and_recovery_jog():
    baseline, strides = garmin_fit.detect_strides(stride_run(), 1.0)
    assert baseline == 330
    assert [row["stride"] for row in strides] == [1, 2, 3, 4, 5]
    first, last = strides[0], strides[-1]
    assert first["start_km"] == pytest.approx(8.19, abs=0.01)
    assert 15 <= first["fast_seconds"] <= 19  # ramps count only above half-way speed
    assert first["best_6s_pace_seconds_per_km"] == pytest.approx(185, abs=1)
    assert first["recovery_until"] == "NEXT" and last["recovery_until"] == "END"
    assert first["jog_seconds"] == 85
    assert first["jog_pace_seconds_per_km"] == pytest.approx(350, abs=1)
    assert first["max_hr_within_15s"] == 165


def test_steady_easy_run_and_long_efforts_are_not_strides():
    steady = [
        garmin_fit.Sample(
            t=i, d=i * 3.03 + (i % 7) * 0.4, v=3.03 + (i % 5) * 0.05, hr=145, power=None
        )
        for i in range(3600)
    ]
    assert garmin_fit.detect_strides(steady, 1.0)[1] == []
    tempo = [garmin_fit.Sample(t=i, d=i * 3.0, v=3.0, hr=140, power=None) for i in range(1800)]
    tempo += [
        garmin_fit.Sample(t=1800 + i, d=5400 + i * 4.6, v=4.6, hr=165, power=None)
        for i in range(300)
    ]
    assert garmin_fit.detect_strides(tempo, 1.0)[1] == []


def test_halves_split_at_half_distance_with_time_weighted_heart_rate():
    samples = [
        garmin_fit.Sample(
            t=i,
            d=i * 3.0 if i < 1000 else 3000 + (i - 1000) * 3.5,
            v=None,
            hr=140 if i < 1000 else 150,
            power=300,
        )
        for i in range(1858)
    ]
    first, second = garmin_fit._halves(samples, 1.0)
    assert first["distance_m"] == second["distance_m"]
    assert first["pace_seconds_per_km"] > second["pace_seconds_per_km"]
    assert first["average_hr"] == 140 and second["average_hr"] > 145


def test_saved_fit_files_are_reparsed_after_parser_upgrade(db, tmp_path, monkeypatch):
    monkeypatch.setattr(garmin.get_settings(), "garmin_fit_dir", tmp_path)
    item, _ = garmin.ingest_activity(db, summary(), None, None)
    item.laps = [{"lap": 1}]
    item.laps_meta = {"parser_version": 1}
    item.laps_synced_at = datetime.now(UTC)
    db.commit()
    (tmp_path / "activity-123.zip").write_bytes(zipped(sample_fit()))
    assert garmin.reparse_saved_fit_files(db) == 1
    assert item.laps_meta["parser_version"] == garmin_fit.PARSER_VERSION
    assert len(item.laps) == 2 and "halves" in item.laps_meta["analysis"]
    assert garmin.reparse_saved_fit_files(db) == 0
