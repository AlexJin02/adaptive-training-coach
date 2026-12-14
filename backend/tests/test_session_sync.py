from __future__ import annotations

from datetime import time

import pytest
from test_garmin_fit_laps import DAY, fake_client, summary

from app import models
from app.services import core, garmin, handoff


@pytest.fixture
def mcp(tmp_path, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(garmin.get_settings(), "garmin_fit_dir", tmp_path)
    monkeypatch.setattr(garmin.garmin_mcp, "connect", fake_client(tmp_path, calls))
    return calls


def manual_run(db, **extra):
    values = {
        "date": DAY,
        "workout_kind": "RUNNING",
        "session_type": "EASY",
        "title": "Old manual run",
        "duration_minutes": 8,
        "distance_km": 2.0,
        "rpe": 4,
        **extra,
    }
    return core.create_completed_session(db, values)


def test_linked_run_downloads_its_fit_laps_on_demand(db, mcp):
    item, _ = garmin.ingest_activity(db, summary(), None, None)
    db.commit()
    assert item.laps == []
    result = garmin.sync_session(db, item.completed_session_id)
    assert result["laps"] == 2 and result["errors"] == []
    assert "garmin_download_activity" in mcp
    assert result["session"]["garmin_laps"][0]["distance_m"] == 1000
    assert db.query(models.CompletedSession).count() == 1


def test_unlinked_manual_run_is_matched_and_keeps_athlete_observations(db, mcp):
    session = manual_run(db, start_time=time(7, 20))
    result = garmin.sync_session(db, session.id)
    assert result["garmin_activity_id"] == "123"
    refreshed = core.get_completed_session(db, session.id)
    assert refreshed.garmin_activity.external_activity_id == "123"
    assert refreshed.rpe == 4 and refreshed.workout_type == "EASY"
    assert refreshed.running.distance_km == 2.0
    assert db.query(models.CompletedSession).count() == 1


def test_far_off_manual_run_is_refused_instead_of_guessed(db, mcp):
    manual_run(db, distance_km=2.0)
    other = manual_run(db, distance_km=9.0, title="Different run")
    with pytest.raises(LookupError):
        garmin._pick_activity(
            other,
            [summary(), {**summary(124), "distance": 2100}],
            set(),
        )


def test_climbing_cannot_be_synced_and_duplicate_link_is_refused(db, mcp):
    climb = core.create_completed_session(
        db,
        {"date": DAY, "workout_kind": "CLIMBING", "session_type": "BOARD", "duration_minutes": 60},
    )
    with pytest.raises(ValueError):
        garmin.sync_session(db, climb.id)
    garmin.ingest_activity(db, summary(), None, None)
    db.commit()
    duplicate = manual_run(db)
    with pytest.raises(LookupError):
        garmin.sync_session(db, duplicate.id)


def test_single_workout_export_uses_session_mode(db, mcp):
    item, _ = garmin.ingest_activity(db, summary(), None, None)
    db.commit()
    garmin.sync_session(db, item.completed_session_id)
    text = handoff.session_handoff(db, item.completed_session_id)
    assert "- REPORT_MODE: SESSION" in text
    assert "活動摘要及 2 圈齊全" in text


def test_session_endpoints(client):
    created = client.post(
        "/api/v1/completed-sessions",
        json={
            "date": DAY.isoformat(),
            "workout_kind": "CLIMBING",
            "session_type": "BOARD",
            "duration_minutes": 60,
        },
    ).json()
    assert client.post(f"/api/v1/completed-sessions/{created['id']}/garmin-sync").status_code == 422
    exported = client.get(f"/api/v1/handoff/session/{created['id']}")
    assert exported.status_code == 200 and "`NOT_A_RUN`" in exported.text
    assert client.get("/api/v1/handoff/session/99999").status_code == 404
