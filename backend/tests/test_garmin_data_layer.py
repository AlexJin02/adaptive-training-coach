from __future__ import annotations

from contextlib import asynccontextmanager
from copy import deepcopy
from datetime import date, time

import pytest
from sqlalchemy import func, select

from app import models
from app.enums import PlanStatus
from app.services import core, data_portability, garmin
from app.services.garmin_mcp import GarminUnavailableError
from app.services.garmin_normalization import activity_values, daily_values

DAY = date(2026, 9, 1)


def activity(activity_id: int = 123) -> dict:
    return {
        "activityId": activity_id,
        "activityName": "Park run",
        "activityType": {"typeKey": "running"},
        "startTimeLocal": "2026-09-01 07:15:00",
        "startTimeGMT": "2026-09-01 06:15:00",
        "distance": 10000,
        "duration": 3000,
        "movingDuration": 2990,
        "elapsedDuration": 3100,
        "averageSpeed": 10 / 3,
        "averageHR": 145,
        "maxHR": 163,
        "averageRunningCadenceInStepsPerMinute": 178,
        "splitSummaries": [{"splitType": "INTERVAL_ACTIVE", "distance": 6000}],
    }


def daily() -> dict:
    return {
        "summary": {
            DAY.isoformat(): {
                "calendarDate": DAY.isoformat(),
                "heartRate": {"restingValue": 52},
                "movement": {"steps": {"value": 12000}},
            }
        },
        "sleep": {
            DAY.isoformat(): {
                "calendarDate": DAY.isoformat(),
                "sleepTimeSeconds": 28800,
                "sleepScores": {"overall": {"value": 85}},
            }
        },
        "hrv": {
            DAY.isoformat(): {
                "calendarDate": DAY.isoformat(),
                "lastNightAvg": 44,
                "weeklyAvg": 42,
                "status": "BALANCED",
            }
        },
    }


def payload() -> dict:
    return {
        "activities": [activity()],
        "details": {},
        "workouts": {},
        "daily": daily(),
        "errors": [],
    }


def test_native_units_missing_values_and_split_semantics():
    values = activity_values(activity())
    assert values["distance_m"] == 10000
    assert values["timer_seconds"] == 3000
    assert values["moving_seconds"] == 2990
    assert values["elapsed_seconds"] == 3100
    assert values["metrics"]["cadence"] == 178  # already total steps, never doubled
    assert values["metrics"]["average_pace_seconds_per_km"] == 300
    assert values["metrics"]["power_w"] is None
    assert "laps" not in values and "rpe" not in values
    assert daily_values("sleep", {"sleepTimeSeconds": None})["sleep_seconds"] is None
    assert daily_values("summary", {"stress": {"avgLevel": -1}})["stress_average"] is None


def test_sync_is_idempotent_and_does_not_impute_rpe_or_complete_plans(db, monkeypatch):
    plan = core.create_planned_session(
        db, {"date": DAY, "workout_kind": "RUNNING", "session_type": "EASY", "title": "Planned run"}
    )

    async def fake_fetch(*_args):
        return payload()

    monkeypatch.setattr(garmin, "_fetch", fake_fetch)
    first = garmin.sync(db, DAY, DAY)
    second = garmin.sync(db, DAY, DAY)
    assert first["status"] == second["status"] == "SUCCESS"
    assert first["counts"]["new_activities"] == 1
    assert second["counts"]["new_activities"] == 0
    assert db.scalar(select(func.count()).select_from(models.GarminActivity)) == 1
    assert db.scalar(select(func.count()).select_from(models.ProviderPayload)) == 4
    sessions = core.list_completed_sessions(db)
    assert len(sessions) == 1
    assert sessions[0].rpe is None and sessions[0].workout_type == "UNCLASSIFIED"
    assert sessions[0].running.splits == []
    assert sessions[0].planned_session_id is None
    assert plan.status == PlanStatus.PLANNED
    assert sessions[0].srpe_load is None


def test_matching_existing_run_preserves_subjective_evidence_and_plan_history(db):
    plan = core.create_planned_session(
        db, {"date": DAY, "workout_kind": "RUNNING", "session_type": "EASY", "title": "Plan"}
    )
    previous = core.create_completed_session(
        db,
        {
            "date": DAY,
            "start_time": time(7, 15),
            "workout_kind": "RUNNING",
            "session_type": "EASY",
            "duration_minutes": 51,
            "distance_km": 10.01,
            "rpe": 4,
            "notes": "Keep this",
            "planned_session_id": plan.id,
            "subjective_feedback_text": "Legs fine",
            "subjective_feedback_source": "TEXT",
            "splits": [{"source": "previous", "distance_km": 1}],
        },
    )
    revisions = db.scalar(select(func.count()).select_from(models.PlannedSessionRevision))
    imported, _ = garmin.ingest_activity(db, activity(), None, None)
    db.commit()
    assert imported.completed_session_id == previous.id
    assert imported.link_status == "MATCHED" and not imported.needs_review
    assert (previous.rpe, previous.notes, previous.subjective_feedback_text) == (
        4,
        "Keep this",
        "Legs fine",
    )
    assert previous.running.cadence == 178
    assert previous.running.splits == [{"source": "previous", "distance_km": 1}]
    assert previous.planned_session_id == plan.id
    assert db.scalar(select(func.count()).select_from(models.PlannedSessionRevision)) == revisions
    garmin.review(db, imported.id, {"session_type": "EASY"})
    assert previous.rpe == 4  # omitted is not the same as explicit null


