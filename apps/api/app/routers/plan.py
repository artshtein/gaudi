"""Шаг «План» (SPEC 5.3): загрузка, шаблон ЖК, ручное рисование, заявка на обмер."""

import logging
import time
import uuid
from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from app.core import storage
from app.core.config import get_settings
from app.core.errors import ApiError, not_found
from app.db.models import (
    Apartment,
    Event,
    MeasurerRequest,
    PlanSource,
    Project,
    RecognitionJob,
    ZhkTemplate,
)
from app.deps import DB, CurrentUser, owned_project
from app.domain import files
from app.domain.apartment.model import ApartmentModel, Meta, Underlay
from app.domain.project_status import ProjectStatus as S
from app.recognition.extract import is_vector
from app.recognition.pages import suggest_page
from app.schemas import (
    CommitIn,
    ErrorResponse,
    FromTemplateIn,
    ManualIn,
    MeasurerIn,
    PageIn,
    PlanIssue,
    PlanOut,
    PlanPage,
    TemplateOut,
    UploadUrlIn,
    UploadUrlOut,
)
from app.services import recognition
from app.services.projects import ensure_not_ordered, latest_apartment, latest_source, plan_reopened

router = APIRouter(tags=["plan"])
log = logging.getLogger(__name__)
ERR: dict[int | str, dict[str, Any]] = {
    400: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
}
JOB_MESSAGES = {
    "queued": "Ставим план в очередь",
    "running": "Распознаём план",
    "needs_operator": "План сложный, его проверит инженер. Обычно до 2 часов в рабочее время. "
    "Пока можно заполнить анкету",
    "failed": "Не получилось разобрать файл. Попробуйте другой или нарисуйте план сами",
    "done": "План готов, проверьте его",
    "review": "План готов. Проверьте отмеченные места, его ещё посмотрит инженер",
}


def _new_apartment(
    db: DB,
    project: Project,
    model: ApartmentModel,
    author: str = "system",
    job_id: uuid.UUID | None = None,
) -> Apartment:
    prev = latest_apartment(db, project.id)
    a = Apartment(
        project_id=project.id,
        version=(prev.version + 1 if prev else 1),
        model=model.model_dump(mode="json", by_alias=True),
        status="draft",
        author=author,
        source_job_id=job_id,
    )
    db.add(a)
    plan_reopened(project)
    return a


@router.post("/projects/{project_id}/plan/upload-url", response_model=UploadUrlOut, responses=ERR)
def upload_url(project_id: uuid.UUID, body: UploadUrlIn, user: CurrentUser, db: DB) -> UploadUrlOut:
    p = owned_project(db, user, project_id)
    ensure_not_ordered(p)
    s = get_settings()
    if body.content_type not in files.ALLOWED:
        raise ApiError(400, "file_type", "Подойдёт PDF, JPG, PNG, WEBP или HEIC")
    if body.size > s.upload_max_bytes:
        raise ApiError(400, "file_size", "Файл больше 25 МБ. Сожмите PDF или загрузите фото плана")
    key = f"plans/{p.id}/{uuid.uuid4().hex}"
    post = storage.presign_upload(key, body.content_type, s.upload_max_bytes)
    return UploadUrlOut(url=post["url"], fields=post["fields"], file_key=key)


def _prepare_upload(db: DB, p: Project, key: str, page: int | None) -> PlanSource:
    data = storage.get_bytes(key)
    mime = files.sniff(data)
    if mime is None or mime not in files.ALLOWED:
        raise ApiError(
            400, "file_type", "Это не похоже на план: подойдёт PDF, JPG, PNG, WEBP или HEIC"
        )
    src = PlanSource(project_id=p.id, kind="upload", file_key=key, mime=mime)
    try:
        if mime == "application/pdf":
            pages = files.pdf_page_count(data)
            src.pages = pages
            keys = []
            for i in range(min(pages, 20)):
                k = f"{key}-p{i}.png"
                storage.put_bytes(k, files.pdf_render(data, i, files.THUMB_PX), "image/png")
                keys.append(k)
            src.page_keys = keys
            if page is None and len(keys) > 1:
                src.suggested_page = suggest_page(data, len(keys))
            if page is not None and page >= len(keys):
                raise ApiError(400, "page", "Такой страницы нет")
            if page is not None or pages == 1:
                _set_pdf_page(src, data, page or 0)
        else:
            uk = f"{key}-underlay.png"
            data = files.open_heic(data)
            storage.put_bytes(uk, files.image_to_png(data, files.UNDERLAY_PX), "image/png")
            # исходник заменяем копией без EXIF: в нём координаты квартиры
            clean, src.mime = files.without_metadata(data)
            storage.put_bytes(key, clean, src.mime)
            src.underlay_key = uk
            src.pages = 1
            src.chosen_page = 0
    except ApiError:
        raise
    except Exception as e:  # битый файл
        log.warning("plan file broken: %s", e)
        raise ApiError(400, "file_broken", "Файл не открывается. Попробуйте другой") from e
    return src


