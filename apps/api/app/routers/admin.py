"""Админка (SPEC 5.9): очередь планов, шаблоны ЖК, заказы, заявки на обмер. Роль operator или admin."""

import json
import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select

from app.core import storage
from app.core.errors import ApiError, not_found
from app.db.models import (
    Apartment,
    Design,
    Event,
    GenerationJob,
    MeasurerRequest,
    Order,
    PlanSource,
    Project,
    RecognitionJob,
    User,
    ZhkTemplate,
)
from app.deps import DB, current_user
from app.domain import order_status
from app.domain.apartment.geometry import detect_rooms, recompute, total_area_m2
from app.domain.apartment.model import ApartmentModel, Meta, Underlay
from app.domain.apartment.validate import has_errors, validate
from app.domain.brief.state import plan_vars
from app.domain.project_status import ProjectStatus as S
from app.routers.apartment import apartment_out, save_model
from app.schemas import (
    AdminMeasurerOut,
    AdminOrderOut,
    AdminPlanJobOut,
    AdminTemplateIn,
    AdminTemplateOut,
    AdminTemplatePatch,
    ApartmentCheck,
    ApartmentCheckOut,
    ApartmentOut,
    ApartmentSave,
    DesignVersionOut,
    DetectedRooms,
    ErrorResponse,
    GenerationJobOut,
    IssueOut,
    OrderDesignOut,
    StatusIn,
)
from app.services import generation
from app.services.projects import latest_apartment

STAFF = ("operator", "admin")


def staff_user(user: Annotated[User, Depends(current_user)]) -> User:
    if user.role not in STAFF:
        raise ApiError(403, "forbidden", "Раздел только для команды gAudI")
    return user


Staff = Annotated[User, Depends(staff_user)]
router = APIRouter(prefix="/admin", tags=["admin"])
ERR: dict[int | str, dict[str, Any]] = {
    403: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
}
MEASURER_STATUSES = ("new", "contacted", "done", "cancelled")


def _project(db: DB, project_id: uuid.UUID) -> Project:
    p = db.get(Project, project_id)
    if p is None:
        raise not_found("Проект не найден")
    return p


def _source(db: DB, project_id: uuid.UUID) -> PlanSource | None:
    return db.scalar(
        select(PlanSource)
        .where(PlanSource.project_id == project_id)
        .order_by(PlanSource.created_at.desc())
        .limit(1)
    )


# ------------------------------------------------------------------ очередь планов
@router.get("/plan-jobs")
def plan_jobs(
    staff: Staff, db: DB, status: Literal["needs_operator", "done", "all"] = "needs_operator"
) -> list[AdminPlanJobOut]:
    del staff
    stmt = select(RecognitionJob, Project).join(Project, Project.id == RecognitionJob.project_id)
    if status != "all":
        stmt = stmt.where(RecognitionJob.status == status)
    rows = db.execute(stmt.order_by(RecognitionJob.created_at).limit(200)).all()
    return [
        AdminPlanJobOut(
            id=j.id,
            project_id=p.id,
            project_title=p.title,
            city=p.city,
            status=j.status,
            created_at=j.created_at,
            has_apartment=latest_apartment(db, p.id) is not None,
        )
        for j, p in rows
    ]


@router.post("/plan-jobs/{job_id}/take", responses=ERR)
def take_job(job_id: uuid.UUID, staff: Staff, db: DB) -> ApartmentOut:
    """Взять план в работу: если модели ещё нет, создаём пустую с подложкой клиента."""
    del staff
    job = db.get(RecognitionJob, job_id)
    if job is None:
        raise not_found("Задача не найдена")
    a = latest_apartment(db, job.project_id)
    if a is None:
        src = db.get(PlanSource, job.plan_source_id)
        meta = Meta(source="upload")
        if src and src.underlay_key:
            meta = Meta(source="upload", underlay=Underlay(key=src.underlay_key))
        a = Apartment(
            project_id=job.project_id,
            version=1,
            model=ApartmentModel(meta=meta).model_dump(mode="json", by_alias=True),
            status="draft",
            author="operator",
            source_job_id=job.id,
        )
        db.add(a)
        db.commit()
    return apartment_out(a)


@router.post("/plan-jobs/{job_id}/done", responses=ERR)
def job_done(job_id: uuid.UUID, staff: Staff, db: DB) -> AdminPlanJobOut:
    """План готов: возвращаем клиенту на проверку и подтверждение."""
    job = db.get(RecognitionJob, job_id)
    if job is None:
        raise not_found("Задача не найдена")
    p = _project(db, job.project_id)
    a = latest_apartment(db, p.id)
    if a is None:
        raise ApiError(409, "no_model", "Сначала нарисуйте план")
    model = recompute(ApartmentModel.model_validate(a.model))
    if has_errors(validate(model)) or not model.rooms:
        raise ApiError(422, "plan_invalid", "На плане есть ошибки, исправьте отмеченные места")
    job.status, job.engine = "done", "operator"
    if p.status in (S.plan_recognizing, S.plan_pending, S.draft):
        p.status = S.plan_review
    db.add(Event(user_id=staff.id, project_id=p.id, name="operator_plan_done", props={}))
    db.commit()
    return AdminPlanJobOut(
        id=job.id,
        project_id=p.id,
        project_title=p.title,
        city=p.city,
        status=job.status,
        created_at=job.created_at,
        has_apartment=True,
    )


