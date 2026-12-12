"""Задача распознавания загруженного плана (SPEC 6.2, 6.5; план R1, задача 6).

Векторный PDF ставится в очередь RQ `recognition`. Воркер распознаёт выбранную страницу
и выбирает маршрут по уверенности:
- ≥ recog_client_threshold (0,85): план сразу у клиента на проверке, задача done;
- от recog_operator_threshold (0,6): план у клиента со списком мест для проверки, на пилоте
  его ещё смотрит инженер (задача needs_operator);
- ниже или ошибка: план у инженера, черновик распознавания ему в помощь, клиенту не виден.
Если клиент успел сам выбрать или нарисовать план, результат отбрасывается (superseded).
"""

import logging
import time
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import storage
from app.core.config import get_settings
from app.db.base import session_scope
from app.db.models import Apartment, Event, PlanSource, Project, RecognitionJob
from app.domain.project_status import ProjectStatus as S
from app.recognition.pipeline import recognize_pdf
from app.services.projects import latest_apartment

log = logging.getLogger(__name__)
QUEUE = "recognition"
JOB_TIMEOUT_S = 120
AUTHOR = "recognition"


def enqueue(db: Session, job: RecognitionJob) -> None:
    """Ставит распознавание в очередь. Коммитит сессию: воркер должен увидеть задачу.
    Без Redis и без инлайн-режима план сразу уходит инженеру, как на этапе R0."""
    db.commit()
    s = get_settings()
    if s.redis_url:
        from redis import Redis
        from rq import Queue

        Queue(QUEUE, connection=Redis.from_url(s.redis_url)).enqueue(
            "app.services.recognition.run", str(job.id), job_timeout=JOB_TIMEOUT_S
        )
    elif s.recognition_inline:
        run(str(job.id))
        db.expire_all()
    else:
        job.status, job.issues = "needs_operator", [{"code": "no_queue"}]
        db.commit()


def _superseded(db: Session, job: RecognitionJob) -> bool:
    """Клиент сам выбрал или нарисовал план после загрузки: его правка важнее."""
    a = latest_apartment(db, job.project_id)
    return a is not None and a.source_job_id != job.id and a.created_at > job.created_at


def run(job_id: str) -> None:
    """Выполняет задачу. Исключения наружу не идут: задача уходит инженеру."""
    jid = uuid.UUID(job_id)
    t0 = time.monotonic()
    try:
        with session_scope() as db:
            job = db.get(RecognitionJob, jid)
            if job is None or job.status != "queued":
                log.warning("recognition: задача %s пропущена", jid)
                return
            job.status = "running"
            src = db.get(PlanSource, job.plan_source_id)
            key, page = (src.file_key, src.chosen_page or 0) if src else (None, 0)
        if key is None:
            raise RuntimeError("нет файла плана")
        result = recognize_pdf(storage.get_bytes(key), page)
        with session_scope() as db:
            job = db.get(RecognitionJob, jid)
            assert job is not None
            p = db.get(Project, job.project_id, with_for_update=True)
            assert p is not None
            s = get_settings()
            job.confidence = result.confidence
            job.issues = result.issues
            job.duration_ms = int((time.monotonic() - t0) * 1000)
            if _superseded(db, job):
                job.status = "done"
                job.issues = [
                    *result.issues,
                    {"code": "superseded", "element_id": None, "text": ""},
                ]
                return
            if result.model is not None:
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
            if conf >= s.recog_operator_threshold and p.status == S.plan_recognizing:
                p.status = S.plan_review
            db.add(
                Event(
                    user_id=p.user_id,
                    project_id=p.id,
                    name="plan_recognized",
                    props={"confidence": round(conf, 3), "engine": "vector"},
                )
            )
    except Exception as e:
        log.exception("recognition %s failed", job_id)
        with session_scope() as db:
            job = db.get(RecognitionJob, jid)
            if job is not None:
                job.status, job.error = "needs_operator", str(e)[:500]
                job.duration_ms = int((time.monotonic() - t0) * 1000)


def job_issues(db: Session, project_id: uuid.UUID) -> list[dict]:
    """Места для проверки из последнего распознавания, если план клиента от него."""
    job = db.scalar(
        select(RecognitionJob)
        .where(RecognitionJob.project_id == project_id)
        .order_by(RecognitionJob.created_at.desc())
        .limit(1)
    )
    a = latest_apartment(db, project_id)
    if job is None or a is None or a.source_job_id != job.id or a.author != AUTHOR:
        return []
    return [i for i in job.issues or [] if i.get("text")]
