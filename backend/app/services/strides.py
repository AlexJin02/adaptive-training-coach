"""Effective stride classification: FIT detection, corrected by the athlete's own record.

The FIT analysis stays as the watch data produced it. The athlete's answer is applied on
read, so changing it never needs the file again and the original detection stays visible.
"""

from __future__ import annotations

from typing import Any

from app import models
from app.services.garmin_fit import CLASS_STARTUP, CLASS_STRIDE

CHECK_NONE = "NONE"
CHECK_PRESENT = "PRESENT"
CHECKS = {CHECK_NONE, CHECK_PRESENT}
NOT_STRIDE = "NOT_STRIDE"


def _analysis(session: models.CompletedSession) -> dict[str, Any] | None:
    activity = session.garmin_activity
    if activity is None or not activity.laps_meta:
        return None
    return activity.laps_meta.get("analysis")


def effective(session: models.CompletedSession) -> list[dict[str, Any]]:
    """Every detected fast part with ``effective_classification`` and its source."""
    analysis = _analysis(session) or {}
    check = session.athlete_stride_check
    rows = []
    for row in analysis.get("strides") or []:
        detected = row.get("classification") or CLASS_STRIDE  # parser < 5 had no label
        if check == CHECK_NONE and detected == CLASS_STRIDE:
            label, source = NOT_STRIDE, "ATHLETE"
        else:
            label, source = detected, "DETECTED"
        rows.append({**row, "effective_classification": label, "classification_source": source})
    return rows


def count(session: models.CompletedSession) -> int:
    return sum(1 for row in effective(session) if row["effective_classification"] == CLASS_STRIDE)


def summary(session: models.CompletedSession) -> dict[str, Any]:
    rows = effective(session)
    return {
        "athlete_check": session.athlete_stride_check,
        "analysed": _analysis(session) is not None,
        "strides": sum(1 for r in rows if r["effective_classification"] == CLASS_STRIDE),
        "startup_accelerations": sum(
            1 for r in rows if r["effective_classification"] == CLASS_STARTUP
        ),
        "overridden_by_athlete": sum(1 for r in rows if r["classification_source"] == "ATHLETE"),
        "rows": rows,
    }
