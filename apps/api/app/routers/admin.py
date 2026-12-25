"""Админка (SPEC 5.9): очередь планов, шаблоны ЖК, заказы, заявки на обмер. Роль operator или admin."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select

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
from app.scene.build import stored_scene
from app.scene.model import Scene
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
    DesignPatchIn,
    DesignVersionOut,
    DetectedRooms,
    ErrorResponse,
    GenerationJobOut,
    HardViolationOut,
    IssueOut,
    LayoutRoomOut,
    OrderDesignOut,
    PlanIssue,
    PlanJobTaken,
    RegenerateIn,
    StatusIn,
    TemplateWorkspaceIn,
    TemplateWorkspaceOut,
)
from app.services import generation, recognition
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
def take_job(job_id: uuid.UUID, staff: Staff, db: DB) -> PlanJobTaken:
    """Взять план в работу: если модели ещё нет, создаём пустую с подложкой клиента."""
    del staff
    job = db.get(RecognitionJob, job_id)
    if job is None:
        raise not_found("Задача не найдена")
    p = db.get(Project, job.project_id, with_for_update=True)
    if p is None:
        raise not_found("Проект не найден")
    db.refresh(job)
    if not recognition.is_current(db, job):
        raise not_found("Задача больше не относится к текущему плану")
    if job.status != "needs_operator":
        raise ApiError(409, "plan_job_not_ready", "Задача пока недоступна для проверки")
    a = latest_apartment(db, job.project_id)
    if a is None or (p.status == S.plan_recognizing and a.source_job_id != job.id):
        src = db.get(PlanSource, job.plan_source_id)
        meta = Meta(source="upload")
        if src and src.underlay_key:
            meta = Meta(source="upload", underlay=Underlay(key=src.underlay_key))
        a = Apartment(
            project_id=job.project_id,
            version=(a.version + 1 if a else 1),
            model=ApartmentModel(meta=meta).model_dump(mode="json", by_alias=True),
            status="draft",
            author="operator",
            source_job_id=job.id,
        )
        db.add(a)
        db.commit()
    issues = [PlanIssue(**i) for i in recognition.staff_issues(job, a)]
    return PlanJobTaken(**dict(apartment_out(a)), recognition_issues=issues)


@router.post("/plan-jobs/{job_id}/done", responses=ERR)
def job_done(job_id: uuid.UUID, staff: Staff, db: DB) -> AdminPlanJobOut:
    """План готов: возвращаем клиенту на проверку и подтверждение."""
    job = db.get(RecognitionJob, job_id)
    if job is None:
        raise not_found("Задача не найдена")
    p = db.get(Project, job.project_id, with_for_update=True)
    if p is None:
        raise not_found("Проект не найден")
    db.refresh(job)
    if not recognition.is_current(db, job):
        raise not_found("Задача больше не относится к текущему плану")
    if job.status != "needs_operator" and not (job.status == "done" and job.engine == "operator"):
        raise ApiError(409, "plan_job_not_ready", "Задача пока недоступна для проверки")
    a = latest_apartment(db, p.id)
    if a is None:
        raise ApiError(409, "no_model", "Сначала нарисуйте план")
    model = recompute(ApartmentModel.model_validate(a.model))
    if has_errors(validate(model)) or not model.rooms:
        raise ApiError(422, "plan_invalid", "На плане есть ошибки, исправьте отмеченные места")
    if job.status == "needs_operator":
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
    p = db.get(Project, project_id, with_for_update=True)
    if p is None:
        raise not_found("Проект не найден")
    if p.status == S.order_queued:
        raise ApiError(409, "order_exists", "Заказ уже создан, план менять нельзя")
    if p.status == S.plan_recognizing:
        src = _source(db, p.id)
        job = recognition.latest_job(db, src.id) if src else None
        if job is None or job.status != "needs_operator":
            raise ApiError(409, "plan_job_not_ready", "Задача пока недоступна для проверки")
    a = save_model(db, p, body.model, body.base_version, author="operator")
    job = db.get(RecognitionJob, a.source_job_id) if a.source_job_id else None
    if job is not None and job.status == "needs_operator" and recognition.is_current(db, job):
        p.status = S.plan_recognizing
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
        ws = db.get(Project, t.workspace_project_id) if t.workspace_project_id else None
        if ws is not None and ws.id != body.source_project_id:
            # шаблон обновили из другого проекта: старый черновик затёр бы новую геометрию
            _to_workspace(db, ws, t.model)
    db.commit()
    return _template_out(t)


def _to_workspace(db: DB, p: Project, model_data: dict[str, Any]) -> None:
    """Новая версия плана черновика с моделью шаблона (без подложки)."""
    prev = latest_apartment(db, p.id)
    model = ApartmentModel.model_validate(model_data)
    model.meta.underlay = None
    db.add(
        Apartment(
            project_id=p.id,
            version=prev.version + 1 if prev else 1,
            model=recompute(model).model_dump(mode="json", by_alias=True),
            status="draft",
            author="operator",
        )
    )


@router.post("/templates/{template_id}/workspace", responses=ERR)
def template_workspace(
    template_id: uuid.UUID, body: TemplateWorkspaceIn, staff: Staff, db: DB
) -> TemplateWorkspaceOut:
    """Черновик правки геометрии шаблона: архивный проект сотрудника с копией модели. Его
    правят тем же редактором, что план клиента (/admin/projects/{id}/apartment), а в шаблон
    переносят через PATCH с source_project_id. Клиенты видят правку только после этого;
    проекты, уже взявшие шаблон, не меняются: модель в них скопирована (D-058)."""
    t = db.get(ZhkTemplate, template_id, with_for_update=True)
    if t is None:
        raise not_found("Шаблон не найден")
    p = db.get(Project, t.workspace_project_id) if t.workspace_project_id else None
    if p is None:
        p = Project(
            user_id=staff.id,
            title=f"Шаблон: {t.complex_name}"[:120],
            city=t.city,
            status=S.plan_review,
            archived_at=datetime.now(UTC),  # не виден в кабинете сотрудника и в воронке
        )
        db.add(p)
        db.flush()
        t.workspace_project_id = p.id
        _to_workspace(db, p, t.model)
    elif body.reset or latest_apartment(db, p.id) is None:
        _to_workspace(db, p, t.model)
    db.commit()
    return TemplateWorkspaceOut(project_id=p.id)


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
    o = db.get(Order, order_id, with_for_update=True)
    if o is None:
        raise not_found("Заказ не найден")
    if body.status != order_status.S.cancelled:  # остальное ведут генерация и одобрение
        raise ApiError(422, "bad_status", "Вручную заказ можно только отменить")
    order_status.move(o, body.status)
    db.commit()
    return _admin_order(o, _project(db, o.project_id))


# ------------------------------------------------------------------ проект заказа (генератор)
def hard_list(d: Design) -> list[HardViolationOut]:
    """Жёсткие нарушения версии по ключам; разные тексты одного ключа склеены, чтобы сотрудник
    видел все, прежде чем отметить «решит дизайнер»."""
    acked = set(d.acknowledged or [])
    texts: dict[str, list[str]] = {}
    first: dict[str, dict[str, Any]] = {}
    for v in d.report.get("hard_violations") or []:
        key = f"{v['code']}:{v.get('room_id', '')}"
        first.setdefault(key, v)
        t = str(v.get("text", ""))
        if t and t not in texts.setdefault(key, []):
            texts[key].append(t)
    return [
        HardViolationOut(
            key=key,
            code=v["code"],
            room_id=v.get("room_id", ""),
            text="; ".join(texts.get(key, [])),
            acknowledged=key in acked,
        )
        for key, v in first.items()
    ]


def preview_titles(d: Design) -> list[str]:
    """Подписи превью по штампам листов: номера комплекта идут с пропусками (D-049)."""
    titles = [str(t) for t in d.report.get("page_titles") or []]
    n = len(d.previews or [])
    if len(titles) != n:  # отчёт до G7 или превью не сохранились: подписываем страницами
        return [f"Страница {i}" for i in range(1, n + 1)]
    return titles


def _version_out(d: Design) -> DesignVersionOut:
    base = f"/api/v1/admin/orders/{d.order_id}/design/{d.version}"
    return DesignVersionOut(
        id=d.id,
        version=d.version,
        status=d.status,  # type: ignore[arg-type]
        author=d.author,  # type: ignore[arg-type]
        report=d.report,
        # постоянные ссылки: роут каждый раз даёт свежую подписанную, проверка может идти часами
        pdf_url=f"{base}/pdf" if d.pdf_key else None,
        previews=[f"{base}/previews/{n}" for n in range(1, len(d.previews or []) + 1)],
        preview_titles=preview_titles(d),
        hard=hard_list(d),
        soft=[str(x) for x in d.report.get("soft") or []],
        designer_todo=[str(x) for x in d.report.get("designer_todo") or []],
        layouts=[LayoutRoomOut.model_validate(x) for x in d.report.get("layouts") or []],
        note=d.note or "",
        created_at=d.created_at,
    )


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
    return OrderDesignOut(
        order_id=o.id,
        order_status=o.status,  # type: ignore[arg-type]
        delivered_at=o.delivered_at,
        job=GenerationJobOut.model_validate(job, from_attributes=True) if job else None,
        design=_version_out(designs[0]) if designs else None,
        versions=len(designs),
    )


def _order(db: DB, order_id: uuid.UUID, lock: bool = False) -> Order:
    """Заказ; lock: строка под блокировкой до коммита, чтобы смена статуса не гонялась с воркером."""
    o = db.get(Order, order_id, with_for_update=lock)
    if o is None:
        raise not_found("Заказ не найден")
    return o


def _version(db: DB, o: Order, version: int) -> Design:
    d = db.scalar(select(Design).where(Design.order_id == o.id, Design.version == version))
    if d is None:
        raise not_found("Такой версии проекта нет")
    return d


STALE = timedelta(seconds=2 * generation.JOB_TIMEOUT_S)


def _running(db: DB, o: Order) -> GenerationJob | None:
    """Идущая генерация. Задача running дольше двух таймаутов (воркер убит) считается упавшей,
    чтобы «Перегенерировать» не блокировалось навсегда. Задачу в очереди не трогаем: она может
    просто ждать воркер за другими заказами."""
    job = db.scalar(
        select(GenerationJob).where(
            GenerationJob.order_id == o.id, GenerationJob.status.in_(("queued", "running"))
        )
    )
    if job is None or job.status != "running" or job.started_at is None:
        return job
    since = job.started_at
    if since.tzinfo is None:  # SQLite отдаёт время без зоны
        since = since.replace(tzinfo=UTC)
    if datetime.now(UTC) - since > STALE:
        job.status, job.error = "failed", "задача зависла: воркер не ответил за два таймаута"
        job.finished_at = datetime.now(UTC)
        if o.status == order_status.S.generating:
            order_status.move(o, order_status.S.failed)
        db.flush()
        return None
    return job


@router.get("/orders/{order_id}/design", responses=ERR)
def order_design(order_id: uuid.UUID, staff: Staff, db: DB) -> OrderDesignOut:
    """Проверка проекта: статус заказа, последняя версия, превью, отчёт проверок."""
    del staff
    return _order_design(db, _order(db, order_id))


def _redirect(key: str) -> Response:
    return Response(status_code=302, headers={"Location": storage.presign_get(key)})


@router.get("/orders/{order_id}/design/{version}/pdf", responses=ERR, status_code=302)
def design_pdf(order_id: uuid.UUID, version: int, staff: Staff, db: DB) -> Response:
    del staff
    d = _version(db, _order(db, order_id), version)
    if not d.pdf_key:
        raise not_found("PDF нет")
    return _redirect(d.pdf_key)


@router.get("/orders/{order_id}/design/{version}/previews/{n}", responses=ERR, status_code=302)
def design_preview(order_id: uuid.UUID, version: int, n: int, staff: Staff, db: DB) -> Response:
    del staff
    d = _version(db, _order(db, order_id), version)
    if not 1 <= n <= len(d.previews or []):
        raise not_found("Превью нет")
    return _redirect(d.previews[n - 1])


@router.get("/orders/{order_id}/design/{version}/scene", responses=ERR)
def design_scene(order_id: uuid.UUID, version: int, staff: Staff, db: DB) -> Scene:
    """3D-сцена версии проекта по квартире из пакета заказа (D-061)."""
    del staff
    o = _order(db, order_id)
    d = _version(db, o, version)
    s = stored_scene(o.package["apartment"]["model"], d.model, d.version)
    if s is None:
        raise not_found("В квартире заказа нет стен")
    return s


@router.patch("/orders/{order_id}/design/{version}", responses=ERR)
def patch_design(
    order_id: uuid.UUID, version: int, body: DesignPatchIn, staff: Staff, db: DB
) -> OrderDesignOut:
    """Заметка и отметки «решит дизайнер» у жёстких нарушений этой версии."""
    del staff
    o = _order(db, order_id, lock=True)  # не пишем в версию, которую параллельно одобряют
    d = _version(db, o, version)
    if d.status == "approved":
        raise ApiError(409, "design_approved", "Версия уже одобрена и выдана")
    if body.acknowledged is not None:
        keys = {h.key for h in hard_list(d)}
        unknown = sorted(set(body.acknowledged) - keys)
        if unknown:
            raise ApiError(
                422, "unknown_violation", "Таких нарушений в версии нет", {"keys": unknown}
            )
        d.acknowledged = sorted(set(body.acknowledged))
    if body.note is not None:
        d.note = body.note.strip()
    db.commit()
    return _order_design(db, o)


@router.post("/orders/{order_id}/design/{version}/approve", responses=ERR)
def approve_design(order_id: uuid.UUID, version: int, staff: Staff, db: DB) -> OrderDesignOut:
    """«Одобрить и отправить»: последняя версия без неотмеченных жёстких нарушений уходит клиенту."""
    o = _order(db, order_id, lock=True)
    d = _version(db, o, version)
    last = db.scalar(select(func.max(Design.version)).where(Design.order_id == o.id))
    if version != last:
        raise ApiError(409, "not_latest", "Одобрить можно только последнюю версию")
    if _running(db, o) is not None:
        raise ApiError(409, "generation_running", "Идёт новая генерация, дождитесь её")
    open_keys = [h.key for h in hard_list(d) if not h.acknowledged]
    if open_keys:
        raise ApiError(
            409,
            "hard_violations",
            "Есть жёсткие нарушения: исправьте или отметьте «решит дизайнер»",
            {"keys": open_keys},
        )
    order_status.move(o, order_status.S.approved)
    d.status = "approved"
    order_status.move(o, order_status.S.delivered)
    o.delivered_at = datetime.now(UTC)
    db.add(
        Event(
            user_id=staff.id,
            project_id=o.project_id,
            name="design_delivered",
            props={"order_id": str(o.id), "version": d.version},
        )
    )
    db.commit()
    return _order_design(db, o)


@router.post("/orders/{order_id}/regenerate", responses=ERR)
def regenerate(
    order_id: uuid.UUID, staff: Staff, db: DB, body: RegenerateIn | None = None
) -> OrderDesignOut:
    """Новая генерация: старые версии остаются, появится следующая. Расстановку комнат можно
    закрепить вариантом из отчёта последней версии."""
    del staff
    o = _order(db, order_id, lock=True)
    if _running(db, o) is not None:
        raise ApiError(409, "generation_running", "Генерация уже идёт")
    picks = body.layout_picks if body else {}
    if picks:
        last = db.scalar(
            select(Design).where(Design.order_id == o.id).order_by(Design.version.desc()).limit(1)
        )
        rooms = (last.report.get("layouts") or []) if last else []
        known = {r["room_id"]: {x["id"] for x in r["options"]} for r in rooms}
        if any(sig not in known.get(room, set()) for room, sig in picks.items()):
            raise ApiError(422, "unknown_layout", "Такого варианта расстановки в проекте нет")
    order_status.move(o, order_status.S.generating)
    generation.enqueue(db, o, picks)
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