def test_review_explicitly_links_plan_with_revision_and_preserves_prescription(db):
    plan = core.create_planned_session(
        db,
        {
            "date": DAY,
            "workout_kind": "RUNNING",
            "session_type": "QUALITY",
            "title": "Intervals",
            "structured_blocks": [{"phase": "main", "description": "4 x 5 min"}],
        },
    )
    imported, _ = garmin.ingest_activity(db, activity(), None, None)
    db.commit()
    result = garmin.review(
        db,
        imported.id,
        {
            "session_type": "QUALITY",
            "rpe": 6,
            "planned_session_id": plan.id,
            "subjective_feedback_text": "Controlled",
            "subjective_feedback_source": "TEXT",
        },
    )
    assert result["rpe"] == 6 and result["planned_session_id"] == plan.id
    assert result["objective_source"] == "GARMIN"
    assert plan.status == PlanStatus.COMPLETED
    assert plan.structured_blocks == [{"phase": "main", "description": "4 x 5 min"}]
    assert db.scalar(select(func.count()).select_from(models.PlannedSessionRevision)) == 2
    assert garmin.inbox(db) == []


def test_ambiguous_match_requires_explicit_choice_without_creating_duplicate(db):
    original = []
    for _ in range(2):
        original.append(
            core.create_completed_session(
                db,
                {
                    "date": DAY,
                    "workout_kind": "RUNNING",
                    "session_type": "EASY",
                    "duration_minutes": 50,
                    "distance_km": 10,
                    "rpe": 3,
                },
            )
        )
    imported, _ = garmin.ingest_activity(db, activity(), None, None)
    db.commit()
    assert imported.link_status == "NEEDS_MATCH"
    assert len(core.list_completed_sessions(db)) == 2
    with pytest.raises(ValueError, match="Choose the existing"):
        garmin.review(db, imported.id, {})
    garmin.review(db, imported.id, {"completed_session_id": original[1].id})
    assert imported.completed_session_id == original[1].id
    assert original[1].rpe == 3 and original[1].workout_type == "EASY"


def test_deleted_workout_is_not_resurrected_by_sync(db):
    imported, _ = garmin.ingest_activity(db, activity(), None, None)
    db.commit()
    core.delete_completed_session(db, imported.completed_session_id)
    db.expire_all()
    again, _ = garmin.ingest_activity(db, activity(), None, None)
    db.commit()
    assert again.link_status == "EXCLUDED" and again.excluded_at is not None
    assert core.list_completed_sessions(db) == []
    assert garmin.inbox(db) == []


def test_daily_failures_preserve_observations_and_mark_stale(db):
    garmin.ingest_daily(db, DAY, daily())
    db.commit()
    garmin.ingest_daily(db, DAY, {"summary": {}, "sleep": None, "hrv": {}})
    db.commit()
    row = db.get(models.GarminDailyMetric, DAY)
    assert row.sleep_seconds == 28800 and row.resting_hr == 52 and row.hrv_last_night == 44
    assert row.sections["sleep"]["status"] == "ERROR"
    assert row.sections["summary"]["status"] == "MISSING"
    assert row.sections["sleep"]["observed_at"] is not None


def test_changed_provider_payload_is_versioned_without_mutating_old_snapshot(db):
    summary = activity()
    garmin.ingest_activity(db, summary, None, None)
    db.commit()
    summary["distance"] = 10050
    garmin.ingest_activity(db, summary, None, None)
    db.commit()
    rows = list(db.scalars(select(models.ProviderPayload).order_by(models.ProviderPayload.id)))
    assert [row.payload["distance"] for row in rows] == [10000, 10050]
    assert len(core.list_completed_sessions(db)) == 1


def test_partial_sync_and_failed_retry_are_recorded_without_erasing_evidence(db, monkeypatch):
    async def partial(*_args):
        result = payload()
        result["daily"]["sleep"] = None
        result["errors"] = ["Sleep unavailable"]
        return result

    monkeypatch.setattr(garmin, "_fetch", partial)
    assert garmin.sync(db, DAY, DAY)["status"] == "PARTIAL"

    async def failed(*_args):
        raise GarminUnavailableError("Offline")

    monkeypatch.setattr(garmin, "_fetch", failed)
    with pytest.raises(GarminUnavailableError):
        garmin.sync(db, DAY, DAY)
    assert len(core.list_completed_sessions(db)) == 1
    assert list(
        db.scalars(select(models.GarminSyncRun.status).order_by(models.GarminSyncRun.id))
    ) == ["PARTIAL", "FAILED"]
    monkeypatch.setattr(garmin, "_fetch", partial)
    assert garmin.sync(db, DAY, DAY)["status"] == "PARTIAL"  # lock released


