"""Задача распознавания загруженного плана (SPEC 6.2, 6.5; план R1, задача 6).

Векторный PDF и растр (картинка, PDF без векторов, R2.0) ставятся в очередь RQ
`recognition`. Воркер распознаёт выбранную страницу (растр по подложке) и выбирает маршрут
по уверенности, у растра она не выше 0,5 (D-074):
- ≥ recog_client_threshold (0,85): план сразу у клиента на проверке, задача done;
- от recog_operator_threshold (0,6): план у клиента со списком мест для проверки, на пилоте
  его ещё смотрит инженер (задача needs_operator);
- ниже или ошибка: план у инженера. Черновик клиент видит, только если сам его откроет
  (D-101), тогда дальше всё как в среднем случае.
Если клиент успел сам выбрать или нарисовать план, результат отбрасывается (superseded).
"""

import io
import logging
import time
import uuid

from PIL import Image, ImageOps
from redis import Redis
from redis.exceptions import RedisError
from rq import Queue
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core import storage
from app.core.config import get_settings
from app.db.base import session_scope
from app.db.models import Apartment, Event, PlanSource, Project, RecognitionJob
from app.domain.apartment.model import Point, Underlay
from app.domain.project_status import ProjectStatus as S
from app.recognition.confidence import NOT_A_PLAN
from app.recognition.photo import CODES as PHOTO_CODES
from app.recognition.photo import photo_issues
from app.recognition.pipeline import OnStep, Result, recognize_image, recognize_pdf
from app.recognition.raster import rotate
from app.recognition.rectify import rectify
from app.services.projects import latest_apartment, latest_source

log = logging.getLogger(__name__)
QUEUE = "recognition"
JOB_TIMEOUT_S = 120
AUTHOR = "recognition"
RETAKE = PHOTO_CODES | {NOT_A_PLAN["code"]}
FIRST_STAGE = "scale"
# законченный шаг пайплайна: какой этап видит клиент дальше (SPEC 5.3)
NEXT_STAGE = {"scale": "walls", "oblique": "openings", "openings": "rooms"}


def enqueue(db: Session, job: RecognitionJob) -> None:
    """Ставит распознавание в очередь. Коммитит сессию: воркер должен увидеть задачу.
    Без Redis и без инлайн-режима план сразу уходит инженеру, как на этапе R0."""
    db.commit()
    s = get_settings()
    if s.redis_url:
        try:
            redis = Redis.from_url(s.redis_url, socket_connect_timeout=1, socket_timeout=1)
            Queue(QUEUE, connection=redis).enqueue(
                "app.services.recognition.run",
                str(job.id),
                job_id=str(job.id),
                job_timeout=JOB_TIMEOUT_S,
            )
        except (RedisError, OSError):
            log.warning("recognition: очередь недоступна", exc_info=True)
            _queue_fallback(db, job, "queue_unavailable")
    elif s.recognition_inline:
        run(str(job.id))
        db.expire_all()
    else:
        _queue_fallback(db, job, "no_queue")


def _queue_fallback(db: Session, job: RecognitionJob, reason: str) -> None:
    db.get(Project, job.project_id, with_for_update=True)
    db.refresh(job)
    if job.status == "queued":
        job.status, job.issues = "needs_operator", [{"code": reason}]
    db.commit()


def latest_job(db: Session, source_id: uuid.UUID) -> RecognitionJob | None:
    return db.scalar(
        select(RecognitionJob)
        .where(RecognitionJob.plan_source_id == source_id)
        .order_by(RecognitionJob.created_at.desc(), RecognitionJob.id.desc())
        .limit(1)
    )


def is_current(db: Session, job: RecognitionJob) -> bool:
    src = latest_source(db, job.project_id)
    return (
        src is not None
        and src.id == job.plan_source_id
        and latest_job(db, src.id) == job
        and not any(i.get("code") == "superseded" for i in job.issues or [])
    )


def supersede_open_jobs(db: Session, project_id: uuid.UUID) -> None:
    """Вызывается под блокировкой проекта при смене плана."""
    jobs = db.scalars(
        select(RecognitionJob).where(
            RecognitionJob.project_id == project_id,
            RecognitionJob.status.in_(("queued", "running", "needs_operator")),
        )
    )
    for job in jobs:
        job.status = "done"
        job.issues = [*(job.issues or []), {"code": "superseded"}]


def _active_job(db: Session, jid: uuid.UUID) -> tuple[RecognitionJob, Project] | None:
    job = db.get(RecognitionJob, jid)
    if job is None:
        return None
    p = db.get(Project, job.project_id, with_for_update=True)
    if p is None or p.archived_at is not None or p.status != S.plan_recognizing:
        return None
    db.refresh(job)
    return (job, p) if is_current(db, job) else None


