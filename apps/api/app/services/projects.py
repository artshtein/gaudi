"""Переходы статусов проекта (SPEC 4.3)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Apartment, BriefAnswers, BriefProfile, PlanSource, Project
from app.domain.project_status import ORDER, ProjectStatus

S = ProjectStatus


def idx(status: str) -> int:
    return ORDER.index(ProjectStatus(status))


def latest_source(db: Session, project_id) -> PlanSource | None:
    return db.scalar(
        select(PlanSource)
        .where(PlanSource.project_id == project_id)
        .order_by(PlanSource.created_at.desc(), PlanSource.id.desc())
        .limit(1)
    )


def latest_apartment(db: Session, project_id) -> Apartment | None:
    return db.scalar(
        select(Apartment)
        .where(Apartment.project_id == project_id)
        .order_by(Apartment.version.desc())
        .limit(1)
    )


def confirmed_apartment(db: Session, project_id) -> Apartment | None:
    return db.scalar(
        select(Apartment)
        .where(Apartment.project_id == project_id, Apartment.status == "confirmed")
        .order_by(Apartment.version.desc())
        .limit(1)
    )


def brief_answers(db: Session, project_id) -> BriefAnswers | None:
    return db.scalar(select(BriefAnswers).where(BriefAnswers.project_id == project_id))


def latest_profile(db: Session, project_id) -> BriefProfile | None:
    return db.scalar(
        select(BriefProfile)
        .where(BriefProfile.project_id == project_id)
        .order_by(BriefProfile.version.desc())
        .limit(1)
    )


def ensure_not_ordered(p: Project) -> None:
    from app.core.errors import ApiError

    if p.status == S.order_queued:
        raise ApiError(409, "order_exists", "Заказ уже создан, проект нельзя менять")


def status_after_plan(db: Session, p: Project) -> ProjectStatus:
    """Куда идти после подтверждения плана: анкета, или сразу ТЗ, если анкета уже готова."""
    ans = brief_answers(db, p.id)
    if ans and ans.completed_at:
        return S.brief_done
    if ans and ans.answers:
        return S.brief_in_progress
    return S.plan_confirmed


def plan_reopened(p: Project) -> None:
    """План снова правится: шаг 1. Анкету не трогаем, ТЗ потребует подтверждения заново."""
    p.status = S.plan_review


def brief_changed(p: Project) -> None:
    """Ответ анкеты поменялся: если ТЗ уже было, его нужно подтвердить заново."""
    if idx(p.status) >= idx(S.brief_done):
        p.status = S.brief_in_progress