@router.get("/projects/{project_id}/apartment", responses=ERR)
def admin_get_apartment(project_id: uuid.UUID, staff: Staff, db: DB) -> ApartmentOut:
    del staff
    a = latest_apartment(db, _project(db, project_id).id)
    if a is None:
        raise not_found("План ещё не добавлен")
    return apartment_out(a)


@router.put("/projects/{project_id}/apartment", responses=ERR)
def admin_save_apartment(
    project_id: uuid.UUID, body: ApartmentSave, staff: Staff, db: DB
) -> ApartmentOut:
    del staff
    p = _project(db, project_id)
    if p.status == S.order_queued:
        raise ApiError(409, "order_exists", "Заказ уже создан, план менять нельзя")
    a = save_model(db, p, body.model, body.base_version, author="operator")
    db.commit()
    return apartment_out(a)


@router.post("/projects/{project_id}/apartment/validate", responses=ERR)
def admin_check(
    project_id: uuid.UUID, body: ApartmentCheck, staff: Staff, db: DB
) -> ApartmentCheckOut:
    del staff
    _project(db, project_id)
    model = recompute(body.model)
    return ApartmentCheckOut(
        model=model,
        issues=[IssueOut(**i.dict()) for i in validate(model)],
        total_area_m2=total_area_m2(model),
    )


@router.post("/projects/{project_id}/apartment/detect-rooms", responses=ERR)
def admin_rooms(project_id: uuid.UUID, body: ApartmentCheck, staff: Staff, db: DB) -> DetectedRooms:
    del staff
    _project(db, project_id)
    return DetectedRooms(
        polygons=[[p.model_dump() for p in poly] for poly in detect_rooms(body.model)]
    )


# ------------------------------------------------------------------ шаблоны ЖК
def _template_out(t: ZhkTemplate) -> AdminTemplateOut:
    return AdminTemplateOut.model_validate(t, from_attributes=True)


@router.get("/templates")
def templates(staff: Staff, db: DB) -> list[AdminTemplateOut]:
    del staff
    rows = db.scalars(select(ZhkTemplate).order_by(ZhkTemplate.created_at.desc()).limit(500))
    return [_template_out(t) for t in rows]


def _model_from_project(db: DB, project_id: uuid.UUID) -> tuple[dict[str, Any], int, float]:
    a = latest_apartment(db, _project(db, project_id).id)
    if a is None:
        raise ApiError(409, "no_model", "В проекте нет плана")
    model = recompute(ApartmentModel.model_validate(a.model))
    if has_errors(validate(model)) or not model.rooms:
        raise ApiError(422, "plan_invalid", "На плане есть ошибки, сначала исправьте их")
    model.meta.underlay = None  # подложка клиента в шаблон не попадает
    model.meta.source = "template"
    data = model.model_dump(mode="json", by_alias=True)
    return data, plan_vars(model)["rooms_count"], total_area_m2(model)


@router.post("/templates", status_code=201, responses=ERR)
def create_template(body: AdminTemplateIn, staff: Staff, db: DB) -> AdminTemplateOut:
    """Шаблон из плана проекта: инженер загружает план, правит в редакторе и сохраняет карточку ЖК."""
    data, rooms_count, area = _model_from_project(db, body.source_project_id)
    t = ZhkTemplate(
        slug=f"t-{uuid.uuid4().hex[:12]}",
        city=body.city,
        developer=body.developer,
        complex_name=body.complex_name,
        building=body.building,
        series=body.series,
        rooms_count=rooms_count,
        area_m2=area,
        model=data,
        published=body.published,
    )
    db.add(t)
    db.add(Event(user_id=staff.id, name="template_created", props={"slug": t.slug}))
    db.commit()
    return _template_out(t)


@router.patch("/templates/{template_id}", responses=ERR)
def patch_template(
    template_id: uuid.UUID, body: AdminTemplatePatch, staff: Staff, db: DB
) -> AdminTemplateOut:
    del staff
    t = db.get(ZhkTemplate, template_id)
    if t is None:
        raise not_found("Шаблон не найден")
    for k, v in body.model_dump(exclude_unset=True, exclude={"source_project_id"}).items():
        setattr(t, k, v)
    if body.source_project_id:
        t.model, t.rooms_count, t.area_m2 = _model_from_project(db, body.source_project_id)
    db.commit()
    return _template_out(t)


# ------------------------------------------------------------------ заказы
def _admin_order(o: Order, p: Project) -> AdminOrderOut:
    c = o.package.get("concept", {})
    return AdminOrderOut(
        id=o.id,
        project_id=p.id,
        project_title=p.title,
        city=p.city,
        status=o.status,
        created_at=o.created_at,
        concept_name=c.get("name"),
        total_area_m2=total_area_m2(
            recompute(ApartmentModel.model_validate(o.package["apartment"]["model"]))
        ),
    )


