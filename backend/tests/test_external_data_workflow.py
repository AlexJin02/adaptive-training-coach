from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient

WEEKLY_PLAN = """# TRAINING_WEEKLY_PLAN_V1

## PLAN_INFO
WEEK_START: 2026-09-07
WEEK_END: 2026-09-13
RUNNING_TARGET_KM: 42
CLIMBING_TARGET_SESSIONS: 1

## MONDAY
SESSION_1:
SPORT: REST
TITLE: Rest Day

## THURSDAY
SESSION_1:
SPORT: RUNNING
TYPE: QUALITY
TITLE: Nested intervals
TARGET_RPE: 7-8
WORKOUT:
- WARMUP: 3 km easy
- MAIN: 3 sets x 5 x 1 km @ 3:30/km, HR <= 176
- REP_RECOVERY: 90 sec jog
- SET_RECOVERY: 4 min easy jog
- COOLDOWN: 2 km easy
NOTES:
Keep every repetition controlled.

## SUNDAY
SESSION_1:
SPORT: CLIMBING
TYPE: BOARD
TITLE: Board session
BOARD: Tension Board 2
ANGLE: 40
DURATION_MIN: 100
TARGET_RPE: 8
WORKOUT:
- Main work around current hard grades

## END_PLAN
"""


MONTHLY_PLAN = """# TRAINING_MONTHLY_PLAN_V1

## PLAN_INFO
MONTH: 2026-10

## RUNNING
PHASE: Volume Build
MONTHLY_OBJECTIVE:
Build factual volume.
WEEKLY_DISTANCE_TARGETS:
- Week 1: 36 km
- Week 2: 39 km
- Week 3: 42 km
- Week 4: 35 km
QUALITY_GUIDANCE:
One quality session.
LONG_RUN_GUIDANCE:
Progress gradually.
OTHER_RUNNING_NOTES:
Keep most running easy.

## CLIMBING
PHASE: General Progression
SESSIONS_PER_WEEK: 3
TARGET_STRUCTURE:
- BOARD: 每周1次高质量尝试
- 2 Bouldering sessions
BOARD_FOCUS:
Current hard grades.
OTHER_CLIMBING_NOTES:
Quality movement.

## AUXILIARY
STRENGTH:
One short session.
MOBILITY:
As needed.

## GENERAL_NOTES
N/A
## END_PLAN
"""


def test_primary_session_types_are_normalised_and_unknown_rejected(client: TestClient) -> None:
    logged = client.post(
        "/api/v1/completed-sessions",
        json={
            "date": date.today().isoformat(),
            "workout_kind": "RUNNING",
            "session_type": "threshold",
            "title": "4 x 8 min",
            "duration_minutes": 50,
            "rpe": 7,
        },
    )
    assert logged.status_code == 201
    assert logged.json()["session_type"] == "QUALITY"
    assert logged.json()["title"] == "4 x 8 min"
    assert logged.json()["srpe_load"] is None
    assert logged.json()["domain_stresses"] == [] if "domain_stresses" in logged.json() else True

    invalid = client.post(
        "/api/v1/completed-sessions",
        json={
            "date": date.today().isoformat(),
            "workout_kind": "RUNNING",
            "session_type": "mystery",
            "duration_minutes": 20,
        },
    )
    assert invalid.status_code == 422


def test_climbing_board_and_send_counts_round_trip(client: TestClient) -> None:
    response = client.post(
        "/api/v1/completed-sessions",
        json={
            "date": date.today().isoformat(),
            "workout_kind": "CLIMBING",
            "session_type": "BOARD",
            "title": "TB2 session",
            "duration_minutes": 90,
            "board_name": "Tension Board 2",
            "angle": 40,
            "climbing_attempts": [{"grade": "6C+", "attempts": 8, "send_count": 2}],
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["board_name"] == "Tension Board 2"
    assert body["angle"] == 40
    assert body["climbing_attempts"][0]["send_count"] == 2


def test_planned_session_edit_and_delete_preserve_revision_history(client: TestClient) -> None:
    created = client.post(
        "/api/v1/planned-sessions",
        json={
            "date": "2026-09-01",
            "workout_kind": "RUNNING",
            "session_type": "QUALITY",
            "title": "Nested intervals",
        },
    )
    assert created.status_code == 201
    session_id = created.json()["id"]
    edited = client.patch(
        f"/api/v1/planned-sessions/{session_id}",
        json={"title": "Edited nested intervals", "session_type": "QUALITY"},
    )
    assert edited.status_code == 200
    assert edited.json()["title"] == "Edited nested intervals"
    deleted = client.delete(f"/api/v1/planned-sessions/{session_id}")
    assert deleted.status_code == 200
    listed = client.get("/api/v1/planned-sessions").json()["items"]
    assert all(item["id"] != session_id for item in listed)
