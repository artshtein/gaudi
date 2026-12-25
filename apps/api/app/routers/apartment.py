"""Модель квартиры проекта: черновик, проверка, подтверждение (SPEC 5.4)."""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Response

from app.core import storage
from app.core.errors import ApiError, not_found
from app.db.models import Apartment, Event, Project
from app.deps import DB, CurrentUser, owned_project
from app.domain.apartment.geometry import detect_rooms, recompute, total_area_m2
from app.domain.apartment.model import ApartmentModel
from app.domain.apartment.validate import has_errors, validate
from app.domain.project_status import ProjectStatus as S
from app.schemas import (
    ApartmentCheck,
    ApartmentCheckOut,
    ApartmentOut,
    ApartmentSave,
    ConfirmIn,
    DetectedRooms,
    ErrorResponse,
    IssueOut,
)
from app.services import measure_sheet
from app.services.projects import (
    ensure_not_ordered,
    latest_apartment,
    plan_reopened,
    status_after_plan,
)

router = APIRouter(prefix="/projects/{project_id}/apartment", tags=["apartment"])
ERR: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
}


def apartment_out(a: Apartment) -> ApartmentOut:
    model = recompute(ApartmentModel.model_validate(a.model))
    underlay = model.meta.underlay
    return ApartmentOut(
        version=a.version,
        status=a.status,
        author=a.author,
        model=model,  # type: ignore[arg-type]
        issues=[IssueOut(**i.dict()) for i in validate(model)],
        total_area_m2=total_area_m2(model),
        underlay_url=storage.presign_get(underlay.key) if underlay else None,
    )


def _get(db: DB, p: Project, *, staff: bool = False) -> Apartment:
    a = latest_apartment(db, p.id)
    if a is None or (not staff and p.status == S.plan_recognizing):
        raise not_found("План ещё не добавлен")
    return a


@router.get("", response_model=ApartmentOut, responses=ERR)
def get_apartment(project_id: uuid.UUID, user: CurrentUser, db: DB) -> ApartmentOut:
    return apartment_out(_get(db, owned_project(db, user, project_id)))


@router.get(
    "/measure.pdf",
    response_class=Response,
    responses={**ERR, 200: measure_sheet.PDF_RESPONSE},
)
def measure_pdf(project_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    """Обмерный план на A3 по последней версии квартиры, до анкеты и заказа."""
    p = owned_project(db, user, project_id)
    return measure_sheet.response(p.id, _get(db, p), "pdf")


@router.get(
    "/measure.png",
    response_class=Response,
    responses={**ERR, 200: measure_sheet.PNG_RESPONSE},
)
def measure_png(project_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    """Тот же лист картинкой."""
    p = owned_project(db, user, project_id)
    return measure_sheet.response(p.id, _get(db, p), "png")


@router.get(
    "/measure.svg",
    response_class=Response,
    responses={**ERR, 200: measure_sheet.SVG_RESPONSE},
)
def measure_svg(project_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    """Тот же лист вектором: открыть в редакторе или вставить в свой чертёж."""
    p = owned_project(db, user, project_id)
    return measure_sheet.response(p.id, _get(db, p), "svg")


def save_model(
    db: DB, p: Project, model: ApartmentModel, base_version: int, author: str
) -> Apartment:
    a = _get(db, p, staff=author == "operator")
    if a.version != base_version:
        raise ApiError(
            409,
            "version_conflict",
            "План изменился в другом окне или его поправил инженер. Загрузите свежую версию",
        )
    data = recompute(model).model_dump(mode="json", by_alias=True)
    # новая версия: после подтверждения или когда план переходит между клиентом и инженером
    if a.status == "confirmed" or (a.author == "operator") != (author == "operator"):
        a = Apartment(
            project_id=p.id,
            version=a.version + 1,
            model=data,
            status="draft",
            author=author,
            source_job_id=a.source_job_id,
        )
        db.add(a)
    else:
        a.model = data
        a.author = author
    if p.status not in ("plan_review", "plan_recognizing"):
        plan_reopened(p)
    return a


@router.put("", response_model=ApartmentOut, responses=ERR)
def save_apartment(
    project_id: uuid.UUID, body: ApartmentSave, user: CurrentUser, db: DB
) -> ApartmentOut:
    p = owned_project(db, user, project_id, lock=True)
    ensure_not_ordered(p)
    a = save_model(db, p, body.model, body.base_version, author="client")
    db.commit()
    return apartment_out(a)


@router.post("/validate", response_model=ApartmentCheckOut, responses=ERR)
def check(
    project_id: uuid.UUID, body: ApartmentCheck, user: CurrentUser, db: DB
) -> ApartmentCheckOut:
    owned_project(db, user, project_id)
    model = recompute(body.model)
    return ApartmentCheckOut(
        model=model,
        issues=[IssueOut(**i.dict()) for i in validate(model)],
        total_area_m2=total_area_m2(model),
    )


@router.post("/detect-rooms", response_model=DetectedRooms, responses=ERR)
def rooms(project_id: uuid.UUID, body: ApartmentCheck, user: CurrentUser, db: DB) -> DetectedRooms:
    owned_project(db, user, project_id)
    return DetectedRooms(
        polygons=[[p.model_dump() for p in poly] for poly in detect_rooms(body.model)]
    )


@router.post("/confirm", response_model=ApartmentOut, responses=ERR)
def confirm(project_id: uuid.UUID, body: ConfirmIn, user: CurrentUser, db: DB) -> ApartmentOut:
    p = owned_project(db, user, project_id, lock=True)
    ensure_not_ordered(p)
    a = _get(db, p)
    if a.version != body.base_version:
        raise ApiError(409, "version_conflict", "План изменился. Загрузите свежую версию")
    model = recompute(ApartmentModel.model_validate(a.model))
    if has_errors(validate(model)):
        raise ApiError(422, "plan_invalid", "На плане есть ошибки, исправьте отмеченные места")
    if a.status != "confirmed":
        a.status = "confirmed"
        a.confirmed_at = datetime.now(UTC)
        a.model = model.model_dump(mode="json", by_alias=True)
        p.status = status_after_plan(db, p)
        db.add(
            Event(
                user_id=user.id,
                project_id=p.id,
                name="plan_confirmed",
                props={"version": a.version, "rooms": len(model.rooms)},
            )
        )
    db.commit()
    return apartment_out(a)
