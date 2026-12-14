from __future__ import annotations

from datetime import date, time, timedelta

import pytest
from test_today_recovery import sections

from app.services import core, garmin, review

ANCHOR = date(2026, 11, 26)  # Thursday


def run(db, day: date, km: float, minutes: float, kind: str = "RUNNING", **extra):
    values = {
        "date": day,
        "workout_kind": kind,
        "session_type": "EASY" if kind == "RUNNING" else "BOARD",
        "duration_minutes": minutes,
        **({"distance_km": km} if kind == "RUNNING" else {}),
        **extra,
    }
    return core.create_completed_session(db, values)


def test_calendar_week_lists_runs_with_totals_and_previous_week(db):
    run(db, ANCHOR, 10, 50, start_time=time(7, 30), title="Easy + strides")
    run(db, ANCHOR - timedelta(days=3), 8, 40)  # Monday, this week
    run(db, ANCHOR - timedelta(days=5), 16, 90, session_type="LONG_RUN")  # last week
    run(db, ANCHOR - timedelta(days=1), 0, 100, kind="CLIMBING")
    result = review.calendar_range(db, date(2026, 11, 23), date(2026, 11, 29))
    assert result["totals"]["km"] == 18 and result["totals"]["runs"] == 2
    assert result["totals"]["average_pace_seconds_per_km"] == 300
    assert result["previous"]["km"] == 16 and result["previous"]["long_runs"] == 1
    day = result["days"]["2026-11-26"]
    assert day["km"] == 10 and day["runs"][0]["start_time"] == "07:30"
    assert "2026-11-25" not in result["days"]  # climbing is not part of the running app


def test_calendar_range_is_bounded(db):
    with pytest.raises(ValueError):
        review.calendar_range(db, date(2026, 1, 1), date(2026, 6, 1))


def test_trend_uses_rolling_windows_not_calendar_months(db):
    run(db, ANCHOR, 10, 50)
    run(db, ANCHOR - timedelta(days=6), 12, 60)
    run(db, ANCHOR - timedelta(days=7), 20, 100)  # just outside the last 7 days
    run(db, ANCHOR - timedelta(days=40), 15, 80)
    week = review.trend(db, ANCHOR, "7d")
    assert len(week["series"]) == 7 and week["series"][-1]["end"] == ANCHOR.isoformat()
    assert week["current"]["km"] == 22 and week["previous"]["km"] == 20
    assert week["series"][-1]["rolling_km"] == 22  # rolling 7-day total
    assert week["series"][0]["rolling_km"] == 32  # includes the run 7 days back
    month = review.trend(db, ANCHOR, "1m")
    assert len(month["series"]) == 30 and month["current"]["km"] == 42
    assert month["previous"]["km"] == 15
    year = review.trend(db, ANCHOR, "1y")
    assert len(year["series"]) == 52 and year["bucket_days"] == 7
    assert year["series"][-1]["km"] == 22 and year["series"][-1]["end"] == ANCHOR.isoformat()
    assert year["series"][-1]["rolling_km"] == round((22 + 20 + 0 + 0) / 4, 1)
    quarter = review.trend(db, ANCHOR, "3m")
    assert len(quarter["series"]) == 13 and quarter["current"]["days"] == 91
    with pytest.raises(ValueError):
        review.trend(db, ANCHOR, "2w")


def test_recovery_trend_has_rolling_averages_and_gaps(db):
    for offset, resting in ((0, 49), (1, 51), (2, 53), (4, 55)):
        day = ANCHOR - timedelta(days=offset)
        garmin.ingest_daily(db, day, sections(day, resting=resting))
    db.commit()
    result = review.recovery_trend(db, ANCHOR, 7)
    assert [row["date"] for row in result["days"]][-1] == ANCHOR.isoformat()
    last = result["days"][-1]
    assert last["resting_hr"] == 49 and last["resting_hr_7d"] == 52
    assert result["days"][-4]["resting_hr"] is None  # day with no Garmin data stays empty
    assert result["summary"]["resting_hr"]["latest"] == 49
    assert result["summary"]["resting_hr"]["days"] == 4


def test_night_detail_exposes_score_components(db):
    payload = sections(ANCHOR)
    payload["sleep"][ANCHOR.isoformat()]["sleepScores"]["remPercentage"] = {
        "value": 24,
        "qualifierKey": "EXCELLENT",
        "optimalStart": 21,
        "optimalEnd": 31,
    }
    garmin.ingest_daily(db, ANCHOR, payload)
    db.commit()
    result = review.night(db, ANCHOR)
    assert result["available"] is True
    assert result["score_components"][0]["label"] == "REM"
    assert result["sleep_need"]["actual_minutes"] == 540
    assert result["hrv_readings"] == []
    assert len(result["previous_nights"]) == 14


def test_review_endpoints(client):
    week = {"start": "2026-11-23", "end": "2026-11-29"}
    assert client.get("/api/v1/review/calendar", params=week).status_code == 200
    assert client.get("/api/v1/review/trend", params={"range": "3m"}).status_code == 200
    assert client.get("/api/v1/review/trend", params={"range": "5y"}).status_code == 422
    assert client.get("/api/v1/review/recovery", params={"days": 90}).json()["days"]
    assert client.get("/api/v1/recovery/night", params={"date": "2026-11-26"}).status_code == 200