def test_pagination_and_cached_details_use_one_mcp_connection(db, monkeypatch):
    calls = []

    class FakeClient:
        async def call(self, name, args):
            calls.append((name, args))
            if name == "garmin_search_activities":
                return {"results": [activity(123)] if args["offset"] == 0 else []}
            if name == "garmin_get_daily_summaries":
                return {"data": []}
            if name == "garmin_get_sleep_summaries":
                return {"results": []}
            if name == "garmin_get_hrv_summaries":
                return {"hrvSummaries": []}
            raise AssertionError("Previously fetched detail must not be fetched again")

    @asynccontextmanager
    async def fake_connect():
        yield FakeClient()

    monkeypatch.setattr(garmin.garmin_mcp, "connect", fake_connect)
    monkeypatch.setattr(garmin.get_settings(), "garmin_activity_page_size", 1)
    import asyncio

    result = asyncio.run(garmin._fetch(DAY, DAY, {"123"}))
    assert len(result["activities"]) == 1
    assert [args["offset"] for name, args in calls if name == "garmin_search_activities"] == [0, 1]


def test_backup_roundtrip_and_legacy_retirement(db):
    garmin.ingest_activity(db, activity(), None, None)
    garmin.ingest_daily(db, DAY, daily())
    db.commit()
    backup = data_portability.create_backup(db)
    data_portability.restore_backup(db, backup)
    assert db.scalar(select(func.count()).select_from(models.GarminActivity)) == 1
    legacy = deepcopy(backup)
    legacy["schema_version"] = "1.3"
    for table in data_portability.GARMIN_TABLES:
        del legacy["data"][table]
    for table in data_portability.RETIRED_TABLES:
        legacy["data"][table] = [{"retired": "intentionally ignored"}]
    data_portability.restore_backup(db, legacy)
    assert len(core.list_completed_sessions(db)) == 1
    assert db.scalar(select(func.count()).select_from(models.GarminActivity)) == 0
    missing = deepcopy(backup)
    del missing["data"]["provider_payloads"]
    with pytest.raises(ValueError, match="missing required tables"):
        data_portability.restore_backup(db, missing)


@pytest.mark.parametrize(
    "path",
    ["/progress", "/training-notes", "/climbing/tb2-benchmarks", "/integrations/strava/runs/inbox"],
)
def test_retired_endpoints_are_absent(client, path):
    assert client.get("/api/v1" + path).status_code == 404


def test_sync_api_validates_range_without_network(client):
    assert (
        client.post(
            "/api/v1/integrations/garmin/sync", json={"start": "2026-01-01", "end": "2026-03-01"}
        ).status_code
        == 422
    )
    assert client.get("/api/v1/integrations/garmin/status").json()["activity_count"] == 0


def test_mcp_rate_limit_waits_then_stops_further_network_calls(monkeypatch):
    import asyncio
    from types import SimpleNamespace

    from app.services import garmin_mcp

    sleeps = []
    requests = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    class FakeSession:
        async def call_tool(self, name, args):
            requests.append(name)
            return SimpleNamespace(
                is_error=True,
                structured_content=None,
                content=[
                    SimpleNamespace(
                        text="429: rate limiting requests; wait a minute and retry. secret-body-must-not-leak"
                    )
                ],
            )

    monkeypatch.setattr(garmin_mcp.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(garmin_mcp.get_settings(), "garmin_min_request_interval_seconds", 0)
    client = garmin_mcp.GarminClient(FakeSession())
    with pytest.raises(garmin_mcp.GarminRateLimitError, match="rate limit persists") as error:
        asyncio.run(client.call("garmin_get_daily_summaries", {}))
    assert "secret-body" not in str(error.value)
    assert sleeps == [60]
    assert len(requests) == 2
    with pytest.raises(garmin_mcp.GarminRateLimitError):
        asyncio.run(client.call("garmin_get_sleep_summaries", {}))
    assert len(requests) == 2


def test_mcp_rate_limit_retry_can_recover(monkeypatch):
    import asyncio
    from types import SimpleNamespace

    from app.services import garmin_mcp

    responses = [
        SimpleNamespace(is_error=True, content=[SimpleNamespace(text="429 Too many requests")]),
        SimpleNamespace(is_error=False, structured_content={"data": []}, content=[]),
    ]

    class FakeSession:
        async def call_tool(self, name, args):
            return responses.pop(0)

    async def fake_sleep(seconds):
        pass

    monkeypatch.setattr(garmin_mcp.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(garmin_mcp.get_settings(), "garmin_min_request_interval_seconds", 0)
    client = garmin_mcp.GarminClient(FakeSession())
    assert asyncio.run(client.call("garmin_get_daily_summaries", {})) == {"data": []}
    assert not client.rate_limited


def test_storage_error_during_sync_is_recorded_as_local_failure(db, monkeypatch):
    async def denied(*_args):
        raise PermissionError("private local path")

    monkeypatch.setattr(garmin, "_fetch", denied)
    with pytest.raises(GarminUnavailableError, match="Local storage"):
        garmin.sync(db, DAY, DAY)
    run = db.scalar(select(models.GarminSyncRun))
    assert run.status == "FAILED"
    assert "Local storage" in run.errors[0]
