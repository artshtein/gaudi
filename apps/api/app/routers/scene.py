"""3D-сцена квартиры клиенту (D-061): стены и пол, мебель только из выданного проекта."""

import uuid
from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from app.core.errors import not_found
from app.db.models import Order
from app.deps import DB, CurrentUser, owned_project
from app.domain import order_status
from app.domain.project_status import ProjectStatus as S
from app.routers.order import _delivered_design
from app.scene.build import stored_scene
from app.scene.model import Scene
from app.schemas import ErrorResponse
from app.services.projects import latest_apartment

router = APIRouter(prefix="/projects/{project_id}", tags=["scene"])
ERR: dict[int | str, dict[str, Any]] = {404: {"model": ErrorResponse}}
NO_PLAN = "План ещё не добавлен"


@router.get("/scene", responses=ERR)
def project_scene(project_id: uuid.UUID, user: CurrentUser, db: DB) -> Scene:
    """После выдачи сцена строится по квартире из пакета заказа, чтобы мебель совпала со
    стенами проекта; до выдачи по последней версии квартиры, без мебели."""
    p = owned_project(db, user, project_id)
    order = db.scalar(select(Order).where(Order.project_id == p.id))
    design = (
        _delivered_design(db, order)
        if order is not None and order.status == order_status.S.delivered
        else None
    )
    if order is not None and design is not None:
        s = stored_scene(order.package["apartment"]["model"], design.model, design.version)
    else:
        a = latest_apartment(db, p.id)
        if a is None or p.status == S.plan_recognizing:
            raise not_found(NO_PLAN)
        s = stored_scene(a.model, None, None)
    if s is None:
        raise not_found(NO_PLAN)
    return s
