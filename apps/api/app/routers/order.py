"""Итог и заказ (SPEC 5.8): «Создать проект» собирает пакет, генерации в MVP нет."""

import logging
import uuid
from typing import Any

from fastapi import APIRouter, Response
from sqlalchemy import select

from app.core import storage
from app.core.errors import ApiError, not_found
from app.db.models import Design, Event, Order
from app.deps import DB, CurrentUser, owned_project
from app.domain import order_status
from app.domain.apartment.geometry import recompute, total_area_m2
from app.domain.apartment.model import ApartmentModel
from app.domain.brief.config import load_config
from app.domain.concepts import rank
from app.domain.project_status import ProjectStatus as S
from app.domain.sheets import sheets_for, sheets_total
from app.schemas import ConceptOut, ErrorResponse, FinishOut, OrderOut, SheetOut
from app.services import generation
from app.services.order import build_package, ready_state

log = logging.getLogger(__name__)
router = APIRouter(prefix="/projects/{project_id}", tags=["order"])
ERR: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
}
HIGHLIGHTS = ("household", "spaces", "kitchen", "style", "budget", "decisions")


def _delivered_design(db: DB, o: Order) -> Design | None:
    return db.scalar(
        select(Design)
        .where(Design.order_id == o.id, Design.status == "approved")
        .order_by(Design.version.desc())
    )


def _order_out(db: DB, o: Order) -> OrderOut:
    if o.status == order_status.S.cancelled:
        return OrderOut(id=o.id, stage="cancelled", created_at=o.created_at)
    if o.status != order_status.S.delivered:
        return OrderOut(id=o.id, stage="preparing", created_at=o.created_at)
    design = _delivered_design(db, o)
    return OrderOut(
        id=o.id,
        stage="delivered",
        created_at=o.created_at,
        delivered_at=o.delivered_at,
        # постоянная ссылка: роут проверяет владельца и даёт свежую подписанную. Заказы до
        # генератора закрыты вручную, одобренной версии у них нет (D-052)
        pdf_url=f"/api/v1/projects/{o.project_id}/order/pdf" if design and design.pdf_key else None,
    )


@router.get("/finish", responses=ERR)
def finish(project_id: uuid.UUID, user: CurrentUser, db: DB) -> FinishOut:
    p = owned_project(db, user, project_id)
    st, concept = ready_state(db, p)
    model = recompute(ApartmentModel.model_validate(st.apartment.model))
    palette = {c["id"]: c["hex"] for c in load_config()["palette"]}
    why: list[str] = next((r["why"] for r in rank([concept], st.effective, palette)), [])
    order = db.scalar(select(Order).where(Order.project_id == p.id))
    sheets = sheets_for(st.effective)
    return FinishOut(
        apartment=model,  # type: ignore[arg-type]
        total_area_m2=total_area_m2(model),
        highlights=[
            {"title": s["title"], "items": s["items"][:3]}
            for s in st.sections
            if s["id"] in HIGHLIGHTS
        ],
        concept=ConceptOut(**concept, why=why),
        sheets=[SheetOut(**s) for s in sheets],
        sheets_total=sheets_total(sheets),
        sheet_format="A3",
        order=_order_out(db, order) if order else None,
    )


@router.post("/order", responses=ERR)
def create_order(project_id: uuid.UUID, user: CurrentUser, db: DB) -> OrderOut:
    """Идемпотентно: повторное нажатие возвращает тот же заказ."""
    p = owned_project(db, user, project_id)
    order = db.scalar(select(Order).where(Order.project_id == p.id))
    if order is None:
        if p.status != S.concept_selected:
            raise ApiError(
                409, "not_ready", "Сначала пройдите все шаги: план, анкету, ТЗ и концепцию"
            )
        order = Order(project_id=p.id, package=build_package(db, p))
        db.add(order)
        p.status = S.order_queued
        db.add(Event(user_id=user.id, project_id=p.id, name="order_created", props={}))
        db.commit()
        try:
            generation.enqueue(db, order)
        except Exception:  # очередь недоступна: заказ создан, инженер перезапустит из админки
            log.exception("не удалось поставить генерацию заказа %s", order.id)
    return _order_out(db, order)


@router.get("/order", responses=ERR)
def get_order(project_id: uuid.UUID, user: CurrentUser, db: DB) -> OrderOut:
    p = owned_project(db, user, project_id)
    order = db.scalar(select(Order).where(Order.project_id == p.id))
    if order is None:
        raise not_found("Заказа ещё нет")
    return _order_out(db, order)


@router.get("/order/pdf", responses=ERR, status_code=302)
def order_pdf(project_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    """PDF выданного проекта: постоянная ссылка для кнопки, закладки и будущего письма."""
    p = owned_project(db, user, project_id)
    order = db.scalar(select(Order).where(Order.project_id == p.id))
    design = (
        _delivered_design(db, order)
        if order is not None and order.status == order_status.S.delivered
        else None
    )
    if design is None or not design.pdf_key:
        raise not_found("Проект ещё не готов")
    return Response(status_code=302, headers={"Location": storage.presign_get(design.pdf_key)})
