from __future__ import annotations

from datetime import date, timedelta

from app.services import core, garmin, today
from app.services.garmin_normalization import daily_values

DAY = date(2026, 11, 26)


def sections(day: date, *, resting: int = 49, sleep: int = 29820) -> dict:
    key = day.isoformat()
    return {
        "summary": {
            key: {
                "calendarDate": key,
                "heartRate": {"restingValue": resting},
                "bodyBattery": {
                    "minValue": 25,
                    "maxValue": 93,
                    "activityEvents": [
                        {"eventType": "SLEEP", "bodyBatteryImpact": 74},
                        {"eventType": "ACTIVITY", "bodyBatteryImpact": -14},
                    ],
                },
            }
        },
        "sleep": {
            key: {
                "calendarDate": key,
                "sleepTimeSeconds": sleep,
                "deepSleepSeconds": 5280,
                "remSleepSeconds": 7140,
                "sleepStartTimestampLocal": 1795647885000,
                "sleepEndTimestampLocal": 1795680825000,
                "avgHeartRate": 54.0,
                "averageRespirationValue": 15.0,
                "averageSpO2Value": 98.0,
                "lowestSpO2Value": 93,
                "avgSleepStress": 13.0,
                "awakeCount": 5,
                "sleepScores": {"overall": {"value": 63, "qualifierKey": "FAIR"}},
                "sleepNeed": {"actual": 540},
                "sleepScoreFeedback": "NEGATIVE_LONG_BUT_DISCONTINUOUS",
            }
        },
        "hrv": {
            key: {
                "calendarDate": key,
                "lastNightAvg": 51,
                "lastNight5MinHigh": 88,
                "weeklyAvg": 46,
                "baseline": {"balancedLow": 40, "balancedUpper": 55},
                "status": "BALANCED",
            }
        },
    }


def test_sleep_details_are_normalised_without_imputation():
    values = daily_values("sleep", sections(DAY)["sleep"][DAY.isoformat()])
    assert values["sleep_start_local"] == "2026-11-25T23:04"
    assert values["sleep_end_local"] == "2026-11-26T08:13"
    assert values["sleep_score_qualifier"] == "FAIR"
    assert values["sleep_need_minutes"] == 540
    assert daily_values("sleep", {})["sleep_average_spo2"] is None
    summary = daily_values("summary", sections(DAY)["summary"][DAY.isoformat()])
    assert summary["body_battery_sleep_charge"] == 74


def test_today_shows_last_night_recovery_and_previous_week_context(db):
    garmin.ingest_daily(db, DAY, sections(DAY))
    for offset, resting in ((1, 50), (2, 52)):
        day = DAY - timedelta(days=offset)
        garmin.ingest_daily(db, day, sections(day, resting=resting, sleep=27000))
    db.commit()
    result = today.recovery(db, DAY)
    assert result["available"] is True
    assert result["night_of"] == "2026-11-25"
    assert result["sleep"]["total_seconds"] == 29820
    assert result["hrv"]["last_night_average"] == 51 and result["hrv"]["status"] == "BALANCED"
    assert result["resting_hr"] == 49
    assert result["body_battery"]["sleep_charge"] == 74
    assert result["previous_7_days"]["days_with_data"] == 2
    assert result["previous_7_days"]["resting_hr_average"] == 51
    empty = today.recovery(db, DAY + timedelta(days=1))
    assert empty["available"] is False and empty["sleep"]["total_seconds"] is None


def test_today_endpoint_lists_completed_training_without_plans(client):
    core_payload = {
        "date": DAY.isoformat(),
        "workout_kind": "RUNNING",
        "session_type": "EASY",
        "duration_minutes": 40,
        "distance_km": 8,
    }
    assert client.post("/api/v1/completed-sessions", json=core_payload).status_code == 201
    body = client.get("/api/v1/today", params={"date": DAY.isoformat()}).json()
    assert [row["workout_kind"] for row in body["sessions"]] == ["RUNNING"]
    assert body["sessions"][0]["garmin_laps"] == []
    assert body["recovery"]["available"] is False
    assert "planned" not in body["sessions"][0]
    assert set(body["garmin"]) >= {"available", "last_sync"}


def test_dashboard_attaches_pending_garmin_review_to_session(db):
    summary = {
        "activityId": 9,
        "activityName": "Morning run",
        "startTimeLocal": f"{DAY.isoformat()} 07:00:00",
        "distance": 5000,
        "duration": 1500,
        "averageSpeed": 5000 / 1500,
    }
    garmin.ingest_activity(db, summary, None, None)
    db.commit()
    result = today.dashboard(db, DAY)
    assert len(result["sessions"]) == 1
    assert result["sessions"][0]["garmin_review"]["external_activity_id"] == "9"
    assert core.list_completed_sessions(db)[0].rpe is None


def test_garmin_review_can_edit_title_and_notes_without_touching_measurements(db):
    summary = {
        "activityId": 10,
        "activityName": "Lunch run",
        "startTimeLocal": f"{DAY.isoformat()} 12:00:00",
        "distance": 8000,
        "duration": 2400,
        "averageSpeed": 8000 / 2400,
    }
    item, _ = garmin.ingest_activity(db, summary, None, None)
    db.commit()
    result = garmin.review(
        db,
        item.id,
        {"session_type": "EASY", "rpe": 4, "title": "Easy loop", "notes": "Windy"},
    )
    assert result["title"] == "Easy loop" and result["notes"] == "Windy"
    assert result["distance_km"] == 8 and result["garmin_record_id"] == item.id
    assert item.needs_review is False