def _set_pdf_page(src: PlanSource, data: bytes, page: int) -> None:
    uk = f"{src.file_key}-underlay{page}.png"
    storage.put_bytes(uk, files.pdf_render(data, page, files.UNDERLAY_PX), "image/png")
    src.chosen_page, src.underlay_key = page, uk


def _start_job(db: DB, src: PlanSource, started: float) -> None:
    """Векторный PDF распознаётся R1. Картинка и PDF без векторов распознаются растром
    (R2.0) по подложке: она уже повёрнута по EXIF и уменьшена, координаты черновика
    совпадают с ней. Растровый черновик всегда у инженера (D-074 п. 3)."""
    vector = src.mime == "application/pdf" and _is_vector(src)
    raster = not vector and get_settings().recognition_raster and src.underlay_key is not None
    engine = "vector" if vector else "raster" if raster else "none"
    job = RecognitionJob(
        plan_source_id=src.id,
        project_id=src.project_id,
        status="queued" if engine != "none" else "needs_operator",
        engine=engine,
        issues=[] if engine != "none" else [{"code": "no_auto_recognition"}],
        duration_ms=None if engine != "none" else int((time.monotonic() - started) * 1000),
    )
    db.add(job)
    if engine != "none":
        recognition.enqueue(db, job)


@router.post("/projects/{project_id}/plan/commit", response_model=PlanOut, responses=ERR)
def commit_upload(project_id: uuid.UUID, body: CommitIn, user: CurrentUser, db: DB) -> PlanOut:
    """Файл загружен в S3: готовим подложку и ставим план в очередь.

    Векторный PDF распознаётся автоматически (R1, SPEC 6.3). Растр, фото и PDF без векторов
    распознаются черновиком (R2.0) и уходят инженеру.
    """
    p = owned_project(db, user, project_id, lock=True)
    ensure_not_ordered(p)
    if not body.file_key.startswith(f"plans/{p.id}/"):
        raise not_found("Файл не найден")
    previous = latest_source(db, p.id)
    if previous and previous.file_key == body.file_key:
        return _plan_out(db, p)
    size = storage.head_size(body.file_key)
    if size is None:
        raise ApiError(400, "file_missing", "Файл не загрузился. Попробуйте ещё раз")
    t0 = time.monotonic()
    src = _prepare_upload(db, p, body.file_key, body.page)
    src.area_m2, src.balcony_m2 = body.area_m2, body.balcony_m2
    recognition.supersede_open_jobs(db, p.id)
    db.add(src)
    db.flush()
    p.status = S.plan_recognizing
    db.add(
        Event(
            user_id=user.id,
            project_id=p.id,
            name="plan_uploaded",
            props={"mime": src.mime, "pages": src.pages},
        )
    )
    if src.chosen_page is not None:
        _start_job(db, src, t0)
    db.commit()
    db.refresh(p)
    return _plan_out(db, p)


def _is_vector(src: PlanSource) -> bool:
    try:
        return is_vector(storage.get_bytes(src.file_key or ""), src.chosen_page or 0)
    except Exception:  # битая страница: пусть смотрит инженер
        log.warning("is_vector failed", exc_info=True)
        return False


