from __future__ import annotations

from datetime import date, timedelta

from test_garmin_fit_laps import sample_fit, stride_run, summary, zipped
from test_today_recovery import sections

from app.services import core, garmin, garmin_fit, handoff

DAY = date(2026, 9, 1)


def seed_run(db, *, strides: bool = True):
    parsed = garmin_fit.parse_laps(zipped(sample_fit()))
    if strides:
        samples = stride_run()
        baseline, rows = garmin_fit.detect_strides(samples, 1.0)
        parsed["analysis"]["strides"] = rows
        parsed["analysis"]["stride_baseline_pace_seconds_per_km"] = baseline
    item, _ = garmin.ingest_activity(db, summary(), None, None, parsed)
    db.commit()
    return item


def test_daily_handoff_has_fixed_sections_laps_halves_and_strides(db):
    item = seed_run(db)
    garmin.review(db, item.id, {"session_type": "EASY", "rpe": 3})
    garmin.ingest_daily(db, DAY, sections(DAY))
    db.commit()
    text = handoff.daily_handoff(db, DAY)
    assert text.startswith("# GARMIN_TRAINING_HANDOFF_V3")
    for heading in (
        "### 1. ACTIVITY_SUMMARY",
        "### 2. LAP_AND_INTERVAL_DATA",
        "### 3. PLANNED_VS_ACTUAL",
        "### 4. RECENT_ACTIVITY_HISTORY",
        "### 5. WEEKLY_VOLUME_TREND",
        "### 6. RECOVERY_DATA",
        "### 7. USER_INPUT",
        "### 8. DATA_QUALITY_NOTES",
    ):
        assert heading in text
    assert "- TARGET_ACTIVITY_IDS: `123`" in text
    assert "| App Session Type | `EASY`（使用者標記） |" in text
    assert "| 1 | — | 1.00 | 04:10 | 04:10 | 04:10 |" in text
    assert "**前後半程（FIT 衍生）**" in text
    assert "偵測到 5 段快段，計為 5 段 `STRIDE`" in text
    assert "| 1 | `STRIDE` | 8.19 km／" in text
    assert "使用者未確認是否做了 strides" in text
    assert "**03:05/km**" in text and "至結束" in text
    assert "**51** / 88 ms" in text
    assert "RPE：3" in text and "體感／評語：`NOT_RECORDED`" in text
    assert "與 Garmin 活動摘要吻合" in text


def test_handoff_marks_missing_data_instead_of_guessing(db):
    seed_run(db, strides=False)
    text = handoff.daily_handoff(db, DAY)
    assert "| App Session Type | `UNCLASSIFIED`（尚未標記） |" in text
    assert "| Recorded RPE | `UNKNOWN` |" in text
    assert "未記錄：課程類型、RPE、整體體感／評語" in text
    assert "**短快段（Strides）**：未偵測到。" in text
    assert "`NOT_RECORDED`。Garmin 尚未提供 2026-08-31 晚的睡眠／恢復資料。" in text
    assert "前一晚恢復資料缺失" in text


def test_handoff_without_runs_reports_history_and_ignores_climbing(db):
    core.create_completed_session(
        db,
        {
            "date": DAY - timedelta(days=2),
            "workout_kind": "RUNNING",
            "session_type": "LONG_RUN",
            "duration_minutes": 100,
            "distance_km": 18,
        },
    )
    core.create_completed_session(
        db,
        {
            "date": DAY,
            "workout_kind": "CLIMBING",
            "session_type": "BOARD",
            "title": "TB2",
            "duration_minutes": 90,
            "rpe": 8,
            "board_name": "Tension Board 2",
            "angle": 40,
        },
    )
    text = handoff.daily_handoff(db, DAY)
    assert "`NO_RUN_RECORDED`" in text
    assert "| 2026-08-30 | `LONG_RUN` | 18.00 |" in text
    assert "TB2" not in text and "CLIMBING" not in text
    assert "### 7. USER_INPUT" in text


def test_handoff_endpoint_returns_markdown(client):
    response = client.get("/api/v1/handoff/daily", params={"date": DAY.isoformat()})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert response.text.startswith("# GARMIN_TRAINING_HANDOFF_V3")
    assert client.get("/api/v1/training-reports/weekly").status_code == 404
    assert client.post("/api/v1/training-plans/parse", json={}).status_code in {404, 405}
