"""Админка P1: пользователи и проекты (SPEC 5.9, план docs/plans/2026-12-12-admin-p1.md).

Только чтение и только для сотрудников. Владелец проекта здесь не проверяется намеренно:
команда смотрит любой проект, доступ закрыт ролью (Staff)."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Query, Response
from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import QueryableAttribute

from app.core.errors import not_found
from app.db.models import (
    BriefAnswers,
    Concept,
    ConceptSelection,
    Event,
    Order,
    Project,
    User,
    ZhkTemplate,
)
from app.deps import DB
from app.domain import funnel
from app.domain.brief import photos
from app.domain.brief.config import questions
from app.domain.brief.display import answer_text
from app.domain.brief.state import is_answered, progress
from app.domain.project_status import ADMIN_LABELS, ProjectStatus, step_for
from app.routers.admin import ERR, Staff
from app.routers.brief import _plan
from app.routers.brief_photos import photo_redirect
from app.schemas import (
    AdminBriefBlock,
    AdminBriefItem,
    AdminBriefOut,
    AdminEventOut,
    AdminOwnerOut,
    AdminPhotoOut,
    AdminProjectOut,
    AdminProjectRow,
    AdminRefOut,
    AdminUserOut,
    FunnelBlockOut,
    FunnelOut,
    FunnelStatusOut,
    FunnelStepOut,
)

router = APIRouter(prefix="/admin", tags=["admin"])

MAX_USERS, MAX_PROJECTS, MAX_EVENTS, MAX_BRIEF = 100, 200, 200, 500


def _not_workspace() -> ColumnElement[bool]:
    """Черновики правки шаблонов (D-058) служебные: в списках людей и проектов их нет."""
    ws = select(ZhkTemplate.workspace_project_id).where(
        ZhkTemplate.workspace_project_id.is_not(None)
    )
    return Project.id.not_in(ws)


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
        .where(Project.user_id == User.id, _not_workspace())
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
    stmt = select(Project, User).join(User, User.id == Project.user_id).where(_not_workspace())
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


def _photos(p: Project, q: dict[str, Any], v: Any) -> list[AdminPhotoOut]:
    labels = {o["id"]: o["label"] for o in q["options"]}
    return [
        AdminPhotoOut(
            url=f"/api/v1/admin/projects/{p.id}/photos/{q['id']}/{x['key'].rsplit('/', 1)[-1]}",
            tags=[labels.get(t, t) for t in x["tags"]],
        )
        for x in photos.stored(v)
    ]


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
            AdminBriefItem(
                question=q["text"],
                answer=answer_text(q, row.answers[q["id"]]),
                photos=_photos(p, q, row.answers[q["id"]]) if q["type"] == "photos" else [],
            )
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


@router.get("/projects/{project_id}/photos/{question_id}/{name}", responses=ERR, status_code=302)
def project_photo(
    project_id: uuid.UUID, question_id: str, name: str, staff: Staff, db: DB
) -> Response:
    """Картинка из анкеты клиента."""
    del staff
    p = db.get(Project, project_id)
    if p is None:
        raise not_found("Проект не найден")
    return photo_redirect(db, p, question_id, name)


# шаги анкеты: проект дошёл до неё, но не закончил
IN_BRIEF = (ProjectStatus.plan_confirmed, ProjectStatus.brief_in_progress)


@router.get("/funnel")
def funnel_view(staff: Staff, db: DB, days: Annotated[int, Query(ge=1, le=365)] = 30) -> FunnelOut:
    """Сколько проектов на каждом статусе (все неархивные), время на шагах и блок выхода из
    анкеты (проекты, созданные за days дней). Архивные проекты не считаются."""
    del staff
    live = Project.archived_at.is_(None)
    by_status = dict(
        db.execute(select(Project.status, func.count()).where(live).group_by(Project.status)).all()
    )
    since = datetime.now(UTC) - timedelta(days=days)
    recent = select(Project.id).where(live, Project.created_at >= since)
    total = db.scalar(select(func.count()).select_from(recent.subquery())) or 0
    names = {e for _, s, t in funnel.STEP_EVENTS for e in (s, t)}
    evs = db.execute(
        select(Event.project_id, Event.name, Event.ts).where(
            Event.project_id.in_(recent), Event.name.in_(names)
        )
    ).all()
    # план нужен для видимости вопросов: отдельный запрос на проект, поэтому берём последние
    # MAX_BRIEF застрявших в анкете, а в ответе отмечаем, что выборка неполная
    stuck = db.scalars(
        select(Project)
        .where(live, Project.created_at >= since, Project.status.in_([s.value for s in IN_BRIEF]))
        .order_by(Project.updated_at.desc())
        .limit(MAX_BRIEF + 1)
    ).all()
    sample = stuck[:MAX_BRIEF]
    answers = {
        b.project_id: b.answers
        for b in db.scalars(
            select(BriefAnswers).where(BriefAnswers.project_id.in_([p.id for p in sample]))
        )
    }
    rows = [(answers.get(p.id, {}), _plan(db, p)[0]) for p in sample]
    return FunnelOut(
        days=days,
        projects=total,
        statuses=[
            FunnelStatusOut(status=s.value, label=ADMIN_LABELS[s], count=by_status.get(s.value, 0))
            for s in ProjectStatus
        ],
        steps=[
            FunnelStepOut(**vars(x))
            for x in funnel.step_times([funnel.Ev(str(a), n, _aware(t)) for a, n, t in evs])
        ],
        brief_exit=[FunnelBlockOut(**vars(b)) for b in funnel.brief_exit(rows)],
        brief_exit_partial=len(stuck) > MAX_BRIEF,
    )


def _aware(t: datetime) -> datetime:
    """SQLite отдаёт время без пояса: считаем его UTC, чтобы разности были корректны."""
    return t if t.tzinfo else t.replace(tzinfo=UTC)
