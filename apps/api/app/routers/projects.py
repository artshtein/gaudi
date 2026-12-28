import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from app.core.errors import ApiError
from app.db.models import Event, Order, Project
from app.deps import DB, CurrentUser, owned_project
from app.domain.order_status import OrderStatus
from app.domain.project_status import step_for
from app.schemas import ErrorResponse, ProjectCreate, ProjectOut, ProjectPatch, StepOut

router = APIRouter(prefix="/projects", tags=["projects"])
NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"model": ErrorResponse}}


def to_out(p: Project) -> ProjectOut:
    step = step_for(p.status)
    return ProjectOut(
        id=p.id,
        title=p.title,
        city=p.city,
        address=p.address,  # type: ignore[arg-type]
        status=p.status,
        status_label=step.status_label,
        step=StepOut(
            index=step.index, total=step.total, key=step.key, label=step.label, route=step.route
        ),
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


@router.get("", response_model=list[ProjectOut])
def list_projects(user: CurrentUser, db: DB) -> list[ProjectOut]:
    rows = db.scalars(
        select(Project)
        .where(Project.user_id == user.id, Project.archived_at.is_(None))
        .order_by(Project.updated_at.desc())
    )
    return [to_out(p) for p in rows]


@router.post("", status_code=201, response_model=ProjectOut)
def create_project(body: ProjectCreate, user: CurrentUser, db: DB) -> ProjectOut:
    p = Project(
        user_id=user.id,
        title=body.title.strip(),
        city=body.city,
        address=(body.address or "").strip() or None,
    )
    db.add(p)
    db.flush()
    db.add(
        Event(user_id=user.id, project_id=p.id, name="project_created", props={"city": body.city})
    )
    db.commit()
    return to_out(p)


@router.get("/{project_id}", response_model=ProjectOut, responses=NOT_FOUND)
def get_project(project_id: uuid.UUID, user: CurrentUser, db: DB) -> ProjectOut:
    return to_out(owned_project(db, user, project_id))


@router.patch("/{project_id}", response_model=ProjectOut, responses=NOT_FOUND)
def patch_project(
    project_id: uuid.UUID, body: ProjectPatch, user: CurrentUser, db: DB
) -> ProjectOut:
    p = owned_project(db, user, project_id)
    data = body.model_dump(exclude_unset=True)
    if "title" in data and data["title"] is not None:
        p.title = data["title"].strip()
    if "city" in data and data["city"] is not None:
        p.city = data["city"]
    if "address" in data:
        p.address = (data["address"] or "").strip() or None
    db.commit()
    return to_out(p)


@router.delete(
    "/{project_id}", status_code=204, responses={**NOT_FOUND, 409: {"model": ErrorResponse}}
)
def archive_project(project_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    p = owned_project(db, user, project_id, lock=True)
    status = db.scalar(select(Order.status).where(Order.project_id == p.id))
    if status not in (None, OrderStatus.delivered, OrderStatus.cancelled):
        raise ApiError(409, "order_in_work", "Команда уже готовит этот проект, удалить его нельзя")
    p.archived_at = datetime.now(UTC)
    db.commit()
