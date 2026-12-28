"""Анкета: конфиг, ответы с автосохранением, завершение и профиль (SPEC 5.5)."""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter

from app.core.errors import ApiError
from app.db.models import BriefAnswers, BriefProfile, Event, Project
from app.deps import DB, CurrentUser, owned_project
from app.domain.apartment.model import ApartmentModel
from app.domain.brief import photos
from app.domain.brief.config import load_config, question_map
from app.domain.brief.normalize import normalize
from app.domain.brief.state import derived, plan_vars, progress
from app.domain.brief.validate import AnswerError, check_answer
from app.domain.project_status import ProjectStatus as S
from app.domain.project_status import step_for
from app.schemas import BriefCompleteOut, BriefPatch, BriefStateOut, ErrorResponse
from app.services import notes
from app.services.projects import (
    brief_answers,
    brief_changed,
    confirmed_apartment,
    ensure_not_ordered,
    idx,
    latest_apartment,
    latest_profile,
)

router = APIRouter(tags=["brief"])
ERR: dict[int | str, dict[str, Any]] = {
    400: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
}


@router.get("/brief/config")
def brief_config() -> dict[str, Any]:
    return load_config()


def _plan(db: DB, p: Project) -> tuple[dict[str, Any], int | None]:
    a = confirmed_apartment(db, p.id) or latest_apartment(db, p.id)
    if a is None:
        return {}, None
    return plan_vars(ApartmentModel.model_validate(a.model)), (
        a.version if a.status == "confirmed" else None
    )


def _state(db: DB, p: Project, row: BriefAnswers | None) -> BriefStateOut:
    plan, _ = _plan(db, p)
    answers = row.answers if row else {}
    pr = progress(answers, plan)
    return BriefStateOut(
        config_version=load_config()["version"],
        answers=answers,
        plan=plan,
        derived=derived(answers, plan),
        total=pr["total"],
        answered=pr["answered"],
        visible=pr["visible"],
        required_missing=pr["required_missing"],
        completed_at=row.completed_at if row else None,
    )


@router.get("/projects/{project_id}/brief", responses=ERR)
def get_brief(project_id: uuid.UUID, user: CurrentUser, db: DB) -> BriefStateOut:
    p = owned_project(db, user, project_id)
    return _state(db, p, brief_answers(db, p.id))


@router.patch("/projects/{project_id}/brief", responses=ERR)
def patch_brief(
    project_id: uuid.UUID, body: BriefPatch, user: CurrentUser, db: DB
) -> BriefStateOut:
    """Сохраняет часть ответов. null удаляет ответ."""
    # блокировка: автосохранение и загрузка картинок пишут в одно поле answers
    p = owned_project(db, user, project_id, lock=True)
    ensure_not_ordered(p)
    cfg = load_config()
    qmap = question_map()
    styles = {s["id"] for s in cfg["styles"]}
    for qid, v in body.answers.items():
        if qid not in qmap:
            raise ApiError(
                422, "unknown_question", f"Нет такого вопроса: {qid}", {"question_id": qid}
            )
        if v is not None:
            try:
                check_answer(qmap[qid], v, styles)
            except AnswerError as e:
                raise ApiError(422, "invalid_answer", str(e), {"question_id": qid}) from e

    row = brief_answers(db, p.id)
    merged = dict(row.answers or {}) if row else {}
    for qid, v in body.answers.items():
        if qmap[qid]["type"] == "photos":
            # список картинок ведут загрузка и удаление, автосохранение меняет только пометки
            try:
                kept = photos.merge_tags(merged.get(qid), v or [], photos.prefix(p.id))
            except AnswerError as e:
                raise ApiError(422, "invalid_answer", str(e), {"question_id": qid}) from e
            if kept:
                merged[qid] = kept
        elif v is None:
            merged.pop(qid, None)
        else:
            merged[qid] = v
    row = store_answers(db, p, row, merged)
    db.commit()
    return _state(db, p, row)


def store_answers(
    db: DB, p: Project, row: BriefAnswers | None, merged: dict[str, Any]
) -> BriefAnswers:
    """Записывает ответы. Если они изменились, анкета и ТЗ потребуют подтверждения заново."""
    if row is None:
        row = BriefAnswers(project_id=p.id, config_version=load_config()["version"], answers={})
        db.add(row)
    changed = merged != (row.answers or {})
    row.answers = merged
    plan, _ = _plan(db, p)
    pr = progress(merged, plan)
    row.progress = {"total": pr["total"], "answered": pr["answered"]}
    if changed and row.completed_at is not None:
        row.completed_at = None
    if changed:
        brief_changed(p)
        if p.status == S.plan_confirmed:
            p.status = S.brief_in_progress
    return row


@router.post("/projects/{project_id}/brief/complete", responses=ERR)
def complete_brief(project_id: uuid.UUID, user: CurrentUser, db: DB) -> BriefCompleteOut:
    p = owned_project(db, user, project_id, lock=True)
    ensure_not_ordered(p)
    row = brief_answers(db, p.id)
    answers = row.answers if row else {}
    plan, apt_version = _plan(db, p)
    pr = progress(answers, plan)
    if row is None or pr["required_missing"]:
        raise ApiError(
            422,
            "brief_incomplete",
            "Ответьте на обязательные вопросы",
            {"required_missing": pr["required_missing"]},
        )
    profile = normalize(answers, plan)
    now = datetime.now(UTC)
    row.completed_at = now
    prev = latest_profile(db, p.id)
    db.add(
        BriefProfile(
            project_id=p.id,
            version=(prev.version + 1) if prev else 1,
            apartment_version=apt_version,
            profile=profile,
            # решения конфликтов переносим: если конфликт остался, выбор клиента сохранится
            resolutions=dict(prev.resolutions or {}) if prev else {},
            notes=notes.carry(prev, profile),
        )
    )
    if idx(p.status) >= idx(S.plan_confirmed):
        p.status = S.brief_done
    db.add(
        Event(
            user_id=user.id,
            project_id=p.id,
            name="brief_completed",
            props={"answered": pr["answered"], "total": pr["total"]},
        )
    )
    db.commit()
    step = step_for(p.status)
    return BriefCompleteOut(status=p.status, next_route=step.route)
