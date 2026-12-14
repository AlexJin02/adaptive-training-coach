from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.enums import AdaptationDecision, PlanStatus
from app.services import core


def list_goals(db: Session) -> list[models.Goal]:
    return list(db.scalars(select(models.Goal).order_by(models.Goal.created_at.desc())))


def list_planned_sessions(
    db: Session, start: date | None = None, end: date | None = None
) -> list[models.PlannedSession]:
    statement = select(models.PlannedSession)
    statement = statement.where(models.PlannedSession.status != PlanStatus.CANCELLED)
    if start is not None and end is not None:
        statement = statement.where(models.PlannedSession.session_date.between(start, end))
    return list(
        db.scalars(statement.order_by(models.PlannedSession.session_date, models.PlannedSession.id))
    )


def update_planned_session(
    db: Session, session_id: int, values: dict[str, Any]
) -> models.PlannedSession:
    item = db.get(models.PlannedSession, session_id)
    if item is None:
        raise LookupError("Planned session not found")
    return core.update_planned_session(
        db, item, values, values.get("revision_reason", "Manual edit")
    )


def get_planned_session(db: Session, session_id: int) -> models.PlannedSession:
    item = db.get(models.PlannedSession, session_id)
    if item is None:
        raise LookupError("Planned session not found")
    return item


def skip_planned_session(
    db: Session, session_id: int
) -> tuple[models.PlannedSession, list[models.AdaptationEvent]]:
    item = db.get(models.PlannedSession, session_id)
    if item is None:
        raise LookupError("Planned session not found")
    return item, core.mark_planned_session_skipped(db, item)


def record_completed_session(
    db: Session, values: dict[str, Any], *, commit: bool = True
) -> models.CompletedSession:
    # A log is factual evidence only. Legacy derived data remains readable but new records no
    # longer trigger load/readiness calculations, AI analysis, or autonomous plan changes.
    return core.create_completed_session(db, values, commit=commit)


def get_completed_session(db: Session, session_id: int) -> models.CompletedSession:
    return core.get_completed_session(db, session_id)


def update_completed_session(
    db: Session, session_id: int, values: dict[str, Any]
) -> models.CompletedSession:
    return core.update_completed_session(db, session_id, values)


def cancel_planned_session(db: Session, session_id: int) -> models.PlannedSession:
    item = db.get(models.PlannedSession, session_id)
    if item is None:
        raise LookupError("Planned session not found")
    return core.update_planned_session(
        db, item, {"status": "CANCELLED"}, "Removed from active Calendar"
    )


def delete_completed_session(db: Session, session_id: int) -> int:
    return core.delete_completed_session(db, session_id)


def record_recovery_checkin(db: Session, values: dict[str, Any]) -> models.RecoveryCheckin:
    return core.create_recovery_checkin(db, values)


def today_context(
    db: Session,
) -> tuple[
    models.AthleteProfile,
    models.Goal | None,
    list[tuple[models.AdaptationEvent, str]],
]:
    profile = core.get_profile(db)
    goal = db.scalar(select(models.Goal).where(models.Goal.is_current.is_(True)).limit(1))
    adaptations = list(
        db.scalars(
            select(models.AdaptationEvent)
            .where(models.AdaptationEvent.decision == AdaptationDecision.PENDING)
            .order_by(models.AdaptationEvent.created_at.desc())
        )
    )
    return profile, goal, _adaptations_with_titles(db, adaptations)


def _adaptations_with_titles(
    db: Session, items: list[models.AdaptationEvent]
) -> list[tuple[models.AdaptationEvent, str]]:
    session_ids = {item.affected_session_id for item in items if item.affected_session_id}
    titles = {
        item.id: item.title
        for item in db.scalars(
            select(models.PlannedSession).where(models.PlannedSession.id.in_(session_ids))
        )
    }
    return [(item, titles.get(item.affected_session_id, "Planned session")) for item in items]


def list_adaptations(db: Session) -> list[tuple[models.AdaptationEvent, str]]:
    items = list(
        db.scalars(
            select(models.AdaptationEvent).order_by(models.AdaptationEvent.created_at.desc())
        )
    )
    return _adaptations_with_titles(db, items)


def propose_adaptations(db: Session) -> list[tuple[models.AdaptationEvent, str]]:
    return _adaptations_with_titles(db, core.create_adaptation_proposals(db))


def decide_adaptation(
    db: Session,
    adaptation_id: int,
    decision: str,
    proposed_plan: dict[str, Any] | None,
) -> tuple[models.AdaptationEvent, str]:
    item = db.get(models.AdaptationEvent, adaptation_id)
    if item is None:
        raise LookupError("Adaptation not found")
    item = core.decide_adaptation(db, item, decision, proposed_plan)
    return _adaptations_with_titles(db, [item])[0]


def list_weekly_reviews(db: Session) -> list[models.WeeklyReview]:
    return list(
        db.scalars(select(models.WeeklyReview).order_by(models.WeeklyReview.week_start.desc()))
    )
