"""Админка P1: пользователи и проекты (SPEC 5.9, план docs/plans/2026-12-12-admin-p1.md).

Только чтение и только для сотрудников. Владелец проекта здесь не проверяется намеренно:
команда смотрит любой проект, доступ закрыт ролью (Staff)."""

import uuid
from typing import Any

from fastapi import APIRouter
from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import QueryableAttribute

from app.core.errors import not_found
from app.db.models import BriefAnswers, Concept, ConceptSelection, Event, Order, Project, User
from app.deps import DB
from app.domain.brief.config import questions
from app.domain.brief.display import answer_text
from app.domain.brief.state import is_answered, progress
from app.domain.project_status import ADMIN_LABELS, ProjectStatus, step_for
from app.routers.admin import ERR, Staff
from app.routers.brief import _plan
from app.schemas import (
    AdminBriefBlock,
    AdminBriefItem,
    AdminBriefOut,
    AdminEventOut,
    AdminOwnerOut,
    AdminProjectOut,
    AdminProjectRow,
    AdminRefOut,
    AdminUserOut,
)

router = APIRouter(prefix="/admin", tags=["admin"])

MAX_USERS, MAX_PROJECTS, MAX_EVENTS = 100, 200, 200


def _like(col: QueryableAttribute[Any], q: str) -> ColumnElement[bool]:
    """Подстрока без учёта регистра; % и _ в запросе обычные символы. Кириллицу lower()
    приводит в Postgres (локаль UTF-8), SQLite в тестах только латиницу."""
    esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    # обе стороны через lower() базы: регистр приводится одинаково в Postgres и SQLite
    return func.lower(col).like(func.lower(f"%{esc}%"), escape="\\")


@router.get("/users")
def users(staff: Staff, db: DB, q: str = "") -> list[AdminUserOut]:
    del staff
    n = (
        select(func.count(Project.id))
        .where(Project.user_id == User.id)
        .correlate(User)
        .scalar_subquery()
    )
    stmt = select(User, n)
    if q.strip():
        stmt = stmt.where(or_(_like(User.email, q.strip()), _like(User.name, q.strip())))
    rows = db.execute(stmt.order_by(User.created_at.desc()).limit(MAX_USERS)).all()
    return [
        AdminUserOut(
            id=u.id, email=u.email, name=u.name, role=u.role, created_at=u.created_at, projects=c
        )
        for u, c in rows
    ]


def _row(p: Project, owner: User) -> AdminProjectRow:
    st = step_for(p.status)
    return AdminProjectRow(
        id=p.id,
        title=p.title,
        city=p.city,
        status=p.status,
        status_label=ADMIN_LABELS[ProjectStatus(p.status)],
        step=st.label,
        owner_email=owner.email,
        updated_at=p.updated_at,
        archived=p.archived_at is not None,
    )


@router.get("/projects")
def projects(
    staff: Staff,
    db: DB,
    q: str = "",
    status: ProjectStatus | None = None,
    user_id: uuid.UUID | None = None,
) -> list[AdminProjectRow]:
    del staff
    stmt = select(Project, User).join(User, User.id == Project.user_id)
    if q.strip():
        s = q.strip()
        stmt = stmt.where(
            or_(_like(Project.title, s), _like(Project.address, s), _like(User.email, s))
        )
    if status:
        stmt = stmt.where(Project.status == status.value)
    if user_id:
        stmt = stmt.where(Project.user_id == user_id)
    rows = db.execute(stmt.order_by(Project.updated_at.desc()).limit(MAX_PROJECTS)).all()
    return [_row(p, u) for p, u in rows]


def _brief(db: DB, p: Project) -> AdminBriefOut | None:
    row = db.scalar(select(BriefAnswers).where(BriefAnswers.project_id == p.id))
    if row is None:
        return None
    plan, _ = _plan(db, p)
    pr = progress(row.answers, plan)
    blocks: dict[str, AdminBriefBlock] = {}
    for b, q in questions():
        if q["id"] not in row.answers or not is_answered(q, row.answers[q["id"]]):
            continue
        blocks.setdefault(b["id"], AdminBriefBlock(title=b["title"], items=[])).items.append(
            AdminBriefItem(question=q["text"], answer=answer_text(q, row.answers[q["id"]]))
        )
    return AdminBriefOut(
        answered=pr["answered"],
        total=pr["total"],
        completed_at=row.completed_at,
        blocks=list(blocks.values()),
    )


def _concept(db: DB, p: Project) -> str | None:
    slug = db.scalar(
        select(ConceptSelection.chosen_slug)
        .where(ConceptSelection.project_id == p.id, ConceptSelection.chosen_slug.is_not(None))
        .order_by(ConceptSelection.round.desc())
        .limit(1)
    )
    if slug is None:
        return None
    c = db.scalar(select(Concept).where(Concept.slug == slug))
    return str(c.data.get("name", slug)) if c else slug


@router.get("/projects/{project_id}", responses=ERR)
def project(project_id: uuid.UUID, staff: Staff, db: DB) -> AdminProjectOut:
    del staff
    p = db.get(Project, project_id)
    if p is None:
        raise not_found("Проект не найден")
    owner = p.user
    # последние MAX_EVENTS: на длинном проекте заказ и выдача важнее первых шагов
    events = db.scalars(
        select(Event).where(Event.project_id == p.id).order_by(Event.ts.desc()).limit(MAX_EVENTS)
    ).all()[::-1]
    order = db.scalar(
        select(Order).where(Order.project_id == p.id).order_by(Order.created_at.desc()).limit(1)
    )
    return AdminProjectOut(
        **_row(p, owner).model_dump(),
        address=p.address,
        created_at=p.created_at,
        owner=AdminOwnerOut(id=owner.id, email=owner.email, name=owner.name),
        events=[AdminEventOut(name=e.name, ts=e.ts, props=e.props or {}) for e in events],
        brief=_brief(db, p),
        concept=_concept(db, p),
        order=AdminRefOut(id=order.id, status=order.status) if order else None,
    )