@router.post("/projects/{project_id}/plan/page", response_model=PlanOut, responses=ERR)
def choose_page(project_id: uuid.UUID, body: PageIn, user: CurrentUser, db: DB) -> PlanOut:
    p = owned_project(db, user, project_id, lock=True)
    ensure_not_ordered(p)
    src = latest_source(db, p.id)
    if body.source_id is not None and (src is None or src.id != body.source_id):
        raise ApiError(409, "plan_changed", "План изменился. Откройте свежую версию")
    if src is None or src.mime != "application/pdf" or not src.file_key:
        raise ApiError(400, "not_pdf", "Страницу можно выбрать только в PDF")
    if body.page >= len(src.page_keys):
        raise ApiError(400, "page", "Такой страницы нет")
    if src.chosen_page is not None:
        if src.chosen_page != body.page:
            raise ApiError(409, "page_confirmed", "Страница уже выбрана. Загрузите файл заново")
        return _plan_out(db, p)
    t0 = time.monotonic()
    _set_pdf_page(src, storage.get_bytes(src.file_key), body.page)
    _start_job(db, src, t0)
    db.commit()
    db.refresh(p)
    return _plan_out(db, p)


def _plan_out(db: DB, p: Project) -> PlanOut:
    src = latest_source(db, p.id)
    job = recognition.latest_job(db, src.id) if src else None
    measurer = db.scalar(select(MeasurerRequest.id).where(MeasurerRequest.project_id == p.id))
    apt = latest_apartment(db, p.id)
    show_apartment = apt is not None and p.status != S.plan_recognizing
    message = JOB_MESSAGES.get(job.status) if job else None
    if job is not None and job.status == "needs_operator" and show_apartment:
        message = JOB_MESSAGES["review"]
    return PlanOut(
        source_id=src.id if src else None,
        kind=src.kind if src else None,
        pages=[
            PlanPage(index=i, url=storage.presign_get(k)) for i, k in enumerate(src.page_keys or [])
        ]
        if src
        else [],
        chosen_page=src.chosen_page if src else None,
        suggested_page=src.suggested_page if src else None,
        job_status=job.status if job else None,
        job_stage=job.stage if job and job.status == "running" else None,
        job_message=message,
        underlay_url=storage.presign_get(src.underlay_key) if src and src.underlay_key else None,
        # пока план у инженера, клиенту его не показываем: он увидит готовый после «Готово».
        # Черновик распознавания с низкой уверенностью тоже у инженера
        has_apartment=show_apartment,
        draft_ready=not show_apartment and recognition.open_draft(job, apt) is not None,
        issues=[PlanIssue(**i) for i in recognition.job_issues(job, apt)] if show_apartment else [],
        measurer_request=measurer is not None,
        # план уже у клиента: пересъёмка не нужна, он правит найденное
        retake=[] if show_apartment else [PlanIssue(**i) for i in recognition.retake_issues(job)],
    )


@router.get("/projects/{project_id}/plan", response_model=PlanOut, responses=ERR)
def get_plan(project_id: uuid.UUID, user: CurrentUser, db: DB) -> PlanOut:
    return _plan_out(db, owned_project(db, user, project_id))


@router.post("/projects/{project_id}/plan/from-template", response_model=PlanOut, responses=ERR)
def from_template(
    project_id: uuid.UUID, body: FromTemplateIn, user: CurrentUser, db: DB
) -> PlanOut:
    p = owned_project(db, user, project_id, lock=True)
    ensure_not_ordered(p)
    t = db.get(ZhkTemplate, body.template_id)
    if t is None or not t.published:
        raise not_found("Планировка не найдена")
    model = ApartmentModel.model_validate(t.model)
    model.meta.source = "template"
    model.meta.template_id = str(t.id)
    recognition.supersede_open_jobs(db, p.id)
    db.add(PlanSource(project_id=p.id, kind="template", template_id=t.id))
    _new_apartment(db, p, model)
    db.commit()
    return _plan_out(db, p)