def run(job_id: str) -> None:
    """Выполняет задачу. Исключения наружу не идут: задача уходит инженеру."""
    jid = uuid.UUID(job_id)
    t0 = time.monotonic()
    try:
        with session_scope() as db:
            active = _active_job(db, jid)
            if active is None or active[0].status != "queued":
                return
            job, _ = active
            job.status, job.stage = "running", FIRST_STAGE
            src = db.get(PlanSource, job.plan_source_id)
            if src is None or src.file_key is None or src.chosen_page is None:
                raise RuntimeError("нет выбранной страницы плана")
            key, page, underlay = src.file_key, src.chosen_page, src.underlay_key
            engine, photo = job.engine, src.mime != "application/pdf"
            area = src.area_m2
            total = area + (src.balcony_m2 or 0) if area else None
        result, underlay = _recognize(engine, key, page, underlay, photo, _stage_writer(jid), total)
        with session_scope() as db:
            active = _active_job(db, jid)
            if active is None or active[0].status != "running":
                return
            job, p = active
            s = get_settings()
            job.confidence = result.confidence
            job.issues = result.issues
            job.timings = result.timings
            job.duration_ms = int((time.monotonic() - t0) * 1000)
            src = db.get(PlanSource, job.plan_source_id)
            if src and underlay:  # выпрямленную: инженер и ручная обводка работают по ней же
                src.underlay_key = underlay
            if result.model is not None:
                if result.model.meta.declared_area_m2 is None:
                    result.model.meta.declared_area_m2 = area
                if underlay and result.underlay_frame:
                    width, x, y = result.underlay_frame
                    result.model.meta.underlay = Underlay(
                        key=underlay, width_mm=width, offset=Point(x=x, y=y)
                    )
                prev = latest_apartment(db, p.id)
                db.add(
                    Apartment(
                        project_id=p.id,
                        version=(prev.version + 1 if prev else 1),
                        model=result.model.model_dump(mode="json", by_alias=True),
                        status="draft",
                        author=AUTHOR,
                        source_job_id=job.id,
                    )
                )
            conf = result.confidence if result.model is not None else 0.0
            if conf >= s.recog_client_threshold:
                job.status = "done"
            else:
                job.status = "needs_operator"
            if conf >= s.recog_operator_threshold:
                p.status = S.plan_review
            db.add(
                Event(
                    user_id=p.user_id,
                    project_id=p.id,
                    name="recognition_done",
                    props={
                        "confidence": round(conf, 3),
                        "engine": engine,
                        "duration_ms": job.duration_ms,
                    },
                )
            )
            log.info(
                "recognition %s: %s, %d ms, confidence %.2f, %s",
                job_id,
                engine,
                job.duration_ms,
                conf,
                [i.get("code") for i in result.issues],
            )
    except Exception as e:
        log.exception("recognition %s failed", job_id)
        with session_scope() as db:
            active = _active_job(db, jid)
            if active is not None and active[0].status in ("queued", "running"):
                job, _ = active
                job.status, job.error = "needs_operator", str(e)[:500]
                job.duration_ms = int((time.monotonic() - t0) * 1000)


def _stage_writer(jid: uuid.UUID) -> OnStep:
    """Пишет этап отдельной короткой транзакцией: клиент опрашивает план каждые 2 секунды.
    Не записалось, не беда: распознавание важнее."""

    def write(step: str) -> None:
        stage = NEXT_STAGE.get(step)
        if stage is None:
            return
        try:
            with session_scope() as db:
                db.execute(
                    update(RecognitionJob)
                    .where(RecognitionJob.id == jid, RecognitionJob.status == "running")
                    .values(stage=stage)
                )
        except SQLAlchemyError:
            log.warning("recognition %s: этап не записан", jid, exc_info=True)

    return write


def _recognize(
    engine: str,
    key: str,
    page: int,
    underlay: str | None,
    photo: bool,
    on_step: OnStep,
    area_m2: float | None = None,
) -> tuple[Result, str | None]:
    """Результат и ключ подложки для модели. Растр распознаётся по подложке; если его
    выпрямили, подложка поворачивается на тот же угол и сохраняется рядом, иначе стены
    разойдутся с ней (ревью задачи 2 R2.0)."""
    if engine != "raster":
        return recognize_pdf(storage.get_bytes(key), page, on_step), underlay
    if underlay is None:
        raise RuntimeError("нет подложки для растра")
    data = storage.get_bytes(underlay)
    issues: list[dict] = []
    if photo:
        if flat := _flat(data):
            data, underlay = flat, f"{underlay.removesuffix('.png')}-flat.png"
            storage.put_bytes(underlay, data, "image/png")
        issues = _photo_issues(data)
    result = recognize_image(data, on_step=on_step, area_m2=area_m2)
    result.issues = [*issues, *result.issues]
    if result.model is None or not result.deskew_deg:
        return result, underlay
    img = rotate(Image.open(io.BytesIO(data)).convert("RGB"), result.deskew_deg)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    turned = f"{underlay.removesuffix('.png')}-deskew.png"
    storage.put_bytes(turned, buf.getvalue(), "image/png")
    return result, turned


def _flat(data: bytes) -> bytes | None:
    """Снимок под углом, приведённый к виду сверху; None, если выравнивать нечего."""
    try:
        img = rectify(ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB"))
    except Exception:  # распознаём снимок как есть
        log.warning("rectify failed", exc_info=True)
        return None
    if img is None:
        return None
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def _photo_issues(data: bytes) -> list[dict]:
    try:
        return photo_issues(Image.open(io.BytesIO(data)))
    except Exception:  # подсказка клиенту не должна ронять распознавание
        log.warning("photo_issues failed", exc_info=True)
        return []


def retake_issues(job: RecognitionJob | None) -> list[dict]:
    """Почему клиенту лучше прислать другой снимок."""
    return [i for i in (job.issues or []) if i.get("code") in RETAKE] if job else []


def job_issues(job: RecognitionJob | None, a: Apartment | None) -> list[dict]:
    """Места для проверки, если видимая модель получена из этой задачи."""
    if a is None or a.author != AUTHOR:
        return []
    return staff_issues(job, a)


def open_draft(job: RecognitionJob | None, a: Apartment | None) -> Apartment | None:
    """Черновик, который клиент может поправить сам: стены нашлись, инженер его ещё не менял."""
    if job is None or a is None or job.status != "needs_operator":
        return None
    if a.author != AUTHOR or a.source_job_id != job.id or not a.model.get("walls"):
        return None
    return a


def staff_issues(job: RecognitionJob | None, a: Apartment) -> list[dict]:
    """То же для инженера: замечания остаются и после его сохранения."""
    if job is None or a.source_job_id != job.id:
        return []
    return [i for i in job.issues or [] if i.get("text")]
