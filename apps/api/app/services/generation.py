"""Задача генерации проекта по заказу (docs/GENERATOR.md 7): очередь RQ, запись Design, PDF в S3."""

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import storage
from app.core.config import get_settings
from app.db.base import session_scope
from app.db.models import Design, GenerationJob, Order
from app.domain import order_status
from app.generator.pipeline import generate
from app.llm.client import LlmClient
from app.llm.store import DbStore

log = logging.getLogger(__name__)
QUEUE = "generation"
JOB_TIMEOUT_S = 600
PREVIEW_DPI = 150


def enqueue(db: Session, order: Order, layout_picks: dict[str, str] | None = None) -> GenerationJob:
    """Ставит генерацию в очередь. Коммитит сессию: воркер должен увидеть задачу."""
    job = GenerationJob(order_id=order.id, layout_picks=layout_picks or None)
    db.add(job)
    db.commit()
    s = get_settings()
    if s.redis_url:
        from redis import Redis
        from rq import Queue

        Queue(QUEUE, connection=Redis.from_url(s.redis_url)).enqueue(
            "app.services.generation.run", str(job.id), job_timeout=JOB_TIMEOUT_S
        )
    elif s.generation_inline:
        run(str(job.id))
        db.refresh(job)
    return job


def pdf_key(order_id: uuid.UUID, version: int) -> str:
    return f"designs/{order_id}/v{version}.pdf"


def save_previews(order_id: uuid.UUID, version: int, pdf: bytes) -> list[str]:
    """PNG каждого листа для админки (docs/GENERATOR.md 2): designs/{order}/v{n}/pNN.png."""
    import pymupdf

    keys = []
    with pymupdf.open("pdf", pdf) as doc:
        for i, page in enumerate(doc, start=1):
            key = f"designs/{order_id}/v{version}/p{i:02d}.png"
            storage.put_bytes(key, page.get_pixmap(dpi=PREVIEW_DPI).tobytes("png"), "image/png")
            keys.append(key)
    return keys


def _fail(jid: uuid.UUID, error: str) -> None:
    """Задача failed с текстом; заказ, который генерировался, в failed."""
    with session_scope() as db:
        job = db.get(GenerationJob, jid)
        if job is None:
            return
        job.status, job.error, job.finished_at = "failed", error[:2000], datetime.now(UTC)
        order = db.get(Order, job.order_id, with_for_update=True)
        if order is not None and order.status == order_status.S.generating:
            order_status.move(order, order_status.S.failed)


def _start(jid: uuid.UUID) -> bool:
    """Задача running, заказ generating. False, если генерировать нельзя (задача уже failed)."""
    with session_scope() as db:
        job = db.get(GenerationJob, jid)
        if job is None:
            log.warning("generation: нет задачи %s", jid)
            return False
        if job.status != "queued":  # закрыта как зависшая или уже выполнялась: второй раз не идём
            log.warning("generation: задача %s в статусе %s, пропускаю", jid, job.status)
            return False
        job.status, job.started_at, job.error = "running", datetime.now(UTC), None
        order = db.get(Order, job.order_id, with_for_update=True)  # отмена ждёт, а не теряется
        if order is None:
            job.status, job.error, job.finished_at = "failed", "заказ удалён", datetime.now(UTC)
            return False
        try:
            cur = order_status.OrderStatus(order.status)
        except ValueError:
            cur = None
        if cur is None or order_status.S.generating not in order_status.NEXT[cur]:
            label = order_status.LABELS[cur].lower() if cur else order.status
            job.status, job.error = "failed", f"заказ «{label}», генерация не запускается"
            job.finished_at = datetime.now(UTC)
            return False
        order_status.move(order, order_status.S.generating)
    return True


def run(job_id: str) -> None:
    """Выполняет задачу. Любая ошибка: job failed с текстом, исключение наружу не идёт."""
    jid = uuid.UUID(job_id)
    try:
        if not _start(jid):
            return
        with session_scope() as db:
            job = db.get(GenerationJob, jid)
            assert job is not None
            order = db.get(Order, job.order_id)
            if order is None:
                raise RuntimeError("заказ удалён")
            llm = LlmClient(store=DbStore(db))
            package = {**order.package, "layout_picks": job.layout_picks or {}}
            result = generate(package, llm, order_id=str(order.id))
            last = db.scalar(select(func.max(Design.version)).where(Design.order_id == order.id))
            version = (last or 0) + 1
            key = pdf_key(order.id, version)
            storage.put_bytes(key, result.pdf, "application/pdf")
            report = dict(result.report)
            try:
                previews = save_previews(order.id, version, result.pdf)
            except Exception as e:  # без превью проект всё равно есть: PDF открывается в админке
                log.exception("generation %s: превью не сохранились", job_id)
                previews = []
                report["soft"] = [*report.get("soft", []), f"Превью листов не сохранились: {e}"]
            design = Design(
                order_id=order.id,
                version=version,
                model=result.design.model_dump(mode="json"),
                pdf_key=key,
                previews=previews,
                report=report,
            )
            db.add(design)
            db.flush()
            job.status, job.design_id = "done", design.id
            job.llm_tokens, job.finished_at = llm.used_tokens, datetime.now(UTC)
            # генерация шла минутами: статус перечитываем под блокировкой, отмену не затираем
            db.refresh(order, with_for_update=True)
            if order.status == order_status.S.generating:
                order_status.move(order, order_status.S.review)
    except Exception as e:
        log.exception("generation %s упала", job_id)
        _fail(jid, f"{type(e).__name__}: {e}")
