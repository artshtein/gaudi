"""Проверка реалистичности и ТЗ (SPEC 5.6)."""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter

from app.core.errors import ApiError
from app.db.models import BriefProfile, Event, Project
from app.deps import DB, CurrentUser, owned_project
from app.domain.project_status import ProjectStatus as S
from app.schemas import ConflictOut, ErrorResponse, ResolveIn, TzNotes, TzNotesIn, TzOut, TzSection
from app.services import notes
from app.services.projects import ensure_not_ordered, idx
from app.services.tz import TzState, evaluate, persist

router = APIRouter(prefix="/projects/{project_id}/tz", tags=["tz"])
ERR: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
}


def _out(p: Project, st: TzState) -> TzOut:
    return TzOut(
        profile_version=st.profile_row.version,
        conflicts=[
            ConflictOut(
                id=c["id"],
                level=c["level"],
                title=c["title"],
                text=c["text"],
                why=c["why"],
                options=[{"id": o["id"], "label": o["label"]} for o in c["options"]],
                chosen=c["chosen"],
            )
            for c in st.conflicts
        ],
        sections=[TzSection(**s) for s in st.sections],
        tz_text=st.text,
        notes=TzNotes(
            status=notes.status(p, st.profile_row),
            text=notes.source(st.profile_row),
            items=notes.items(st.profile_row),
        ),
        confirmed=st.profile_row.confirmed_at is not None,
        unresolved=st.unresolved,
    )


@router.get("", responses=ERR)
def get_tz(project_id: uuid.UUID, user: CurrentUser, db: DB) -> TzOut:
    p = owned_project(db, user, project_id, lock=True)
    st = evaluate(db, p)
    persist(st)
    if p.status == S.brief_done:
        p.status = S.tz_review
    if idx(p.status) < idx(S.tz_confirmed) and st.profile_row.confirmed_at is not None:
        st.profile_row.confirmed_at = None  # план или анкета поменялись после подтверждения
    db.commit()
    return _out(p, st)


def _reopen(p: Project, row: BriefProfile) -> None:
    """ТЗ поменялось: его нужно подтвердить заново, концепцию выбрать после этого."""
    row.confirmed_at = None
    if idx(p.status) >= idx(S.brief_done):
        p.status = S.tz_review


@router.post("/notes/parse", responses=ERR)
def parse_notes(project_id: uuid.UUID, user: CurrentUser, db: DB) -> TzOut:
    """Разбирает «Что мы упустили» в пункты. Экран ТЗ зовёт отдельно и показывает ТЗ, не дожидаясь
    ответа. Повторный вызов с тем же текстом модель не трогает."""
    p = owned_project(db, user, project_id)
    evaluate(db, p)  # 409, если анкета или план не готовы
    notes.parse(db, p, user)
    p = owned_project(db, user, project_id, lock=True)
    st = evaluate(db, p)
    persist(st)
    db.commit()
    return _out(p, st)


@router.put("/notes", responses=ERR)
def save_notes(project_id: uuid.UUID, body: TzNotesIn, user: CurrentUser, db: DB) -> TzOut:
    """Правка пунктов клиентом. Сбрасывает подтверждение ТЗ, как любая правка анкеты."""
    p = owned_project(db, user, project_id, lock=True)
    ensure_not_ordered(p)
    row = evaluate(db, p).profile_row
    if notes.status(p, row) != "parsed":
        raise ApiError(409, "notes_not_parsed", "Пунктов пока нет, обновите страницу")
    if notes.edit(row, body.items):
        _reopen(p, row)
    st = evaluate(db, p)
    persist(st)
    db.commit()
    return _out(p, st)


@router.post("/resolve", responses=ERR)
def resolve_conflict(project_id: uuid.UUID, body: ResolveIn, user: CurrentUser, db: DB) -> TzOut:
    p = owned_project(db, user, project_id, lock=True)
    ensure_not_ordered(p)
    st = evaluate(db, p)
    c = next((c for c in st.conflicts if c["id"] == body.conflict_id), None)
    if c is None or not any(o["id"] == body.option_id for o in c["options"]):
        raise ApiError(422, "unknown_option", "Такого решения нет, обновите страницу")
    row = st.profile_row
    row.resolutions = {**(row.resolutions or {}), body.conflict_id: body.option_id}
    _reopen(p, row)
    st = evaluate(db, p)
    persist(st)
    db.commit()
    return _out(p, st)


@router.post("/confirm", responses=ERR)
def confirm_tz(project_id: uuid.UUID, user: CurrentUser, db: DB) -> TzOut:
    # блокировка: разбор пожеланий не должен поменять ТЗ в момент подтверждения
    p = owned_project(db, user, project_id, lock=True)
    ensure_not_ordered(p)
    st = evaluate(db, p)
    if st.unresolved:
        raise ApiError(
            422,
            "conflicts_unresolved",
            "Выберите решение для каждого несовпадения",
            {"unresolved": st.unresolved},
        )
    persist(st)
    st.profile_row.confirmed_at = datetime.now(UTC)
    if idx(p.status) < idx(S.tz_confirmed):
        p.status = S.tz_confirmed
    db.add(
        Event(
            user_id=user.id,
            project_id=p.id,
            name="tz_confirmed",
            props={"conflicts": len(st.conflicts)},
        )
    )
    db.commit()
    return _out(p, st)