@router.get("/orders")
def orders(staff: Staff, db: DB, status: str | None = None) -> list[AdminOrderOut]:
    del staff
    stmt = select(Order, Project).join(Project, Project.id == Order.project_id)
    if status:
        stmt = stmt.where(Order.status == status)
    rows = db.execute(stmt.order_by(Order.created_at.desc()).limit(500)).all()
    return [_admin_order(o, p) for o, p in rows]


@router.get("/orders/{order_id}/package", responses=ERR)
def order_package(order_id: uuid.UUID, staff: Staff, db: DB) -> Response:
    """OrderPackage файлом JSON."""
    del staff
    o = db.get(Order, order_id)
    if o is None:
        raise not_found("Заказ не найден")
    body = json.dumps(o.package, ensure_ascii=False, indent=2)
    name = f"order-{o.id}.json"
    return Response(
        body,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.patch("/orders/{order_id}", responses=ERR)
def patch_order(order_id: uuid.UUID, body: StatusIn, staff: Staff, db: DB) -> AdminOrderOut:
    del staff
    o = db.get(Order, order_id)
    if o is None:
        raise not_found("Заказ не найден")
    if body.status != order_status.S.cancelled:  # остальное ведут генерация и одобрение
        raise ApiError(422, "bad_status", "Вручную заказ можно только отменить")
    order_status.move(o, body.status)
    db.commit()
    return _admin_order(o, _project(db, o.project_id))


# ------------------------------------------------------------------ проект заказа (генератор)
def _order_design(db: DB, o: Order) -> OrderDesignOut:
    job = db.scalar(
        select(GenerationJob)
        .where(GenerationJob.order_id == o.id)
        .order_by(GenerationJob.created_at.desc())
        .limit(1)
    )
    designs = db.scalars(
        select(Design).where(Design.order_id == o.id).order_by(Design.version.desc())
    ).all()
    d = designs[0] if designs else None
    return OrderDesignOut(
        order_id=o.id,
        job=GenerationJobOut.model_validate(job, from_attributes=True) if job else None,
        design=DesignVersionOut(
            id=d.id,
            version=d.version,
            status=d.status,  # type: ignore[arg-type]
            author=d.author,  # type: ignore[arg-type]
            report=d.report,
            pdf_url=storage.presign_get(d.pdf_key) if d.pdf_key else None,
            created_at=d.created_at,
        )
        if d
        else None,
        versions=len(designs),
    )


@router.get("/orders/{order_id}/design", responses=ERR)
def order_design(order_id: uuid.UUID, staff: Staff, db: DB) -> OrderDesignOut:
    """Проект заказа: статус генерации, последняя версия, ссылка на PDF."""
    del staff
    o = db.get(Order, order_id)
    if o is None:
        raise not_found("Заказ не найден")
    return _order_design(db, o)


@router.post("/orders/{order_id}/regenerate", responses=ERR)
def regenerate(order_id: uuid.UUID, staff: Staff, db: DB) -> OrderDesignOut:
    """Новая генерация: старые версии остаются, появится следующая."""
    del staff
    o = db.get(Order, order_id)
    if o is None:
        raise not_found("Заказ не найден")
    running = db.scalar(
        select(GenerationJob).where(
            GenerationJob.order_id == o.id, GenerationJob.status.in_(("queued", "running"))
        )
    )
    if running is not None:
        raise ApiError(409, "generation_running", "Генерация уже идёт")
    order_status.move(o, order_status.S.generating)
    generation.enqueue(db, o)
    return _order_design(db, o)


# ------------------------------------------------------------------ заявки на обмер
def _measurer(m: MeasurerRequest, p: Project) -> AdminMeasurerOut:
    return AdminMeasurerOut(
        id=m.id,
        project_id=p.id,
        project_title=p.title,
        city=p.city,
        phone=m.phone,
        address=m.address,
        preferred_time=m.preferred_time,
        comment=m.comment,
        status=m.status,
        created_at=m.created_at,
    )


@router.get("/measurer-requests")
def measurer_requests(staff: Staff, db: DB, status: str | None = None) -> list[AdminMeasurerOut]:
    del staff
    stmt = select(MeasurerRequest, Project).join(Project, Project.id == MeasurerRequest.project_id)
    if status:
        stmt = stmt.where(MeasurerRequest.status == status)
    rows = db.execute(stmt.order_by(MeasurerRequest.created_at.desc()).limit(500)).all()
    return [_measurer(m, p) for m, p in rows]


@router.patch("/measurer-requests/{request_id}", responses=ERR)
def patch_measurer(request_id: uuid.UUID, body: StatusIn, staff: Staff, db: DB) -> AdminMeasurerOut:
    del staff
    m = db.get(MeasurerRequest, request_id)
    if m is None:
        raise not_found("Заявка не найдена")
    if body.status not in MEASURER_STATUSES:
        raise ApiError(422, "bad_status", "Такого статуса нет")
    m.status = body.status
    db.commit()
    return _measurer(m, _project(db, m.project_id))
