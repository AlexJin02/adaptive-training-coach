from __future__ import annotations

import pytest
from test_garmin_fit_laps import stride_run
from test_handoff import DAY, seed_run

from app.services import core, garmin, garmin_fit, handoff, review, serializers
from app.services import strides as stride_rules

EASY = 1000 / 330  # m/s, the run's steady pace


def build(segments: list[tuple[int, float, float]]) -> list[garmin_fit.Sample]:
    """Samples from (seconds, speed m/s, power W) segments, one per second."""
    samples: list[garmin_fit.Sample] = []
    clock = distance = 0.0
    for seconds, speed, power in segments:
        for _ in range(seconds):
            samples.append(garmin_fit.Sample(t=clock, d=distance, v=speed, hr=150, power=power))
            clock += 1
            distance += speed
    return samples


def startup(peak: float, power: float, fast: int = 14) -> list[garmin_fit.Sample]:
    return build(
        [
            (4, 2.2, 200),
            (3, (2.2 + peak) / 2, power),
            (fast, peak, power),
            (3, (peak + EASY) / 2, 300),
            (3000, EASY, 300),
        ]
    )


def test_isolated_peak_in_first_minute_is_startup_acceleration_with_evidence():
    _baseline, rows = garmin_fit.detect_strides(startup(peak=EASY * 1.7, power=310), 1.0)
    assert len(rows) == 1
    row = rows[0]
    assert row["classification"] == "STARTUP_ACCELERATION"
    assert row["classification_confidence"] == "HIGH"
    assert row["classification_reasons"] == [
        "STARTS_IN_FIRST_60S",
        "ISOLATED",
        "SETTLES_TO_STEADY_PACE",
        "NO_MATCHING_POWER_SURGE",
        "MODEST_PEAK",
    ]
    evidence = row["classification_evidence"]
    assert evidence["start_seconds"] < 60 and evidence["set_size"] == 1
    assert evidence["peak_speed_ratio"] == pytest.approx(1.7, abs=0.02)
    assert evidence["peak_power_ratio"] == pytest.approx(1.03, abs=0.02)
    assert evidence["exit_speed_ratio"] == pytest.approx(1.0, abs=0.02)


def test_strong_startup_peak_stays_startup_acceleration_but_with_lower_confidence():
    _baseline, rows = garmin_fit.detect_strides(startup(peak=EASY * 1.95, power=520), 1.0)
    row = rows[0]
    assert row["classification"] == "STARTUP_ACCELERATION"
    assert row["classification_confidence"] == "MEDIUM"  # only "settles" supports it
    assert "POWER_SURGE" in row["classification_reasons"]
    assert "MODEST_PEAK" not in row["classification_reasons"]


def test_strides_starting_in_first_minute_are_still_strides_when_they_form_a_set():
    segments = [(20, EASY, 300)]
    for _ in range(4):
        segments += [(15, EASY * 1.8, 480), (80, 1000 / 360, 250)]
    segments += [(2400, EASY, 300)]
    _baseline, rows = garmin_fit.detect_strides(build(segments), 1.0)
    assert len(rows) == 4
    assert rows[0]["classification_evidence"]["start_seconds"] < 60
    assert {row["classification"] for row in rows} == {"STRIDE"}
    assert rows[0]["classification_reasons"][:2] == ["STARTS_IN_FIRST_60S", "PART_OF_SET"]
    assert rows[0]["classification_confidence"] == "HIGH"  # set of 4 with a power surge


def test_strides_later_in_the_run_are_unaffected():
    _baseline, rows = garmin_fit.detect_strides(stride_run(), 1.0)
    assert [row["classification"] for row in rows] == ["STRIDE"] * 5
    assert all("STARTS_IN_FIRST_60S" not in row["classification_reasons"] for row in rows)


def test_athlete_confirming_no_strides_overrides_detection_everywhere(db):
    item = seed_run(db)  # five detected strides
    session = core.get_completed_session(db, item.completed_session_id)
    assert stride_rules.count(session) == 5

    garmin.review(db, item.id, {"stride_check": "NONE"})
    session = core.get_completed_session(db, item.completed_session_id)
    out = serializers.completed_session(session)
    assert out["stride_check"] == "NONE"
    summary = out["stride_summary"]
    assert summary["strides"] == 0 and summary["overridden_by_athlete"] == 5
    assert {row["effective_classification"] for row in summary["rows"]} == {"NOT_STRIDE"}
    assert {row["classification"] for row in summary["rows"]} == {"STRIDE"}  # FIT kept as-is
    assert review.calendar_range(db, DAY, DAY)["days"][DAY.isoformat()]["runs"][0]["strides"] == 0
    text = handoff.daily_handoff(db, DAY)
    assert "確認本次**沒有** strides" in text
    assert "計為 0 段 `STRIDE`、5 段經使用者修正為 `NOT_STRIDE`" in text
    assert "`NOT_STRIDE`（使用者確認無 strides）（使用者修正）" in text

    garmin.review(db, item.id, {"stride_check": "PRESENT"})
    session = core.get_completed_session(db, item.completed_session_id)
    assert stride_rules.count(session) == 5
    assert "確認本次有做 strides" in handoff.daily_handoff(db, DAY)

    garmin.review(db, item.id, {"stride_check": None})
    session = core.get_completed_session(db, item.completed_session_id)
    assert session.athlete_stride_check is None and stride_rules.count(session) == 5
    with pytest.raises(ValueError):
        garmin.review(db, item.id, {"stride_check": "MAYBE"})


def test_confirming_no_strides_keeps_startup_accelerations_labelled_as_such(db):
    item = seed_run(db)
    rows = item.laps_meta["analysis"]["strides"]
    item.laps_meta = {
        **item.laps_meta,
        "analysis": {
            **item.laps_meta["analysis"],
            "strides": [{**rows[0], "classification": "STARTUP_ACCELERATION"}, *rows[1:]],
        },
    }
    db.commit()
    garmin.review(db, item.id, {"stride_check": "NONE"})
    session = core.get_completed_session(db, item.completed_session_id)
    labels = [row["effective_classification"] for row in stride_rules.effective(session)]
    assert labels == ["STARTUP_ACCELERATION"] + ["NOT_STRIDE"] * 4


def test_review_endpoint_validates_stride_check(client):
    response = client.post(
        "/api/v1/integrations/garmin/runs/999/review", json={"stride_check": "MAYBE"}
    )
    assert response.status_code == 422