@router.post("/projects/{project_id}/plan/manual", response_model=PlanOut, responses=ERR)
def manual(project_id: uuid.UUID, body: ManualIn, user: CurrentUser, db: DB) -> PlanOut:
    p = owned_project(db, user, project_id, lock=True)
    ensure_not_ordered(p)
    meta = Meta(source="manual")
    src = latest_source(db, p.id)
    if body.use_underlay and src and src.underlay_key:
        meta = Meta(source="upload", underlay=Underlay(key=src.underlay_key))
    else:
        db.add(PlanSource(project_id=p.id, kind="manual"))
    recognition.supersede_open_jobs(db, p.id)
    _new_apartment(db, p, ApartmentModel(meta=meta), author="client")
    db.commit()
    return _plan_out(db, p)


@router.post("/projects/{project_id}/plan/draft", response_model=PlanOut, responses=ERR)
def open_draft(project_id: uuid.UUID, user: CurrentUser, db: DB) -> PlanOut:
    """Клиент не ждёт инженера и правит черновик распознавания сам (D-101).

    Задача остаётся в очереди. Версия новая: инженер, который уже открыл черновик,
    при сохранении получит конфликт, а не затрёт правки клиента."""
    p = owned_project(db, user, project_id, lock=True)
    ensure_not_ordered(p)
    if p.status == S.plan_recognizing:
        src = latest_source(db, p.id)
        job = recognition.latest_job(db, src.id) if src else None
        draft = recognition.open_draft(job, latest_apartment(db, p.id))
        if draft is None:
            raise ApiError(409, "no_draft", "Черновика пока нет. План проверит инженер")
        model = ApartmentModel.model_validate(draft.model)
        _new_apartment(db, p, model, recognition.AUTHOR, draft.source_job_id)
        db.add(Event(user_id=user.id, project_id=p.id, name="plan_draft_opened", props={}))
        db.commit()
    elif latest_apartment(db, p.id) is None:
        raise ApiError(409, "no_draft", "Черновика пока нет. Сначала загрузите план")
    return _plan_out(db, p)


@router.post(
    "/projects/{project_id}/measurer-request",
    status_code=201,
    response_model=PlanOut,
    responses=ERR,
)
def measurer_request(project_id: uuid.UUID, body: MeasurerIn, user: CurrentUser, db: DB) -> PlanOut:
    p = owned_project(db, user, project_id, lock=True)
    ensure_not_ordered(p)
    db.add(
        MeasurerRequest(
            project_id=p.id,
            user_id=user.id,
            phone=body.phone.strip(),
            address=body.address.strip(),
            preferred_time=body.preferred_time,
            comment=body.comment,
        )
    )
    if p.status in (S.draft, S.plan_pending):
        db.add(PlanSource(project_id=p.id, kind="measurer_request"))
    if p.status == S.draft:
        p.status = S.plan_pending
    db.commit()
    return _plan_out(db, p)


@router.get("/templates", response_model=list[TemplateOut])
def list_templates(
    user: CurrentUser,
    db: DB,
    city: str | None = None,
    q: str | None = None,
    rooms: int | None = None,
    area_min: float | None = None,
    area_max: float | None = None,
) -> list[ZhkTemplate]:
    del user
    stmt = select(ZhkTemplate).where(ZhkTemplate.published.is_(True))
    if city:
        stmt = stmt.where(ZhkTemplate.city == city)
    if rooms is not None:
        stmt = stmt.where(
            ZhkTemplate.rooms_count == rooms if rooms < 4 else ZhkTemplate.rooms_count >= 4
        )
    if area_min is not None:
        stmt = stmt.where(ZhkTemplate.area_m2 >= area_min)
    if area_max is not None:
        stmt = stmt.where(ZhkTemplate.area_m2 <= area_max)
    rows = list(db.scalars(stmt.order_by(ZhkTemplate.rooms_count, ZhkTemplate.area_m2).limit(100)))
    if q:
        ql = q.lower()
        rows = [
            r for r in rows if ql in f"{r.developer} {r.complex_name} {r.building or ''}".lower()
        ]
    return rows


@router.get("/templates/{template_id}", response_model=TemplateOut, responses=ERR)
def get_template(template_id: uuid.UUID, user: CurrentUser, db: DB) -> ZhkTemplate:
    del user
    t = db.get(ZhkTemplate, template_id)
    if t is None or not t.published:
        raise not_found("Планировка не найдена")
    return t
